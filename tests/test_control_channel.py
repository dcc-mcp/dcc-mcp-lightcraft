"""Tests for the loopback control-channel client.

These cover the contract that makes the channel safe to use: the real request is
the first line on the wire (there is no auth frame), the port comes from
configuration, and malformed input produces a typed error rather than a silent
success.
"""

from __future__ import annotations

import json

import pytest

from dcc_mcp_lightcraft.control_channel import (
    ControlChannel,
    ControlChannelError,
    ControlChannelUnavailable,
    endpoint_from_env,
    read_endpoint,
)

from .conftest import FakeControlServer


def test_read_endpoint_accepts_a_configured_port():
    endpoint = read_endpoint(7878)

    assert endpoint.port == 7878


def test_read_endpoint_parses_a_numeric_string_port():
    """Ports arrive from environment variables, so strings must be accepted."""
    endpoint = read_endpoint("  8123  ")

    assert endpoint.port == 8123


def test_read_endpoint_rejects_a_non_numeric_port():
    with pytest.raises(ControlChannelUnavailable, match="is not a number"):
        read_endpoint("not-a-port")


def test_read_endpoint_rejects_an_empty_port():
    with pytest.raises(ControlChannelUnavailable, match="empty"):
        read_endpoint("")


def test_read_endpoint_rejects_an_out_of_range_port():
    # Refused rather than truncated: a truncated port would silently reach some
    # other service.
    with pytest.raises(ControlChannelUnavailable, match="out of range"):
        read_endpoint(70000)


def test_read_endpoint_rejects_port_zero():
    """Port 0 asks the OS to choose, which is meaningless for a client."""
    with pytest.raises(ControlChannelUnavailable, match="out of range"):
        read_endpoint(0)


def test_read_endpoint_rejects_a_boolean_port():
    with pytest.raises(ControlChannelUnavailable, match="must be a number"):
        read_endpoint(True)


def test_endpoint_from_env_returns_none_when_unconfigured(monkeypatch):
    monkeypatch.delenv("LIGHTCRAFT_CONTROL_PORT", raising=False)

    # An unconfigured channel is a normal state, not an error: it is needed only
    # for UI actions, and headless work does not use it.
    assert endpoint_from_env() is None


def test_endpoint_from_env_builds_an_endpoint(monkeypatch):
    monkeypatch.setenv("LIGHTCRAFT_CONTROL_PORT", "7878")

    endpoint = endpoint_from_env()

    assert endpoint is not None
    assert endpoint.port == 7878


def test_endpoint_from_env_accepts_an_explicit_mapping():
    endpoint = endpoint_from_env({"LIGHTCRAFT_CONTROL_PORT": "9100"})

    assert endpoint is not None
    assert endpoint.port == 9100


def test_call_sends_the_real_request_as_the_first_line(control_env, fake_server, monkeypatch):
    """The first frame on the wire is the request itself, not an auth frame.

    LightCraft's control port is unauthenticated: sending an unexpected auth
    frame first would be rejected as a malformed request. Capturing the raw
    first line proves exactly what the server sees.
    """
    first_lines = []

    def capture(connection):
        stream = connection.makefile("rb")
        try:
            for line in stream:
                if not line.strip():
                    continue
                if not first_lines:
                    first_lines.append(json.loads(line.decode("utf-8")))
                message = json.loads(line.decode("utf-8"))
                connection.sendall(
                    json.dumps(
                        {
                            "id": message.get("id"),
                            "ok": True,
                            "result": {"echo": message.get("method"), "params": message.get("params")},
                        }
                    ).encode("utf-8")
                    + b"\n"
                )
        except OSError:
            pass

    monkeypatch.setattr(fake_server, "_handle", capture)
    endpoint = endpoint_from_env()

    result = ControlChannel(endpoint).call("ui.screenshot", {"path": "out.png"})

    assert len(first_lines) == 1
    assert first_lines[0]["method"] == "ui.screenshot"
    assert first_lines[0]["params"] == {"path": "out.png"}
    assert "token" not in first_lines[0]
    assert result == {"echo": "ui.screenshot", "params": {"path": "out.png"}}


def test_call_returns_result_and_records_one_request(control_env, fake_server):
    endpoint = endpoint_from_env()

    result = ControlChannel(endpoint).call("ui.screenshot", {"path": "out.png"})

    assert result == {"echo": "ui.screenshot", "params": {"path": "out.png"}}
    assert [entry["method"] for entry in fake_server.received] == ["ui.screenshot"]


def test_call_reports_an_unreachable_port(monkeypatch):
    monkeypatch.setenv("LIGHTCRAFT_CONTROL_PORT", "1")
    endpoint = endpoint_from_env()

    with pytest.raises(ControlChannelUnavailable, match="cannot reach"):
        ControlChannel(endpoint).call("ui.state")


def test_call_raises_on_an_error_reply(control_env, fake_server, monkeypatch):
    """LightCraft reports failures with ok=false, not a JSON-RPC error object."""

    def failing(connection):
        stream = connection.makefile("rb")
        try:
            for line in stream:
                if not line.strip():
                    continue
                message = json.loads(line.decode("utf-8"))
                connection.sendall(
                    json.dumps({"id": message.get("id"), "ok": False, "error": "unknown tool `foo`"}).encode() + b"\n"
                )
        except OSError:
            pass

    monkeypatch.setattr(fake_server, "_handle", failing)
    endpoint = endpoint_from_env()

    with pytest.raises(ControlChannelError, match="unknown tool"):
        ControlChannel(endpoint).call("ui.state")


def test_call_rejects_a_malformed_reply(control_env, fake_server, monkeypatch):
    def garbage(connection):
        stream = connection.makefile("rb")
        try:
            for _ in stream:
                connection.sendall(b"not-json\n")
        except OSError:
            pass

    monkeypatch.setattr(fake_server, "_handle", garbage)
    endpoint = endpoint_from_env()

    with pytest.raises(ControlChannelError, match="malformed reply"):
        ControlChannel(endpoint).call("ui.state")


def test_call_rejects_a_non_object_reply(control_env, fake_server, monkeypatch):
    def non_object(connection):
        stream = connection.makefile("rb")
        try:
            for _ in stream:
                connection.sendall(json.dumps([1, 2, 3]).encode("utf-8") + b"\n")
        except OSError:
            pass

    monkeypatch.setattr(fake_server, "_handle", non_object)
    endpoint = endpoint_from_env()

    with pytest.raises(ControlChannelError, match="non-object reply"):
        ControlChannel(endpoint).call("ui.state")


def test_call_detects_an_id_mismatch(control_env, fake_server, monkeypatch):
    def mismatched(connection):
        stream = connection.makefile("rb")
        try:
            for _ in stream:
                connection.sendall(json.dumps({"id": 999, "ok": True, "result": {}}).encode("utf-8") + b"\n")
        except OSError:
            pass

    monkeypatch.setattr(fake_server, "_handle", mismatched)
    endpoint = endpoint_from_env()

    with pytest.raises(ControlChannelError, match="does not match"):
        ControlChannel(endpoint).call("ui.state")


def test_call_raises_when_the_connection_closes_without_an_answer(control_env, fake_server, monkeypatch):
    def silent(connection):
        stream = connection.makefile("rb")
        try:
            for _ in stream:
                # Close so the client sees EOF instead of blocking until its
                # socket timeout.
                connection.close()
                return
        except OSError:
            pass

    monkeypatch.setattr(fake_server, "_handle", silent)
    endpoint = endpoint_from_env()

    # An abrupt close reaches the client as EOF on POSIX and as a connection
    # reset on Windows, so both spellings are accepted; what matters is that the
    # failure is typed as unavailable rather than returned as a result.
    with pytest.raises(ControlChannelUnavailable):
        ControlChannel(endpoint).call("ui.state")


def test_endpoint_is_rebuilt_per_call(control_env, fake_server, monkeypatch):
    """A change to the configured port must take effect without a restart."""
    first = endpoint_from_env()
    assert ControlChannel(first).call("ui.state")["echo"] == "ui.state"

    second = FakeControlServer()
    second.start()
    try:
        monkeypatch.setenv("LIGHTCRAFT_CONTROL_PORT", str(second.port))
        rebuilt = endpoint_from_env()
        assert rebuilt is not None
        assert rebuilt.port == second.port
        assert ControlChannel(rebuilt).call("ui.state")["echo"] == "ui.state"
    finally:
        second.stop()
