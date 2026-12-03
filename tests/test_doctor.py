"""Tests for the doctor self-check.

The doctor is what an agent reads before it calls anything else, so the
distinctions it draws matter more than its formatting. The one that matters
most here: a machine with only the CLI installed is *usable*, not broken,
because every headless capability works without the desktop app.
"""

from __future__ import annotations

import json

import pytest

from dcc_mcp_lightcraft import doctor


@pytest.fixture
def clean_env(monkeypatch):
    for name in doctor.ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


def _no_binaries(monkeypatch, tmp_path):
    """Point detection at an empty directory so the real lookup finds nothing.

    Exercises the real discovery path instead of stubbing ``host.probe``: the
    doctor imports ``probe`` at import time, so patching that module attribute
    would not affect the function the doctor calls. Patching the leaf seams
    keeps the doctor and host agreeing about what "installed" means.
    """
    from dcc_mcp_lightcraft import host

    monkeypatch.setattr(host, "_which", lambda name: None)
    monkeypatch.setattr(host, "_search_dirs", lambda: [tmp_path])
    monkeypatch.setattr(host, "cli_version", lambda *a, **k: None)


def test_missing_host_is_reportable_not_error(monkeypatch, tmp_path, clean_env):
    _no_binaries(monkeypatch, tmp_path)

    report = doctor.doctor_report()

    # A missing host is a state, not a failure: only a malformed configuration
    # earns the "error" status.
    assert report["status"] == "missing_host"
    assert report["headless_ready"] is False
    assert report["ui_ready"] is False


def test_cli_only_is_usable(monkeypatch, tmp_path, clean_env):
    """The CLI alone covers every headless action, so this is not broken."""
    from dcc_mcp_lightcraft import host

    # The executable bit is required on POSIX: discovery gates on
    # os.access(..., os.X_OK), and Windows has no exec bit, so a fixture
    # without chmod passes locally and fails on Linux/macOS.
    cli = tmp_path / ("lightcraft-cli" + host._SUFFIXES[0])
    cli.write_text("", encoding="utf-8")
    cli.chmod(cli.stat().st_mode | 0o111)
    monkeypatch.setattr(host, "_which", lambda name: None)
    monkeypatch.setattr(host, "_search_dirs", lambda: [tmp_path])
    monkeypatch.setattr(host, "cli_version", lambda *a, **k: None)

    report = doctor.doctor_report()

    assert report["status"] == "ok"
    assert report["headless_ready"] is True
    assert report["ui_ready"] is False
    assert report["checks"]["desktop_app"]["status"] == "missing"


def test_env_vars_have_no_token_or_root_entries():
    """Stale token/root settings from sibling adapters are not honoured."""
    assert "LIGHTCRAFT_CLI" in doctor.ENV_VARS
    assert "LIGHTCRAFT_APP" in doctor.ENV_VARS
    assert "LIGHTCRAFT_CONTROL_PORT" in doctor.ENV_VARS
    assert "LIGHTCRAFT_CONFIG_DIR" in doctor.ENV_VARS
    assert "LIGHTCRAFT_LIBRARY" in doctor.ENV_VARS
    assert not any("TOKEN" in name or "ROOT" in name for name in doctor.ENV_VARS)


def test_unset_control_port_is_not_an_error(monkeypatch, tmp_path, clean_env):
    _no_binaries(monkeypatch, tmp_path)

    check = doctor._check_control_port()

    assert check["status"] == "not_configured"
    assert "LIGHTCRAFT_CONTROL_PORT" in check["detail"]


def test_configured_control_port_needs_no_token(monkeypatch, tmp_path, clean_env):
    """The control port is unauthenticated upstream; no credential is required."""
    monkeypatch.setenv("LIGHTCRAFT_CONTROL_PORT", "7878")

    check = doctor._check_control_port()

    assert check["status"] == "ok"
    assert "7878" in check["detail"]


def test_malformed_control_port_is_an_error(monkeypatch, tmp_path, clean_env):
    monkeypatch.setenv("LIGHTCRAFT_CONTROL_PORT", "not-a-port")

    check = doctor._check_control_port()

    assert check["status"] == "error"
    assert check["remediation"]


def test_stale_token_and_root_vars_are_not_reported(monkeypatch, tmp_path, clean_env):
    """Legacy variables from sibling adapters must not appear in the report."""
    monkeypatch.setenv("LIGHTCRAFT_CONTROL_PORT", "7878")
    monkeypatch.setenv("LIGHTCRAFT_CONTROL_TOKEN", "legacy-value")
    monkeypatch.setenv("LIGHTCRAFT_CONTROL_TOKEN_FILE", "/tmp/token")
    monkeypatch.setenv("LIGHTCRAFT_READ_ROOT", "/tmp/read")
    monkeypatch.setenv("LIGHTCRAFT_WRITE_ROOT", "/tmp/write")

    report = doctor.doctor_report()

    serialized = json.dumps(report)
    assert "TOKEN" not in serialized
    assert "ROOT" not in serialized
    assert report["checks"]["control_port"]["status"] == "ok"


def test_report_is_json_serializable(monkeypatch, tmp_path, clean_env):
    _no_binaries(monkeypatch, tmp_path)

    # An agent consumes this as JSON, so a non-serialisable value would fail at
    # the worst moment.
    assert json.dumps(doctor.doctor_report())


def test_main_returns_zero_for_missing_host(monkeypatch, tmp_path, clean_env, capsys):
    _no_binaries(monkeypatch, tmp_path)

    assert doctor.main([]) == 0
    assert "missing_host" in capsys.readouterr().out


def test_main_returns_one_for_configuration_error(monkeypatch, tmp_path, clean_env):
    _no_binaries(monkeypatch, tmp_path)
    monkeypatch.setenv("LIGHTCRAFT_CONTROL_PORT", "nonsense")

    assert doctor.main(["--json"]) == 1


def test_main_json_output_is_parseable(monkeypatch, tmp_path, clean_env, capsys):
    _no_binaries(monkeypatch, tmp_path)

    doctor.main(["--json"])

    report = json.loads(capsys.readouterr().out)
    assert report["dcc"] == "lightcraft"
    assert report["adapter"] == "dcc-mcp-lightcraft"
