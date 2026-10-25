from pathlib import Path

import pytest

from dcc_mcp_lightcraft import files
from dcc_mcp_lightcraft.files import FileWorkspace, png_name


@pytest.mark.parametrize("value", ["../a.png", "/a.png", "folder/a.png", "a\\b.png", "a.raw", ".png", "a.png\0other"])
def test_file_names_do_not_open_paths(value):
    with pytest.raises(ValueError):
        png_name(value)


def test_stage_closes_source_when_destination_cannot_be_opened(monkeypatch):
    workspace = FileWorkspace.__new__(FileWorkspace)
    workspace.inputs = Path("inputs")
    closed = []
    monkeypatch.setattr(files.os, "O_NOFOLLOW", 0, raising=False)
    monkeypatch.setattr(files.os, "O_NONBLOCK", 0, raising=False)
    monkeypatch.setattr(files.os, "open", lambda *_a, **_kw: 987)
    monkeypatch.setattr(files.os, "close", closed.append)

    def denied(_path):
        raise PermissionError("fixture directory denied")

    monkeypatch.setattr(workspace, "_directory", denied)
    with pytest.raises(PermissionError, match="fixture directory"):
        workspace.stage(Path("source.png"), "new.png")
    assert closed == [987]


def test_publish_closes_export_root_when_public_root_is_denied(monkeypatch):
    workspace = FileWorkspace.__new__(FileWorkspace)
    workspace.exports, workspace.root = Path("exports"), Path("output")
    closed = []
    monkeypatch.setattr(files.os, "close", closed.append)

    def directory(path):
        if path == workspace.exports:
            return 987
        raise PermissionError("fixture public root denied")

    monkeypatch.setattr(workspace, "_directory", directory)
    with pytest.raises(PermissionError, match="fixture public"):
        workspace.publish("new.png", {"width": 8, "height": 6})
    assert closed == [987]
