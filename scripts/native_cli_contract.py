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
import os
import struct
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from dcc_mcp_lightcraft.cli_transport import CliError, CliTransport  # noqa: E402
from dcc_mcp_lightcraft.owned_library import (  # noqa: E402
    OwnedLibrary,
    OwnedLibraryError,
    ensure_healthy_library_info,
    find_exposure_control,
    run_exposure_round_trip,
)


def _write_sample_png(path: Path, width: int = 8, height: int = 8) -> Path:
    """Write a tiny valid RGB PNG using only the Python standard library."""

    def chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    raw_rows = bytearray()
    for y in range(height):
        raw_rows.append(0)  # filter type 0 (None)
        for x in range(width):
            raw_rows.extend((x * 32 % 256, y * 32 % 256, 128))
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    png = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(bytes(raw_rows)))
        + chunk(b"IEND", b"")
    )
    path.write_bytes(png)
    return path


def _probe_mcp_initialize(cli: Path, owned: OwnedLibrary, timeout_secs: float = 20.0) -> tuple[bool, str]:
    """Perform a single stdio JSON-RPC 2.0 initialize handshake against ``mcp``."""
    request = (
        json.dumps(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {},
                    "clientInfo": {"name": "dcc-mcp-lightcraft-contract", "version": "0.3.0"},
                },
            }
        )
        + "\n"
    )
    run_env = {**os.environ, **owned.env()}
    try:
        completed = subprocess.run(
            [str(cli), "mcp", "--headless", "--library", str(owned.library)],
            input=request,
            capture_output=True,
            text=True,
            timeout=timeout_secs,
            env=run_env,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return False, f"mcp initialize timed out after {timeout_secs}s"
    except OSError as exc:
        return False, f"cannot run mcp server: {exc}"

    if completed.returncode != 0:
        detail = completed.stderr.strip() or completed.stdout.strip() or "no output"
        return False, f"mcp exited with {completed.returncode}: {detail}"

    for line in completed.stdout.splitlines():
        text = line.strip()
        if not text:
            continue
        try:
            reply = json.loads(text)
        except json.JSONDecodeError:
            continue
        if isinstance(reply, dict) and reply.get("id") == 1:
            result = reply.get("result")
            version = result.get("protocolVersion") if isinstance(result, dict) else None
            if isinstance(version, str) and version:
                return True, version
            return False, f"unexpected initialize reply: {reply}"
    return False, f"no initialize JSON-RPC reply on stdout (stderr: {completed.stderr.strip()})"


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

    try:
        version = transport.run(["--version"]).strip()
    except CliError as exc:
        version = None
        contract.check("cli_version_reported", False, str(exc))
    else:
        contract.check("cli_version_reported", bool(version), version)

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
    exposure_control = find_exposure_control(controls)
    contract.check(
        "exposure_control_discovered",
        exposure_control is not None,
        exposure_control.get("id") if isinstance(exposure_control, dict) else None,
    )

    info = transport.library_info()
    contract.check("library_info_object", isinstance(info, dict), type(info).__name__)

    with tempfile.TemporaryDirectory(prefix="lightcraft-contract-") as workspace:
        owned = OwnedLibrary(workspace)
        owned_info = transport.library_info(owned.library, env=owned.env())
        owned.verify_boundaries()
        ensure_healthy_library_info(owned_info)
        contract.check("owned_library_info_object", isinstance(owned_info, dict), type(owned_info).__name__)
        contract.check(
            "owned_library_persistent",
            owned_info.get("persistent") is True,
            owned_info.get("persistent"),
        )

        sample_png = _write_sample_png(Path(workspace) / "sample.png")
        try:
            rt = run_exposure_round_trip(
                transport,
                owned,
                exposure_value=0.5,
                import_path=sample_png,
            )
        except (CliError, OwnedLibraryError) as exc:
            contract.check("exposure_round_trip_ok", False, str(exc))
        else:
            contract.check(
                "exposure_round_trip_ok",
                bool(rt.get("ok")) and rt.get("status") == "completed",
                {
                    "status": rt.get("status"),
                    "control": rt.get("control"),
                    "requested": rt.get("requested_value"),
                    "readback": rt.get("readback_value"),
                },
            )

    try:
        top_help = transport.run(["--help"]).strip()
    except CliError as exc:
        help_ok = False
        help_detail = str(exc)
    else:
        help_ok = bool(top_help) and any("mcp" in line.split() for line in top_help.splitlines())
        help_detail = f"{len(top_help)} chars"
    contract.check("cli_help_lists_mcp", help_ok, help_detail)

    with tempfile.TemporaryDirectory(prefix="lightcraft-mcp-contract-") as mcp_workspace:
        mcp_owned = OwnedLibrary(mcp_workspace)
        mcp_ok, mcp_detail = _probe_mcp_initialize(cli, mcp_owned)
        mcp_owned.verify_boundaries()
        contract.check("mcp_initialize_handshake", mcp_ok, mcp_detail)

    report = {
        "ok": contract.ok,
        "cli": str(cli),
        "cli_version": version,
        "checks": contract.checks,
        "command_count": len(commands),
        "control_count": len(controls),
        "exposure_control_id": exposure_control.get("id") if isinstance(exposure_control, dict) else None,
    }
    (output / "contract.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    if not contract.ok:
        print(json.dumps([check for check in contract.checks if not check["ok"]], indent=2))
        return 1
    print(f"native CLI contract passed: {len(contract.checks)} checks, {len(commands)} commands")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
