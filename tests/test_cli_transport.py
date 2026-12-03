"""Tests for the headless ``lightcraft-cli`` transport.

These stub ``subprocess.run`` instead of a real LightCraft install, so they run
in CI without Rust and without the app. What they pin down is the contract on
this side of the process boundary: argument construction, exit-code handling,
and JSON-lines parsing.
"""

from __future__ import annotations

import json
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from dcc_mcp_lightcraft.cli_transport import CliError, CliNotFound, CliTransport


def _stub(tmp_path: Path) -> Path:
    """Create an empty file that passes the constructor's existence check."""
    path = tmp_path / "lightcraft-cli"
    path.write_text("", encoding="utf-8")
    return path


def _capture(monkeypatch, stdout: str = "", *, returncode: int = 0, stderr: str = ""):
    """Stub ``subprocess.run`` and return the list of captured argv lists."""
    captured: list[list[str]] = []

    def fake_run(command, **kwargs):
        captured.append(list(command))
        return subprocess.CompletedProcess(command, returncode, stdout=stdout, stderr=stderr)

    monkeypatch.setattr(subprocess, "run", fake_run)
    return captured


def test_missing_binary_raises_not_found(tmp_path):
    with pytest.raises(CliNotFound):
        CliTransport(tmp_path / "does-not-exist")


def test_commands_uses_commands_json(tmp_path, monkeypatch):
    captured = _capture(monkeypatch, '[{"id":"photo.inspect"},{"id":"develop.controls"}]')
    stub = _stub(tmp_path)

    assert CliTransport(stub).commands() == [{"id": "photo.inspect"}, {"id": "develop.controls"}]
    assert captured == [[str(stub), "commands", "--json"]]


def test_commands_parses_object_with_commands_key(tmp_path, monkeypatch):
    _capture(monkeypatch, '{"commands":[{"id":"library.info"}]}')

    assert CliTransport(_stub(tmp_path)).commands() == [{"id": "library.info"}]


def test_commands_tolerates_an_unexpected_shape(tmp_path, monkeypatch):
    """An unrecognised payload yields an empty table rather than a crash."""
    _capture(monkeypatch, '{"unexpected":true}')

    assert CliTransport(_stub(tmp_path)).commands() == []


def test_controls_uses_controls_json(tmp_path, monkeypatch):
    captured = _capture(monkeypatch, '[{"id":"exposure","label":"Exposure"}]')
    transport = CliTransport(_stub(tmp_path))

    assert transport.controls() == [{"id": "exposure", "label": "Exposure"}]
    assert captured == [[str(transport.binary), "controls", "--json"]]


def test_controls_parses_object_with_controls_key(tmp_path, monkeypatch):
    _capture(monkeypatch, '{"controls":[{"id":"contrast"}]}')

    assert CliTransport(_stub(tmp_path)).controls() == [{"id": "contrast"}]


def test_run_command_puts_the_command_id_before_params(tmp_path, monkeypatch):
    """``key=value`` words attach to the command id that precedes them."""
    captured = _capture(monkeypatch, '{"command":"photo.inspect","ok":true,"result":{"width":10},"ms":3}')
    transport = CliTransport(_stub(tmp_path))

    result = transport.run_command("photo.inspect", {"path": "a.png", "verbose": True})

    assert result == {"width": 10}
    assert captured == [
        [str(transport.binary), "run", "photo.inspect", "path=a.png", "verbose=true"],
    ]


def test_run_command_without_params_uses_bare_run(tmp_path, monkeypatch):
    captured = _capture(monkeypatch, '{"command":"engine.status","ok":true,"result":null,"ms":1}')

    assert CliTransport(_stub(tmp_path)).run_command("engine.status") is None
    assert captured[0][1:] == ["run", "engine.status"]


def test_run_command_reports_an_error_envelope(tmp_path, monkeypatch):
    _capture(monkeypatch, '{"command":"photo.inspect","ok":false,"error":"unknown command","ms":1}')

    with pytest.raises(CliError, match="unknown command"):
        CliTransport(_stub(tmp_path)).run_command("photo.inspect")


def test_run_command_reads_json_lines(tmp_path, monkeypatch):
    """Progress lines around the payload are ignored; the reply line is parsed."""
    _capture(
        monkeypatch,
        'loading library...\n{"command":"library.info","ok":true,"result":{"photos":2},"ms":4}\n',
    )

    assert CliTransport(_stub(tmp_path)).run_command("library.info") == {"photos": 2}


def test_run_command_without_a_json_reply_is_an_error(tmp_path, monkeypatch):
    _capture(monkeypatch, "no output here")

    with pytest.raises(CliError, match="no JSON reply"):
        CliTransport(_stub(tmp_path)).run_command("library.info")


def test_library_info_uses_a_library_override(tmp_path, monkeypatch):
    captured = _capture(monkeypatch, '{"command":"library.info","ok":true,"result":{"photos":1},"ms":2}')
    transport = CliTransport(_stub(tmp_path))

    assert transport.library_info("/some/library") == {"photos": 1}
    assert captured == [[str(transport.binary), "run", "--library", "/some/library", "library.info"]]


def test_library_info_uses_demo_mode(tmp_path, monkeypatch):
    captured = _capture(monkeypatch, '{"command":"library.info","ok":true,"result":{},"ms":2}')
    transport = CliTransport(_stub(tmp_path))

    transport.library_info(demo=True)

    assert captured == [[str(transport.binary), "run", "--demo", "library.info"]]


def test_library_info_rejects_a_non_object_result(tmp_path, monkeypatch):
    _capture(monkeypatch, '{"command":"library.info","ok":true,"result":[1,2],"ms":2}')

    with pytest.raises(CliError, match="non-object result"):
        CliTransport(_stub(tmp_path)).library_info()


def test_no_authority_flags_in_any_argv(tmp_path, monkeypatch):
    """LightCraft has no read/write-root authority flags; the adapter invents none."""
    captured = _capture(monkeypatch, '{"command":"library.info","ok":true,"result":{},"ms":1}')
    transport = CliTransport(_stub(tmp_path))

    transport.commands()
    transport.controls()
    transport.run_command("photo.inspect", {"path": "a.png"})
    transport.library_info("/some/library")
    assert "serve" not in [word for argv in captured for word in argv]
    assert "methods" not in [word for argv in captured for word in argv]
    for argv in captured:
        assert not any("root" in word.lower() for word in argv)


def test_non_zero_exit_is_reported(tmp_path, monkeypatch):
    _capture(monkeypatch, "", returncode=3, stderr="boom")

    with pytest.raises(CliError, match="exit 3"):
        CliTransport(_stub(tmp_path)).run(["commands"])


def test_empty_output_raises(tmp_path, monkeypatch):
    _capture(monkeypatch, "")

    with pytest.raises(CliError, match="no JSON|no output"):
        CliTransport(_stub(tmp_path)).commands()


def test_json_is_recovered_from_surrounding_output(tmp_path, monkeypatch):
    """Upstream writes progress lines around the payload in some subcommands."""
    _capture(monkeypatch, "loading catalog...\n" + json.dumps({"commands": [{"id": "file.new"}]}))

    assert CliTransport(_stub(tmp_path)).commands() == [{"id": "file.new"}]


def test_timeout_reports_the_bound_that_applied(tmp_path, monkeypatch):
    """A per-call override replaces the default, and the message must say so."""

    def timed_out(command, **kwargs):
        raise subprocess.TimeoutExpired(command, kwargs.get("timeout"))

    monkeypatch.setattr(subprocess, "run", timed_out)

    with pytest.raises(CliError, match="timed out after 5.0s"):
        CliTransport(_stub(tmp_path)).run(["commands"], timeout_secs=5.0)


def test_uses_default_timeout_when_no_override_is_given(tmp_path, monkeypatch):
    captured = {}

    def record(command, **kwargs):
        captured["timeout"] = kwargs.get("timeout")
        return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", record)
    CliTransport(_stub(tmp_path), timeout_secs=7.5).run(["commands"])

    assert captured["timeout"] == 7.5


def test_executable_stub_still_works(tmp_path):
    """The real subprocess path works with an executable script on both platforms."""
    if sys.platform == "win32":
        path = tmp_path / "lightcraft-cli.bat"
        path.write_text('@echo off\r\necho [{"id":"library.info"}]\r\n', encoding="utf-8")
    else:
        path = tmp_path / "lightcraft-cli"
        body = "#!/bin/sh\nprintf '%s\\n' '[{\"id\":\"library.info\"}]'\n"
        path.write_text(body, encoding="utf-8")
        path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    assert CliTransport(path).commands() == [{"id": "library.info"}]
