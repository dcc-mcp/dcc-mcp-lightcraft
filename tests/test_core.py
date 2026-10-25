import json
import socket
import sys
import urllib.request
from dataclasses import replace
from pathlib import Path

import pytest
from png_fixture import png

from dcc_mcp_lightcraft import native as native_module
from dcc_mcp_lightcraft.server import LightCraftMcpServer

pytestmark = pytest.mark.skipif(
    sys.platform != "linux", reason="native library ownership requires the reviewed Linux profile"
)


class CoreClient:
    def __init__(self, url):
        self.url, self.session, self.counter = url, None, 0

    def rpc(self, method, params):
        self.counter += 1
        headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
        if self.session:
            headers["Mcp-Session-Id"] = self.session
        request = urllib.request.Request(
            self.url,
            headers=headers,
            data=json.dumps({"jsonrpc": "2.0", "id": self.counter, "method": method, "params": params}).encode(),
        )
        with urllib.request.urlopen(request, timeout=15) as response:
            self.session = response.headers.get("Mcp-Session-Id", self.session)
            return json.load(response)["result"]

    def call(self, name, arguments=None):
        result = self.rpc("tools/call", {"name": name, "arguments": arguments or {}})
        assert not result.get("isError"), result
        return result.get("structuredContent") or json.loads(result["content"][0]["text"])

    def tool(self, suffix):
        names, cursor, seen = [], None, set()
        for _ in range(32):
            result = self.rpc("tools/list", {"cursor": cursor} if cursor else {})
            names.extend(tool["name"] for tool in result["tools"])
            cursor = result.get("nextCursor")
            if not cursor:
                break
            assert cursor not in seen, "Core tools/list repeated its pagination cursor"
            seen.add(cursor)
        else:
            raise AssertionError("Core tool discovery exceeds 32 pages")
        matches = [name for name in names if name == suffix or name.endswith("__" + suffix)]
        assert len(matches) == 1, {"matches": matches, "actual_names": names}
        return matches[0]


def test_actual_core_http_skill_owned_fake_child_and_explicit_fresh_reopen(monkeypatch, tmp_path):
    configurations = []
    real = native_module.ManagedMcpSession

    def session(config):
        configurations.append(config)
        return real(replace(config, args=[str(Path(__file__).with_name("fake_native.py")), *config.args]))

    monkeypatch.setattr(native_module, "ManagedMcpSession", session)
    original = tmp_path / "original.png"
    original.write_bytes(png())
    output = tmp_path / "output"
    output.mkdir()
    service = LightCraftMcpServer(
        cli=sys.executable,
        workspace=output,
        input_paths={"original.png": original},
        registry_dir=str(tmp_path / "registry"),
    )
    try:
        handle = service.start(install_atexit_hook=False)
        client = CoreClient(handle.mcp_url())
        identity = client.rpc(
            "initialize",
            {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "lightcraft-source-test", "version": "1"},
            },
        )
        assert identity["serverInfo"]["name"] == "dcc-mcp-lightcraft"
        assert client.call("load_skill", {"skill_name": "lightcraft-core"})["loaded"]
        tools = client.call(client.tool("native_tools"))
        assert tools["server_info"]["name"] == "lightcraft"
        assert any(row["name"] == "unreviewed_model_download" and not row["adapter_callable"] for row in tools["tools"])
        call = client.tool("native_call")
        imported = client.call(call, {"name": "import", "arguments": {"paths": ["original.png"]}})
        assert imported["native"]["structuredContent"]["imported"] == [1]
        client.call(call, {"name": "set_develop", "arguments": {"id": 1, "values": {"light.exposure": 0.5}}})
        first = client.call(call, {"name": "export", "arguments": {"id": 1, "path": "first.png"}})
        reopened = client.call(client.tool("reopen_owned_library"))
        assert reopened["reopened"] and reopened["phase"] == 1
        after = client.call(call, {"name": "get_develop", "arguments": {"id": 1}})
        assert after["native"]["structuredContent"]["light"]["exposure"] == 0.5
        second = client.call(call, {"name": "export", "arguments": {"id": 1, "path": "second.png"}})
        assert first["receipt"]["sha256"] == second["receipt"]["sha256"]
        assert original.read_bytes() == png()
        phases = service.native.phase_receipts
        assert len(phases) == 2 and phases[0]["child"] != phases[1]["child"]
        assert len(configurations) == 2 and configurations[0].cwd == configurations[1].cwd
        assert list(configurations[0].args) == [
            "mcp",
            "--headless",
            "--compact",
            "--library",
            str(service.native.owned_library.library),
        ]
        assert set(configurations[0].environment) == {"LIGHTCRAFT_CONFIG_DIR", "TMPDIR", "TMP", "TEMP"}
        denied = client.rpc(
            "tools/call", {"name": call, "arguments": {"name": "run_command", "arguments": {"command": "library.open"}}}
        )
        assert denied.get("isError")
    finally:
        service.stop()
    assert service.native.state == "closed"
    with socket.socket() as probe:
        assert probe.connect_ex(("127.0.0.1", handle.port)) != 0
