#!/usr/bin/env python3
"""Optional acceptance against a genuine, digest-verified LightCraft CLI.

Run only in CI's ``native-cli`` job, after the official Linux tarball has been
downloaded and its SHA-256 checked. This script does not fake a host: it points
the adapter's real :class:`CliTransport` at the unpacked ``lightcraft-cli``
binary and asserts that the surfaces the adapter depends on are present and
well-formed. No GUI, credentials, gateway or network access is used here.

Usage::

    python scripts/native_cli_contract.py --cli-dir DIR --output DIR

The output directory must not already exist.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from dcc_mcp_lightcraft.cli_transport import CliTransport  # noqa: E402


class Contract:
    """Collect named checks and their evidence without aborting on first failure."""

    def __init__(self) -> None:
        self.checks: list[dict[str, Any]] = []

    def check(self, name: str, condition: bool, detail: Any = None) -> None:
        self.checks.append({"name": name, "ok": bool(condition), "detail": detail})

    @property
    def ok(self) -> bool:
        return all(check["ok"] for check in self.checks)


def _resolve_cli(cli_dir: Path) -> Path:
    """Find ``lightcraft-cli`` directly under an unpacked release directory."""
    direct = cli_dir / "lightcraft-cli"
    if direct.is_file():
        return direct
    matches = sorted(cli_dir.rglob("lightcraft-cli"))
    if len(matches) == 1:
        return matches[0]
    raise SystemExit(f"expected exactly one lightcraft-cli under {cli_dir}, found {len(matches)}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli-dir", required=True, type=Path, help="unpacked official LightCraft release directory")
    parser.add_argument("--output", required=True, type=Path, help="new directory for the JSON report")
    args = parser.parse_args()

    output: Path = args.output
    if output.exists():
        raise SystemExit(f"output directory already exists: {output}")
    output.mkdir(parents=True)

    cli = _resolve_cli(args.cli_dir)
    contract = Contract()
    contract.check("cli_is_file", cli.is_file(), str(cli))
    transport = CliTransport(cli)

    commands = transport.commands()
    contract.check("commands_nonempty", bool(commands), len(commands))
    contract.check(
        "commands_have_ids",
        all(isinstance(item.get("id"), str) and item["id"] for item in commands),
    )
    command_ids = {item.get("id") for item in commands}
    contract.check("library_info_discovered", "library.info" in command_ids)

    controls = transport.controls()
    contract.check("controls_list_shape", isinstance(controls, list), len(controls))

    info = transport.library_info()
    contract.check("library_info_object", isinstance(info, dict), type(info).__name__)

    report = {
        "ok": contract.ok,
        "cli": str(cli),
        "checks": contract.checks,
        "command_count": len(commands),
        "control_count": len(controls),
    }
    (output / "contract.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    if not contract.ok:
        print(json.dumps([check for check in contract.checks if not check["ok"]], indent=2))
        return 1
    print(f"native CLI contract passed: {len(contract.checks)} checks, {len(commands)} commands")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
