"""Shared fixtures for the LightCraft adapter test suite.

The tests never require LightCraft to be installed, and they never reach the
network. The loopback control channel is exercised against a real socket server
started in-process: that is the only way to prove the line framing and the
``{id, ok, result|error}`` envelope are correct end to end.

LightCraft binds its control port to loopback and does not authenticate it, so
the fake server accepts the first frame as a real request. Tests that need a
different reply monkeypatch the server's ``_handle`` seam.

Note for host-detection tests: patch the leaf seams ``host._which``,
``host._search_dirs`` and ``host.cli_version`` rather than ``host.probe``.
``doctor`` imports ``probe`` at import time, so patching the module attribute
there would not affect the function the doctor actually calls. On POSIX, any
fixture executable must also be given the execute bit (``mode | 0o111``),
because discovery gates on ``os.access(..., os.X_OK)``.
"""

from __future__ import annotations

import json
import socket
import threading
from typing import Any

import pytest


class FakeControlServer:
    """A minimal stand-in for LightCraft's loopback control server.

    It reproduces the three behaviours the adapter depends on: the bind is
    loopback on an OS-chosen port, the first frame is a normal request (there is
    no auth handshake), and each reply is one line of JSON with an ``ok`` flag.
    """

    def __init__(self) -> None:
        self._listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._listener.bind(("127.0.0.1", 0))
        self._listener.listen(16)
        self.port = self._listener.getsockname()[1]
        self.received: list[dict[str, Any]] = []
        self._thread: threading.Thread | None = None
        self._stopping = threading.Event()

    def start(self) -> None:
        self._thread = threading.Thread(target=self._serve, name="fake-control", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stopping.set()
        try:
            self._listener.close()
        except OSError:
            pass

    def _serve(self) -> None:
        while not self._stopping.is_set():
            try:
                connection, _ = self._listener.accept()
            except OSError:
                return
            threading.Thread(target=self._handle, args=(connection,), daemon=True).start()

    def _handle(self, connection: socket.socket) -> None:
        stream = connection.makefile("rb")
        try:
            for line in stream:
                if not line.strip():
                    continue
                try:
                    message = json.loads(line.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    self._write(connection, {"id": None, "ok": False, "error": "parse error"})
                    continue

                method = message.get("method", "")
                params = message.get("params") or {}
                request_id = message.get("id")
                self.received.append({"id": request_id, "method": method, "params": params})
                self._write(
                    connection,
                    {
                        "id": request_id,
                        "ok": True,
                        "result": {"echo": method, "params": params},
                    },
                )
        except OSError:
            pass
        finally:
            try:
                stream.close()
                connection.close()
            except OSError:
                pass

    @staticmethod
    def _write(connection: socket.socket, payload: dict[str, Any]) -> None:
        try:
            connection.sendall(json.dumps(payload).encode("utf-8") + b"\n")
        except OSError:
            pass


@pytest.fixture
def fake_server():
    """Run a fake control server for the duration of one test."""
    server = FakeControlServer()
    server.start()
    try:
        yield server
    finally:
        server.stop()


@pytest.fixture
def control_env(monkeypatch, fake_server):
    """Point the adapter's control configuration at the fake server.

    LightCraft takes its port from ``LIGHTCRAFT_CONTROL_PORT`` rather than from a
    control file, and the port is the only setting the client needs.
    """
    monkeypatch.setenv("LIGHTCRAFT_CONTROL_PORT", str(fake_server.port))
    yield fake_server
