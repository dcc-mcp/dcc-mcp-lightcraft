"""Real released-Core lifecycle and adapter-action regressions; host calls are fake.

These tests start the actual :class:`DccServerBase`-derived server and speak MCP
to it over HTTP, so they exercise Core's registration and readiness machinery
rather than a local imitation. The LightCraft side is stubbed: no CLI subprocess
runs and no control socket is opened.
"""

from __future__ import annotations

import json
import socket
import urllib.request

import pytest

from dcc_mcp_lightcraft import server as server_module
from dcc_mcp_lightcraft.actions import ADAPTER_ACTIONS
from dcc_mcp_lightcraft.cli_transport import CliTransport


def instance(tmp_path, **kwargs):
    return server_module.LightCraftMcpServer(
        port=0,
        gateway_port=0,
        registry_dir=str(tmp_path / "registry"),
        enable_gateway_failover=False,
        enable_file_logging=False,
        enable_job_persistence=False,
        enable_checkpoint_persistence=False,
        enable_checkpoint_tools=False,
        enable_telemetry=False,
        **kwargs,
    )


def test_real_readiness_binding_and_failed_start_cleanup(monkeypatch, tmp_path):
    def fail(*args, **kwargs):
        raise RuntimeError("listener failed")

    monkeypatch.setattr(server_module.DccServerBase, "start", fail)
    server = instance(tmp_path)
    with pytest.raises(RuntimeError, match="listener failed"):
        server.start()
    assert server._readiness.server is server
    assert not server._host_driver.is_running
    with pytest.raises(RuntimeError, match="create a new"):
        server.start()


def test_failed_stop_still_clears_singleton(monkeypatch):
    class Failed:
        def stop(self):
            raise RuntimeError("stop failed")

    monkeypatch.setattr(server_module, "_server", Failed())
    with pytest.raises(RuntimeError, match="stop failed"):
        server_module.stop_server()
    assert server_module._server is None


def test_adapter_actions_are_registered_on_the_server(tmp_path):
    server = instance(tmp_path)
    for name in ADAPTER_ACTIONS:
        assert callable(getattr(server, name, None)), name
    assert set(ADAPTER_ACTIONS) == {
        "host_status",
        "list_lightcraft_commands",
        "list_lightcraft_controls",
        "list_control_methods",
        "library_info",
    }


def test_real_core_mcp_start_and_adapter_actions(monkeypatch, tmp_path):
    """Core starts, serves MCP, and the adapter actions reach the stubbed host."""
    binary = tmp_path / "configured-cli"
    binary.write_text("", encoding="utf-8")
    observed = []

    def commands(self):
        observed.append("commands")
        return [{"id": "photo.inspect"}]

    def controls(self):
        observed.append("controls")
        return [{"id": "exposure"}]

    def library_info(self, library=None, **kwargs):
        observed.append(("library_info", library))
        return {"photos": 2, "library": library}

    monkeypatch.setattr(CliTransport, "commands", commands)
    monkeypatch.setattr(CliTransport, "controls", controls)
    monkeypatch.setattr(CliTransport, "library_info", library_info)
    # Direct action calls resolve the transport through the configured CLI path.
    monkeypatch.setenv("LIGHTCRAFT_CLI", str(binary))
    server = instance(tmp_path, cli_binary=str(binary))

    ui_calls = []

    class Channel:
        def call(self, method, params):
            ui_calls.append((method, params))
            return {"fake_host": True}

    monkeypatch.setattr(server, "control_channel", lambda: Channel())
    # The control-methods dispatch resolves its server through the module global.
    monkeypatch.setattr(server_module, "_server", server)
    session = None
    request_id = 0

    def rpc(method, params):
        nonlocal session, request_id
        request_id += 1
        headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
        if session:
            headers["Mcp-Session-Id"] = session
        req = urllib.request.Request(
            handle.mcp_url(),
            headers=headers,
            data=json.dumps({"jsonrpc": "2.0", "id": request_id, "method": method, "params": params}).encode(),
        )
        with urllib.request.urlopen(req, timeout=10) as response:
            session = response.headers.get("Mcp-Session-Id", session)
            return json.load(response)["result"]

    try:
        handle = server.start(install_atexit_hook=False)
        assert server.start(install_atexit_hook=False) is handle
        assert handle.mcp_url().startswith("http://127.0.0.1:")
        result = rpc(
            "initialize",
            {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "lightcraft-core-regression", "version": "1"},
            },
        )
        assert result["serverInfo"]["name"] == "dcc-mcp-lightcraft"
        skills = rpc("tools/call", {"name": "list_skills", "arguments": {}})
        payload = json.loads(skills["content"][0]["text"])
        assert any(skill["name"] == "lightcraft-core" for skill in payload["skills"])
        loaded = rpc("tools/call", {"name": "load_skill", "arguments": {"skill_name": "lightcraft-core"}})
        assert json.loads(loaded["content"][0]["text"])["loaded"] is True

        # Every adapter action is reachable by name and returns the agreed envelope.
        assert server.list_lightcraft_commands() == {
            "ok": True,
            "result": {"action": "list_commands", "commands": [{"id": "photo.inspect"}]},
        }
        assert server.list_lightcraft_controls() == {
            "ok": True,
            "result": {"action": "list_controls", "controls": [{"id": "exposure"}]},
        }
        assert server.library_info("/tmp/library") == {
            "ok": True,
            "result": {"action": "library_info", "result": {"photos": 2, "library": "/tmp/library"}},
        }
        assert server.list_control_methods() == {
            "ok": True,
            "result": {"action": "list_control_methods", "methods": {"fake_host": True}},
        }
        assert ui_calls == [("engine.commands", {})]
        assert observed == ["commands", "controls", ("library_info", "/tmp/library")]
        assert server.host_status()["ok"] is True
    finally:
        server.stop()
    assert not server._host_driver.is_running
    with socket.socket() as probe:
        probe.settimeout(1)
        assert probe.connect_ex(("127.0.0.1", handle.port)) != 0
