"""Loopback JSON-lines client for a running LightCraft instance.

LightCraft exposes two automation surfaces that a Python adapter can drive
without a Rust toolchain:

* ``lightcraft-cli`` -- a headless subprocess. ``run`` executes one or more
  engine commands (or control-protocol methods) and prints one JSON line per
  command; ``commands --json`` publishes the command table; ``mcp`` wraps the
  same session as a JSON-RPC 2.0 MCP server over stdio. No window is needed.
* ``lightcraft --control <port>`` -- a loopback JSON-lines control channel that
  drives the *running* desktop app.

This module implements the second surface. It is deliberately dependency-free:
the wire format is newline-delimited JSON over a loopback socket, so the
standard library is enough. Keeping it free of a third-party MCP SDK means the
adapter does not inherit that SDK's Python floor or its release cadence, and it
does not have to track upstream protocol revisions just to forward a line of
JSON.

Two things differ from the sibling PhotoCraft adapter, and both are easy to
copy wrong:

* **There is no auth frame.** LightCraft's control server binds loopback only
  and dispatches the first well-formed request it receives. Upstream's
  ``docs/control-protocol.md`` states plainly: *"The port has no
  authentication, so only enable it when you need it."* Sending an ``auth``
  frame first -- as the PhotoCraft adapter does -- gets a rejection and a
  closed connection. This client sends the real request as the first line.
* **The reply envelope is ``{id, ok, result|error}``.** Failures are signalled
  by ``ok: false`` with a string ``error``, not a JSON-RPC 2.0 error object.

The port is configured rather than discovered: LightCraft binds the port given
to ``--control <port>`` (or ``LIGHTCRAFT_CONTROL_PORT``), so the operator who
starts the app also passes the same number here. Short-lived connections are
safe because the server multiplexes up to 16 connections and closes idle ones
after five minutes.
"""

from __future__ import annotations

import json
import os
import socket
from dataclasses import dataclass
from typing import Any

# Upstream waits at most 60 s for a request already started on the UI thread.
DEFAULT_TIMEOUT_SECS = 60.0

HOST = "127.0.0.1"


class ControlChannelError(RuntimeError):
    """A control-channel request could not be completed."""


class ControlChannelUnavailable(ControlChannelError):
    """The control channel is absent or unreachable."""


@dataclass(frozen=True)
class Endpoint:
    """The loopback port for one LightCraft instance."""

    port: int


def _parse_port(value: Any) -> int:
    """Validate a configured port, rejecting rather than truncating.

    A port above the valid range would silently reach some other service, and a
    port of 0 asks the OS to choose -- which is meaningless for a channel we
    have to connect *to* -- so it is refused here with a message that says why.
    """
    if isinstance(value, bool) or not isinstance(value, int):
        raise ControlChannelUnavailable(f"control port must be a number, got {value!r}")
    if not 0 < value < 65536:
        raise ControlChannelUnavailable(f"control port {value} is out of range; expected 1-65535")
    return value


def read_endpoint(port: Any) -> Endpoint:
    """Build an endpoint from a configured port.

    Unlike the sibling PhotoCraft adapter there is no token to resolve: the port
    is the one passed to ``lightcraft --control <port>``, so a missing or
    malformed port means the environment was not set up rather than that the app
    is not running.
    """
    if isinstance(port, str):
        text = port.strip()
        if not text:
            raise ControlChannelUnavailable("control port is empty")
        try:
            port = int(text)
        except ValueError as exc:
            raise ControlChannelUnavailable(f"control port {port!r} is not a number") from exc

    return Endpoint(port=_parse_port(port))


def endpoint_from_env(environ: dict[str, str] | None = None) -> Endpoint | None:
    """Build an endpoint from the environment, or ``None`` when unconfigured.

    ``None`` is a normal state, not an error: the control channel is needed only
    for actions that drive the live UI, and a machine that runs headless work
    through the CLI is usable without it.
    """
    env = os.environ if environ is None else environ
    raw_port = env.get("LIGHTCRAFT_CONTROL_PORT")
    if raw_port is None or not raw_port.strip():
        return None
    return read_endpoint(raw_port)


class ControlChannel:
    """A newline-delimited JSON client for one LightCraft instance.

    Connections are opened lazily per request. LightCraft serves connections
    concurrently and applies an idle read timeout, so a short-lived connection
    per call is the simplest correct shape and avoids holding a slot in its
    16-connection limit between calls.
    """

    def __init__(self, endpoint: Endpoint, *, timeout_secs: float = DEFAULT_TIMEOUT_SECS) -> None:
        self._endpoint = endpoint
        self._timeout_secs = timeout_secs
        self._request_id = 0

    @property
    def port(self) -> int:
        return self._endpoint.port

    def call(self, method: str, params: dict[str, Any] | None = None) -> Any:
        """Send one request and return its ``result``, or raise on ``error``."""
        self._request_id += 1
        request_id = self._request_id

        try:
            with socket.create_connection((HOST, self._endpoint.port), timeout=self._timeout_secs) as connection:
                # ``makefile`` is used instead of ``recv`` so that a reply split
                # across TCP segments is still read as one line.
                stream = connection.makefile("rb")
                try:
                    # No auth frame: the first line is the real request.
                    self._send(connection, method, params if params is not None else {}, request_id=request_id)
                    return self._receive(stream, request_id=request_id)
                finally:
                    stream.close()
        except OSError as exc:
            raise ControlChannelUnavailable(f"cannot reach LightCraft on {HOST}:{self._endpoint.port}: {exc}") from exc

    @staticmethod
    def _send(
        connection: socket.socket,
        method: str,
        params: dict[str, Any],
        *,
        request_id: Any,
    ) -> None:
        payload = json.dumps({"id": request_id, "method": method, "params": params})
        connection.sendall(payload.encode("utf-8") + b"\n")

    def _receive(self, stream: Any, *, request_id: Any) -> Any:
        line = stream.readline()
        if not line:
            raise ControlChannelUnavailable("LightCraft closed the connection without answering")
        try:
            reply = json.loads(line.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ControlChannelError(f"LightCraft sent a malformed reply: {exc}") from exc

        if not isinstance(reply, dict):
            raise ControlChannelError(f"LightCraft sent a non-object reply: {reply!r}")

        # LightCraft answers with ``{"ok": false, "error": "..."}`` rather than a
        # JSON-RPC 2.0 error object, so the failure flag is ``ok``.
        if not reply.get("ok", False):
            message = reply.get("error")
            if not isinstance(message, str) or not message:
                message = "unknown error"
            raise ControlChannelError(message)

        if reply.get("id") != request_id:
            raise ControlChannelError(f"reply id {reply.get('id')!r} does not match request id {request_id!r}")
        return reply.get("result")
