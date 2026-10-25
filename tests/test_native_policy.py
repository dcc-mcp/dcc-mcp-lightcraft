import math
from pathlib import Path
from types import SimpleNamespace

import pytest

from dcc_mcp_lightcraft.native import NativeSession, SessionConfig, result_object


@pytest.fixture
def policy(tmp_path):
    instance = NativeSession.__new__(NativeSession)
    instance._ids, instance._import_attempted, instance._exports_attempted = {7}, False, set()
    instance._edits = 0
    instance._staged = {"original.png": {"width": 8, "height": 6}}
    instance.workspace = SimpleNamespace(inputs=tmp_path / "inputs", export_path=lambda name: tmp_path / name)
    instance.owned_library = SimpleNamespace(library=tmp_path / "owned")
    return instance


def test_import_uses_only_copy_flat_destination_and_known_png(policy):
    result = policy._prepare("import", {"paths": ["original.png"]})
    assert result == {
        "paths": [str(policy.workspace.inputs / "original.png")],
        "mode": "copy",
        "organize": "flat",
        "destination": str(policy.owned_library.library / "Originals"),
    }


@pytest.mark.parametrize(
    "arguments",
    [
        {"paths": ["/user/old.png"]},
        {"paths": ["../original.png"]},
        {"paths": []},
        {"paths": ["original.png", "original.png"]},
        {"paths": ["original.png"], "mode": "move"},
        {"paths": ["original.png"], "destination": "/user/old"},
        {"paths": ["original.png"], "rename": "escape"},
    ],
)
def test_import_cannot_use_user_paths_modes_or_metadata_commands(policy, arguments):
    with pytest.raises(ValueError):
        policy._prepare("import", arguments)


@pytest.mark.parametrize(
    "name,arguments",
    [
        ("command_run", {"id": "app.export"}),
        ("run_command", {"command": "library.open"}),
        ("run_command", {"command": "library.info", "params": {"path": "/user/catalog"}}),
        ("cmd_develop_set", {"settings": {"mask": "external"}}),
        ("render_photo", {"path": "a.png"}),
        ("set_develop", {"id": 7, "settings": {"light": {"exposure": 1}}}),
        ("set_develop", {"id": 7, "values": {"light.exposure": 0.5, "ai.denoise": 1}}),
        ("export", {"id": 7, "path": "a.png", "addToPhotos": True}),
        ("export", {"id": 7, "path": "../a.png"}),
        ("query_photos", {"filter": {"path": "/user"}}),
    ],
)
def test_unreviewed_capabilities_fail_before_sdk_submission(policy, name, arguments):
    with pytest.raises(ValueError):
        policy._prepare(name, arguments)


@pytest.mark.parametrize("value", [True, False, None, "0.5", math.inf, math.nan, -2.1, 2.1])
def test_develop_control_is_one_finite_numeric_exposure(policy, value):
    with pytest.raises(ValueError):
        policy._prepare("set_develop", {"id": 7, "values": {"light.exposure": value}})


@pytest.mark.parametrize("value", [True, "7", 8, 0, -1])
def test_photo_id_cannot_select_an_unowned_photo(policy, value):
    with pytest.raises(ValueError):
        policy._prepare("get_develop", {"id": value})


def test_export_has_explicit_color_and_no_external_after_export_effect(policy):
    result = policy._prepare("export", {"id": 7, "path": "new.png"})
    assert Path(result["path"]).name == "new.png"
    assert {
        key: result[key] for key in ("format", "colorSpace", "longEdge", "metadata", "addToPhotos", "hdr", "sharpen")
    } == {
        "format": "png",
        "colorSpace": "srgb",
        "longEdge": 0,
        "metadata": "none",
        "addToPhotos": False,
        "hdr": False,
        "sharpen": "none",
    }


def test_an_export_attempt_cannot_replay_or_replace_its_name(policy):
    policy._exports_attempted.add("new.png")
    with pytest.raises(ValueError, match="consumes"):
        policy._prepare("export", {"id": 7, "path": "new.png"})
    policy._import_attempted = True
    with pytest.raises(ValueError, match="once"):
        policy._prepare("import", {"paths": ["original.png"]})


def test_native_completed_errors_never_become_successful_readback():
    with pytest.raises(RuntimeError, match="completed error"):
        result_object({"isError": True, "structuredContent": {"imported": [7]}})


@pytest.mark.parametrize(
    "raw", [{"content": []}, {"structuredContent": []}, {"content": [{"type": "text", "text": "[]"}]}]
)
def test_readback_requires_a_completed_object(raw):
    with pytest.raises(ValueError):
        result_object(raw)


@pytest.mark.parametrize("timeout", [True, 0, 31, math.inf, math.nan])
def test_multi_rpc_lifecycle_profile_has_a_finite_operator_timeout_budget(timeout):
    with pytest.raises(ValueError, match="timeout"):
        SessionConfig(cli=None, workspace="not-opened-by-config", timeout=timeout)
