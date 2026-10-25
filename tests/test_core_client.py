"""Pagination regressions for the real-Core test client; no host or child process."""

import pytest
from test_core import CoreClient


def test_core_tool_resolution_follows_next_cursor(monkeypatch):
    client = CoreClient("unused")
    calls = []

    def rpc(method, params):
        calls.append((method, params))
        if not params:
            return {"tools": [{"name": "builtin"}], "nextCursor": "page2"}
        return {"tools": [{"name": "lightcraft-core__native_tools"}]}

    monkeypatch.setattr(client, "rpc", rpc)
    assert client.tool("native_tools") == "lightcraft-core__native_tools"
    assert calls == [("tools/list", {}), ("tools/list", {"cursor": "page2"})]


def test_core_tool_resolution_rejects_ambiguity_across_pages(monkeypatch):
    client = CoreClient("unused")
    monkeypatch.setattr(
        client,
        "rpc",
        lambda _method, params: (
            {"tools": [{"name": "native_tools"}]}
            if params
            else {"tools": [{"name": "lightcraft-core__native_tools"}], "nextCursor": "page2"}
        ),
    )
    with pytest.raises(AssertionError, match="actual_names"):
        client.tool("native_tools")


def test_core_tool_resolution_rejects_repeated_cursor(monkeypatch):
    client = CoreClient("unused")
    monkeypatch.setattr(client, "rpc", lambda *_: {"tools": [], "nextCursor": "same"})
    with pytest.raises(AssertionError, match="repeated"):
        client.tool("native_tools")


def test_core_tool_resolution_bounds_page_count(monkeypatch):
    client = CoreClient("unused")
    calls = []

    def rpc(method, params):
        calls.append((method, params))
        return {"tools": [], "nextCursor": str(len(calls))}

    monkeypatch.setattr(client, "rpc", rpc)
    with pytest.raises(AssertionError, match="32 pages"):
        client.tool("native_tools")
    assert len(calls) == 32
