"""Tests for owned-library confinement, env isolation, and exposure round trips."""

from __future__ import annotations

import json
import os
import stat
import sys
from pathlib import Path

import pytest

from dcc_mcp_lightcraft.cli_transport import CliTransport
from dcc_mcp_lightcraft.owned_library import (
    OwnedLibrary,
    OwnedLibraryError,
    ensure_healthy_library_info,
    find_exposure_control,
    is_lock_file_present,
    run_exposure_round_trip,
    validate_export_name,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


def _make_fake_cli(tmp_path: Path, script_body: str) -> Path:
    """Create a tiny executable Python-backed CLI stub for subprocess tests."""
    helper = tmp_path / "fake_lightcraft_cli.py"
    helper.write_text(script_body, encoding="utf-8")
    if sys.platform == "win32":
        launcher = tmp_path / "lightcraft-cli.cmd"
        launcher.write_text(f'@echo off\r\n"{sys.executable}" "{helper}" %*\r\n', encoding="utf-8")
    else:
        launcher = tmp_path / "lightcraft-cli"
        launcher.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{helper}" "$@"\n', encoding="utf-8")
        launcher.chmod(launcher.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return launcher


def test_owned_library_creates_isolated_dirs_and_env(tmp_path: Path) -> None:
    owned = OwnedLibrary(tmp_path)
    assert owned.library.is_dir()
    assert owned.config.is_dir()
    assert owned.exports.is_dir()
    assert owned.temp.is_dir()
    assert owned.private.parent == tmp_path.resolve()

    env = owned.env()
    assert env["LIGHTCRAFT_CONFIG_DIR"] == str(owned.config)
    assert env["TMPDIR"] == str(owned.temp)
    assert env["TMP"] == str(owned.temp)
    assert env["TEMP"] == str(owned.temp)
    owned.verify_boundaries()


def test_owned_library_rejects_missing_or_file_workspace(tmp_path: Path) -> None:
    with pytest.raises(OwnedLibraryError):
        OwnedLibrary(tmp_path / "does-not-exist")
    file_path = tmp_path / "not-a-dir"
    file_path.write_text("x", encoding="utf-8")
    with pytest.raises(OwnedLibraryError):
        OwnedLibrary(file_path)


def test_owned_library_refuses_symlink_workspace_and_lock(tmp_path: Path) -> None:
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    try:
        link.symlink_to(real, target_is_directory=True)
    except OSError:
        pytest.skip("symlinks are unavailable in this environment")

    with pytest.raises(OwnedLibraryError, match="symlink"):
        OwnedLibrary(link)

    owned = OwnedLibrary(real)
    lock_target = tmp_path / "outside.lock"
    lock_target.write_text("foreign", encoding="utf-8")
    lock_link = owned.library / "catalog.lock"
    lock_link.symlink_to(lock_target)
    with pytest.raises(OwnedLibraryError, match="regular file"):
        owned.verify_boundaries()


def test_owned_library_detects_removed_catalog_lock(tmp_path: Path) -> None:
    owned = OwnedLibrary(tmp_path)
    lock_file = owned.library / "catalog.lock"
    lock_file.write_text("", encoding="utf-8")
    owned.verify_boundaries()
    assert is_lock_file_present(owned)

    lock_file.unlink()
    assert not is_lock_file_present(owned)
    with pytest.raises(OwnedLibraryError, match="removed"):
        owned.verify_boundaries()


@pytest.mark.parametrize(
    "bad_name",
    ["", "../escape.png", "dir/out.png", "dir\\out.png", "image.jpg", ".hidden.png", "a..b.png"],
)
def test_validate_export_name_rejects_unsafe_names(bad_name: str) -> None:
    with pytest.raises(OwnedLibraryError):
        validate_export_name(bad_name)


def test_reserve_export_path_is_create_new_only(tmp_path: Path) -> None:
    owned = OwnedLibrary(tmp_path)
    target = owned.reserve_export_path("exposure_out.png")
    assert target == owned.exports / "exposure_out.png"
    target.write_bytes(b"png")
    with pytest.raises(OwnedLibraryError, match="already exists"):
        owned.reserve_export_path("exposure_out.png")


def test_ensure_healthy_library_info_rejects_errors() -> None:
    ensure_healthy_library_info({"persistent": True, "lastError": None, "unsavedError": None})
    with pytest.raises(OwnedLibraryError, match="lastError"):
        ensure_healthy_library_info({"lastError": "corrupt catalog"})
    with pytest.raises(OwnedLibraryError, match="unsavedError"):
        ensure_healthy_library_info({"unsavedError": "disk full"})


def test_find_exposure_control_prefers_exact_then_suffix_then_label() -> None:
    assert find_exposure_control([{"id": "contrast"}, {"id": "exposure"}]) == {"id": "exposure"}
    assert find_exposure_control([{"id": "light.exposure", "min": -5, "max": 5}]) == {
        "id": "light.exposure",
        "min": -5,
        "max": 5,
    }
    assert find_exposure_control([{"id": "ctrl_1", "label": "Exposure"}]) == {"id": "ctrl_1", "label": "Exposure"}
    assert find_exposure_control([{"id": "contrast", "label": "Contrast"}]) is None


def test_cli_transport_env_isolation_does_not_mutate_os_environ(tmp_path: Path) -> None:
    cli = _make_fake_cli(
        tmp_path,
        "import json, os, sys\n"
        "print(json.dumps({'command': 'library.info', 'ok': True, 'result': "
        "{'config': os.environ.get('LIGHTCRAFT_CONFIG_DIR')}}))\n",
    )
    owned = OwnedLibrary(tmp_path / "ws" if (tmp_path / "ws").exists() else tmp_path)
    prior = os.environ.get("LIGHTCRAFT_CONFIG_DIR")
    info = CliTransport(cli).library_info(owned.library, env=owned.env())
    assert info == {"config": str(owned.config)}
    assert os.environ.get("LIGHTCRAFT_CONFIG_DIR") == prior


def test_owned_library_detects_replaced_catalog_lock(tmp_path: Path) -> None:
    owned = OwnedLibrary(tmp_path)
    lock_file = owned.library / "catalog.lock"
    lock_file.write_text("first", encoding="utf-8")
    owned.verify_boundaries()

    replacement = tmp_path / "replacement.lock"
    replacement.write_text("second", encoding="utf-8")
    os.replace(replacement, lock_file)
    with pytest.raises(OwnedLibraryError, match="identity changed"):
        owned.verify_boundaries()


def test_exposure_round_trip_with_fake_cli(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    sample_png = workspace / "sample.png"
    sample_png.write_bytes(b"\x89PNG\r\n\x1a\n")
    state_file = tmp_path / "state.json"
    state_file.write_text(json.dumps({"exposure": 0.0, "imported": []}), encoding="utf-8")
    cli = _make_fake_cli(
        tmp_path,
        "import json, os, pathlib, sys\n"
        f"state_path = pathlib.Path({str(state_file)!r})\n"
        "args = sys.argv[1:]\n"
        "if args[:2] == ['commands', '--json']:\n"
        "    print(json.dumps([{'id': 'library.info'}, {'id': 'develop.set'}, {'id': 'develop.get'}]))\n"
        "elif args[:2] == ['controls', '--json']:\n"
        "    print(json.dumps([{'id': 'light.exposure', 'label': 'Exposure', 'min': -5.0, 'max': 5.0}]))\n"
        "elif args and args[0] == 'run':\n"
        "    rest = args[1:]\n"
        "    lib = None\n"
        "    imports = []\n"
        "    while rest and rest[0].startswith('--'):\n"
        "        flag = rest.pop(0)\n"
        "        if flag == '--library':\n"
        "            lib = pathlib.Path(rest.pop(0))\n"
        "        elif flag == '--import':\n"
        "            imports.append(rest.pop(0))\n"
        "        else:\n"
        "            raise SystemExit(2)\n"
        "    cmd = rest[0]\n"
        "    params = {}\n"
        "    for item in rest[1:]:\n"
        "        k, v = item.split('=', 1)\n"
        "        try:\n"
        "            params[k] = json.loads(v)\n"
        "        except json.JSONDecodeError:\n"
        "            params[k] = v\n"
        "    data = json.loads(state_path.read_text(encoding='utf-8'))\n"
        "    if cmd == 'library.info':\n"
        "        assert os.environ.get('LIGHTCRAFT_CONFIG_DIR')\n"
        "        if lib is not None and not (lib / 'catalog.lock').exists():\n"
        "            (lib / 'catalog.lock').write_text('', encoding='utf-8')\n"
        "        print(json.dumps({'command': cmd, 'ok': True, 'result': {'persistent': True}}))\n"
        "    elif cmd == 'develop.set':\n"
        "        assert imports, 'develop.set requires --import to select an active photo'\n"
        "        assert params['control'] == 'light.exposure'\n"
        "        for p in imports:\n"
        "            if p not in data['imported']:\n"
        "                data['imported'].append(p)\n"
        "        data['exposure'] = params['value']\n"
        "        state_path.write_text(json.dumps(data), encoding='utf-8')\n"
        "        print(json.dumps({'command': cmd, 'ok': True, 'result': {}}))\n"
        "    elif cmd == 'develop.get':\n"
        "        assert imports, 'develop.get requires --import to re-select the photo'\n"
        "        assert 'control' not in params, 'develop.get does not take a control parameter'\n"
        "        assert imports[0] in data['imported']\n"
        "        print(json.dumps({'command': cmd, 'ok': True, 'result': {'light': {'exposure': data['exposure']}}}))\n"
        "    else:\n"
        "        print(json.dumps({'command': cmd, 'ok': False, 'error': 'unexpected command'}))\n"
        "else:\n"
        "    raise SystemExit(2)\n",
    )
    owned = OwnedLibrary(workspace)
    result = run_exposure_round_trip(CliTransport(cli), owned, exposure_value=0.5, import_path=sample_png)
    assert result["ok"] is True
    assert result["status"] == "completed"
    assert result["control"] == "light.exposure"
    assert result["readback_value"] == 0.5
    assert result["retry_safe"] is False
    assert is_lock_file_present(owned)


def test_exposure_round_trip_rejects_flat_value_shape_for_dotted_control(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    cli = _make_fake_cli(
        tmp_path,
        "import json, sys\n"
        "args = sys.argv[1:]\n"
        "if args[:2] == ['commands', '--json']:\n"
        "    print(json.dumps([{'id': 'library.info'}, {'id': 'develop.set'}, {'id': 'develop.get'}]))\n"
        "elif args[:2] == ['controls', '--json']:\n"
        "    print(json.dumps([{'id': 'light.exposure', 'min': -5.0, 'max': 5.0}]))\n"
        "elif 'develop.get' in args:\n"
        "    print(json.dumps({'command': 'develop.get', 'ok': True, 'result': {'value': 0.5}}))\n"
        "elif 'develop.set' in args:\n"
        "    print(json.dumps({'command': 'develop.set', 'ok': True, 'result': {}}))\n"
        "else:\n"
        "    print(json.dumps({'command': 'library.info', 'ok': True, 'result': {'persistent': True}}))\n",
    )
    result = run_exposure_round_trip(CliTransport(cli), OwnedLibrary(workspace), exposure_value=0.5)
    assert result["ok"] is False
    assert result["status"] == "mismatch"
    assert result["readback_value"] is None


def test_exposure_round_trip_skips_unknown_command_override_before_mutation(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    counter = tmp_path / "set_calls.txt"
    cli = _make_fake_cli(
        tmp_path,
        "import json, pathlib, sys\n"
        f"counter = pathlib.Path({str(counter)!r})\n"
        "args = sys.argv[1:]\n"
        "if args[:2] == ['commands', '--json']:\n"
        "    print(json.dumps([{'id': 'library.info'}, {'id': 'develop.set'}, {'id': 'develop.get'}]))\n"
        "elif args[:2] == ['controls', '--json']:\n"
        "    print(json.dumps([{'id': 'light.exposure', 'min': -5.0, 'max': 5.0}]))\n"
        "elif 'develop.set' in args:\n"
        "    counter.write_text('mutated', encoding='utf-8')\n"
        "    print(json.dumps({'command': 'develop.set', 'ok': True, 'result': {}}))\n"
        "else:\n"
        "    print(json.dumps({'command': 'library.info', 'ok': True, 'result': {'persistent': True}}))\n",
    )
    result = run_exposure_round_trip(
        CliTransport(cli),
        OwnedLibrary(workspace),
        exposure_value=0.5,
        get_command="develop.missing",
    )
    assert result["ok"] is True
    assert result["status"] == "skipped"
    assert result["set_command"] == "develop.set"
    assert result["get_command"] is None
    assert not counter.exists()


def test_cli_transport_run_command_places_import_before_command_id(tmp_path: Path) -> None:
    sample = tmp_path / "photo.png"
    sample.write_bytes(b"png")
    cli = _make_fake_cli(
        tmp_path,
        "import json, sys\n"
        "print(json.dumps({'command': 'develop.set', 'ok': True, 'result': {'argv': sys.argv[1:]}}))\n",
    )
    result = CliTransport(cli).run_command(
        "develop.set",
        {"control": "light.exposure", "value": 0.25},
        library=tmp_path / "lib",
        import_path=sample,
    )
    argv = result["argv"]
    assert argv[:5] == ["run", "--library", str(tmp_path / "lib"), "--import", str(sample)]
    assert argv[5] == "develop.set"


def test_exposure_round_trip_skips_when_host_lacks_set_get(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    cli = _make_fake_cli(
        tmp_path,
        "import json, sys\n"
        "args = sys.argv[1:]\n"
        "if args[:2] == ['commands', '--json']:\n"
        "    print(json.dumps([{'id': 'library.info'}]))\n"
        "elif args[:2] == ['controls', '--json']:\n"
        "    print(json.dumps([{'id': 'exposure', 'min': -5.0, 'max': 5.0}]))\n"
        "elif args and args[0] == 'run':\n"
        "    print(json.dumps({'command': 'library.info', 'ok': True, 'result': {'persistent': True}}))\n"
        "else:\n"
        "    raise SystemExit(2)\n",
    )
    result = run_exposure_round_trip(CliTransport(cli), OwnedLibrary(workspace), exposure_value=0.25)
    assert result["ok"] is True
    assert result["status"] == "skipped"
    assert result["retry_safe"] is False


def test_exposure_round_trip_rejects_out_of_range_and_never_retries(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    counter = tmp_path / "calls.txt"
    cli = _make_fake_cli(
        tmp_path,
        "import json, pathlib, sys\n"
        f"counter = pathlib.Path({str(counter)!r})\n"
        "args = sys.argv[1:]\n"
        "if args[:2] == ['commands', '--json']:\n"
        "    print(json.dumps([{'id': 'library.info'}, {'id': 'develop.set'}, {'id': 'develop.get'}]))\n"
        "elif args[:2] == ['controls', '--json']:\n"
        "    print(json.dumps([{'id': 'exposure', 'min': -2.0, 'max': 2.0}]))\n"
        "elif 'develop.set' in args:\n"
        "    prior = int(counter.read_text()) if counter.exists() else 0\n"
        "    counter.write_text(str(prior + 1))\n"
        "    print(json.dumps({'command': 'develop.set', 'ok': False, 'error': 'boom'}))\n"
        "else:\n"
        "    print(json.dumps({'command': 'library.info', 'ok': True, 'result': {}}))\n",
    )
    with pytest.raises(OwnedLibraryError, match="above control maximum"):
        run_exposure_round_trip(CliTransport(cli), OwnedLibrary(workspace), exposure_value=10.0)
    assert not counter.exists()

    with pytest.raises(OwnedLibraryError, match="without automatic retry"):
        run_exposure_round_trip(CliTransport(cli), OwnedLibrary(workspace), exposure_value=0.5)
    assert counter.read_text() == "1"


def test_runtime_qualification_receipt_is_valid_and_honest() -> None:
    receipt_path = REPO_ROOT / "docs" / "runtime-qualification.json"
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    upstream = receipt["upstream"]
    assert upstream["repository"] == "storytold/lightcraft"
    assert isinstance(upstream["tag"], str) and upstream["tag"].startswith("v")
    assert isinstance(upstream["source_commit"], str) and len(upstream["source_commit"]) == 40
    assert isinstance(upstream["catalog_format"], int) and upstream["catalog_format"] >= 1
    assert upstream["release_assets"]
    assert receipt["qualification_status"] in {"pending_native_cli_verification", "qualified"}
    checks = receipt["checks"]
    if receipt["qualification_status"] == "pending_native_cli_verification":
        assert all(status != "verified_live" for status in checks.values())
        assert "not_verified" in checks.values()
