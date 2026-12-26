"""Headless driving of LightCraft through its ``lightcraft-cli`` subprocess.

This is the primary automation path: it needs no window, no display server and
no control channel, and it is the only path that works in CI.

The command set is discovered at runtime rather than declared here, because
upstream ships new minor versions continuously and grows the command table with
them. ``lightcraft-cli commands --json`` publishes that table, so a hardcoded
list would be stale on the next upstream release.

LightCraft differs from the sibling PhotoCraft adapter in three ways that are
easy to copy wrong:

* **No file-authority flags.** LightCraft has no ``--automation-read-root`` or
  ``--automation-write-root``: the headless CLI imports the files it is given
  and writes where the command asks. The adapter therefore does not invent a
  root model that upstream does not enforce.
* **One-shot ``run``, not a ``serve`` session.** ``run`` accepts one or more
  command ids plus ``key=value`` arguments and prints one JSON line per command:
  ``{"command", "ok", "result"|"error", "ms"}``. There is no stdin/stdout
  ``serve`` loop and no ``methods`` request in ``lightcraft-cli``; the control
  protocol's method list belongs to the desktop app's control channel.
* **Library-centric, not document-centric.** There is no ``doc.new`` /
  ``doc.open`` / ``doc.inspect`` document model. State lives in a library
  (a folder with ``catalog.snap`` and ``catalog.log``), inspected with engine
  commands such as ``library.info``, ``photo.inspect`` and ``develop.controls``.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

from .host import CLI_BINARY, find_binary

DEFAULT_TIMEOUT_SECS = 120.0


class CliError(RuntimeError):
    """A ``lightcraft-cli`` invocation failed."""


class CliNotFound(CliError):
    """The ``lightcraft-cli`` binary could not be located."""


class CliTransport:
    """Run ``lightcraft-cli`` subcommands and parse their JSON output."""

    def __init__(
        self,
        binary: str | Path | None = None,
        *,
        timeout_secs: float = DEFAULT_TIMEOUT_SECS,
    ) -> None:
        resolved = Path(binary) if binary is not None else find_binary(CLI_BINARY)
        # An explicitly configured path is checked too: a stale LIGHTCRAFT_CLI
        # should fail here with a clear message rather than surfacing as an
        # opaque subprocess spawn error on the first tool call.
        if resolved is None or not resolved.is_file():
            raise CliNotFound("lightcraft-cli was not found; install LightCraft or set LIGHTCRAFT_CLI to its path")
        self._binary = str(resolved)
        self._timeout_secs = timeout_secs

    @property
    def binary(self) -> str:
        return self._binary

    def run(
        self,
        args: list[str],
        *,
        timeout_secs: float | None = None,
        env: dict[str, str] | None = None,
    ) -> str:
        """Run one subcommand and return its stdout, raising on a non-zero exit."""
        command = [self._binary, *args]
        applied = self._timeout_secs if timeout_secs is None else timeout_secs
        run_env = None if env is None else {**os.environ, **env}
        try:
            completed = subprocess.run(
                command,
                capture_output=True,
                text=True,
                timeout=applied,
                env=run_env,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            # Report the bound that actually applied: a per-call override
            # replaces the instance default, and quoting the default would
            # misreport why the call failed.
            raise CliError(f"{' '.join(command)} timed out after {applied}s") from exc
        except OSError as exc:
            raise CliError(f"cannot run {self._binary}: {exc}") from exc

        if completed.returncode != 0:
            detail = completed.stderr.strip() or completed.stdout.strip() or "no output"
            raise CliError(f"{' '.join(command)} failed with exit {completed.returncode}: {detail}")
        return completed.stdout

    def commands(self) -> list[dict[str, Any]]:
        """Return the engine command table, which the CLI publishes as JSON."""
        output = self.run(["commands", "--json"])
        payload = _parse_json(output, "commands")
        if isinstance(payload, list):
            return [item for item in payload if isinstance(item, dict)]
        if isinstance(payload, dict):
            commands = payload.get("commands")
            if isinstance(commands, list):
                return [item for item in commands if isinstance(item, dict)]
        return []

    def controls(self) -> list[dict[str, Any]]:
        """Return develop-control metadata (id, label, range) from the host."""
        output = self.run(["controls", "--json"])
        payload = _parse_json(output, "controls")
        if isinstance(payload, list):
            return [item for item in payload if isinstance(item, dict)]
        if isinstance(payload, dict):
            controls = payload.get("controls")
            if isinstance(controls, list):
                return [item for item in controls if isinstance(item, dict)]
        return []

    def run_command(
        self,
        command_id: str,
        params: dict[str, Any] | None = None,
        *,
        library: str | Path | None = None,
        import_path: str | Path | None = None,
        env: dict[str, str] | None = None,
    ) -> Any:
        """Run one engine command in a fresh headless session.

        ``run`` prints one JSON line per command. Values are passed as
        ``key=value`` words, where values that parse as JSON keep their type and
        everything else stays a string -- exactly the CLI's own rule.
        """
        args = ["run"]
        if library is not None:
            args += ["--library", str(library)]
        if import_path is not None:
            args += ["--import", str(import_path)]
        args.append(command_id)
        # ``key=value`` words attach to the command that precedes them; putting
        # them before the id makes the CLI treat the first one as a command id.
        for key, value in (params or {}).items():
            args.append(f"{key}={_encode_value(value)}")
        output = self.run(args, env=env)
        return _parse_run_result(output, command_id, self._binary)

    def library_info(
        self,
        library: str | Path | None = None,
        *,
        demo: bool = False,
        env: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """Inspect a library with ``library.info`` in a fresh headless session."""
        args = ["run"]
        if demo:
            args.append("--demo")
        elif library is not None:
            args += ["--library", str(library)]
        args.append("library.info")
        output = self.run(args, env=env)
        result = _parse_run_result(output, "library.info", self._binary)
        if not isinstance(result, dict):
            raise CliError("library.info returned a non-object result")
        return result


def _encode_value(value: Any) -> str:
    """Render one argument value the way the CLI expects."""
    if isinstance(value, str):
        return value
    return json.dumps(value)


def _parse_run_result(output: str, command_id: str, binary: str) -> Any:
    """Read the single JSON-lines reply emitted by ``lightcraft-cli run``."""
    for raw in reversed(output.splitlines()):
        line = raw.strip()
        if not line:
            continue
        try:
            reply = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(reply, dict):
            continue
        if reply.get("ok") is not True:
            raise CliError(f"lightcraft-cli run {command_id} reported: {reply.get('error') or 'unknown error'}")
        return reply.get("result")
    raise CliError(f"lightcraft-cli run {command_id} produced no JSON reply")


def _parse_json(output: str, what: str) -> Any:
    text = output.strip()
    if not text:
        raise CliError(f"lightcraft-cli {what} produced no output")
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        # Upstream writes progress or warnings around the JSON payload in some
        # subcommands, so fall back to the last line that parses as JSON.
        for line in reversed(text.splitlines()):
            line = line.strip()
            if not line:
                continue
            try:
                return json.loads(line)
            except json.JSONDecodeError:
                continue
    raise CliError(f"lightcraft-cli {what} produced no JSON")
