"""Independent recipe reconstruction in two new roots through the existing adapter.

This opt-in Linux CI case never imports/copies a native catalog. A recipe is not
a portable native library and does not preserve original photo identity/history.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import socket
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from importlib.metadata import version
from pathlib import Path

from lightcraft_case_client import McpClient
from lightcraft_case_oracles import decode_png, exposure_pixel_contract, library_info_contract
from native_acceptance import _published, attempt, check, exception_receipt, native_json, validate_runtime
from portable_recipe_bundle import (
    build_bundle,
    digest,
    materialize,
    read_bundle,
    require,
    require_complete_state,
    require_replayable_default,
)

ROOT = Path(__file__).resolve().parents[1]


def own_children():
    result = set()
    tasks = list(Path("/proc/self/task").iterdir())
    require(len(tasks) <= 512, "bounded own thread inventory")
    for task in tasks:
        try:
            result.update(int(value) for value in (task / "children").read_text().split())
        except FileNotFoundError:
            continue
    require(len(result) <= 1024, "bounded own child inventory")
    return result


def choose(tools, suffix):
    names = [tool["name"] for tool in tools if tool["name"] == suffix or tool["name"].endswith("__" + suffix)]
    require(len(names) == 1, "one unique live Core tool required: " + suffix)
    return names[0]


def rgba_digest(pixels):
    return hashlib.sha256(bytes(value for pixel in pixels for value in (*pixel, 255))).hexdigest()


@contextmanager
def owned_registry(root, row):
    temporary = tempfile.TemporaryDirectory(prefix="core-registry-", dir=root)
    try:
        yield temporary.name
    finally:
        primary = sys.exc_info()[0] is not None
        try:
            temporary.cleanup()
        except BaseException as exc:
            row["completed"] = False
            row["registry_cleanup_error"] = exception_receipt(exc)
            if not primary:
                raise


def reconstruct(binary, root, payload_bytes, row, report):
    """Normal public Core tools, existing import/exposure/reopen policy only."""
    from dcc_mcp_lightcraft import LightCraftMcpServer

    root.mkdir(mode=0o700)
    payload = materialize(payload_bytes, root / "payload")
    target = payload["recipe"]["settings"]
    workspace = root / "session"
    workspace.mkdir(mode=0o700)
    client, server, port = None, None, None
    row.update(root=str(root), completed=False, attempts=[])
    with owned_registry(root, row) as registry:
        row["registry_dir"] = registry
        try:
            server = LightCraftMcpServer(
                cli=str(binary),
                workspace=workspace,
                input_paths={"original.png": root / "payload/original.png"},
                registry_dir=registry,
                port=0,
            )
            handle = server.start(install_atexit_hook=False)
            port = handle.port
            row.update(core_instance_id=server.instance_id, port=port, input_receipts=server.input_receipts)
            row["core_service_object"] = {
                "owner_pid": os.getpid(),
                "python_object_id": id(server),
                "scope": "in-process object identity only; not a managed Gateway instance ID",
            }
            client = McpClient(handle.mcp_url())
            identity = client.request(
                "initialize",
                {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {},
                    "clientInfo": {"name": "lightcraft-clean-state-recipe", "version": "1"},
                },
            )
            row["core_initialize"] = identity
            client.request("notifications/initialized", {}, notification=True)
            check(
                report,
                identity["serverInfo"]["name"] == "dcc-mcp-lightcraft",
                "actual independent Core identity: " + row["label"],
            )
            loaded = attempt(client, choose(client.tools(), "load_skill"), {"skill_name": "lightcraft-core"}, row)
            require(loaded.get("loaded") is True, "packaged Skill loaded")
            tools = client.tools()
            row["live_core_tools"] = tools
            call_tool = choose(tools, "native_call")
            row["native_catalog"] = attempt(client, choose(tools, "native_tools"), {}, row)

            def call(name, arguments):
                return attempt(client, call_tool, {"name": name, "arguments": arguments}, row, native=True)

            library = server.native.owned_library.library
            row["library"] = str(library)
            library_stat = library.stat()
            row["library_identity"] = {"device": library_stat.st_dev, "inode": library_stat.st_ino}
            row["native_server_info"] = server.native.server_info
            library_info_contract(native_json(call("run_command", {"command": "library.info"})), library, photos=0)
            imported = native_json(call("import", {"paths": ["original.png"]}))["imported"]
            require(len(imported) == 1 and type(imported[0]) is int, "one newly imported local photo")
            photo_id = imported[0]
            row["new_local_photo_id"] = photo_id
            query = native_json(call("query_photos", {"offset": 0, "limit": 1}))
            require(
                query["total"] == 1 and len(query["photos"]) == 1 and query["photos"][0]["id"] == photo_id,
                "fresh one-photo catalog",
            )
            # The qualified source workflow explicitly establishes zero exposure.
            # Compare every other field before applying the recipe's only edit.
            call("set_develop", {"id": photo_id, "values": {"light.exposure": 0.0}})
            baseline_settings = native_json(call("get_develop", {"id": photo_id}))
            require_replayable_default(baseline_settings, target)
            baseline = _published(
                call("export", {"id": photo_id, "path": "baseline.png"}), workspace, "baseline.png", report
            )
            call("set_develop", {"id": photo_id, "values": {"light.exposure": target["light"]["exposure"]}})
            edited = native_json(call("get_develop", {"id": photo_id}))
            require_complete_state(edited, target)
            developed = _published(
                call("export", {"id": photo_id, "path": "developed.png"}), workspace, "developed.png", report
            )
            library_info_contract(native_json(call("run_command", {"command": "library.info"})), library, photos=1)
            row["reopen"] = attempt(client, choose(tools, "reopen_owned_library"), {}, row)
            require(row["reopen"].get("reopened") is True, "existing owned-library fresh native reopen completed")
            library_info_contract(native_json(call("run_command", {"command": "library.info"})), library, photos=1)
            query = native_json(call("query_photos", {"offset": 0, "limit": 1}))
            require(
                query["total"] == 1 and query["photos"][0]["id"] == photo_id,
                "new reconstruction retains its own local identity on reopen",
            )
            reopened_settings = native_json(call("get_develop", {"id": photo_id}))
            require_complete_state(reopened_settings, target)
            reopened = _published(
                call("export", {"id": photo_id, "path": "reopened.png"}), workspace, "reopened.png", report
            )
            base_pixels, _ = decode_png(baseline)
            edited_pixels, _ = decode_png(developed)
            reopened_pixels, png = decode_png(reopened)
            expected_pixels, _ = decode_png(root / "payload/expected.png")
            row["exposure_response"] = exposure_pixel_contract(base_pixels, edited_pixels)
            require(
                edited_pixels == reopened_pixels == expected_pixels,
                "every reconstructed RGB/opaque-alpha pixel equals fixed oracle",
            )
            require(
                developed.read_bytes() == reopened.read_bytes() == (root / "payload/expected.png").read_bytes(),
                "complete fixed PNG bytes equal before and after reopen",
            )
            phases = server.native.phase_receipts
            require(len(phases) == 2, "two actual owned native phases per fresh root")
            first, second = [phase["child"] for phase in phases]
            require(
                (first["pid"], first["birth_ticks"]) != (second["pid"], second["birth_ticks"]),
                "new native birth on owned-library reopen",
            )
            require(
                first["parent_pid"] == second["parent_pid"] == os.getpid(),
                "both native children belong to case process",
            )
            require(
                all(phase["library_info"]["path"] == str(library) for phase in phases),
                "both actual native phases bind the same new owned library",
            )
            require(
                row["native_server_info"].get("name") == "lightcraft"
                and row["native_server_info"].get("version") == "0.14.0",
                "actual official native metadata matches the pinned runtime",
            )
            originals = list((library / "Originals").glob("*.png"))
            require(
                len(originals) == 1 and originals[0].read_bytes() == payload["members"]["original.png"],
                "own copied original is exact recipe media",
            )
            row.update(
                completed=True,
                native_phases=phases,
                library_original=str(originals[0]),
                complete_settings=reopened_settings,
                rgba_sha256=rgba_digest(reopened_pixels),
                png=png,
                business_native_wrapper_calls=sum(item["tool"] == call_tool for item in row["attempts"]),
                identity_or_history_preservation_claimed=False,
                native_protocol_version=server.native.session.protocol_version,
            )
        except BaseException as exc:
            row["error"] = exception_receipt(exc)
            raise
        finally:
            primary = sys.exc_info()[0] is not None
            if client is not None:
                row["core_requests"] = client.counter
            if server is not None:
                try:
                    server.stop()
                    require(server.native.state == "closed", "own SDK closed")
                    for phase in server.native.phase_receipts:
                        require(phase["child"]["pid"] not in own_children(), "previous own native child has exited")
                    if port is not None:
                        with socket.socket() as probe:
                            require(probe.connect_ex(("127.0.0.1", port)) != 0, "own Core listener closed")
                    row["cleanup_completed"] = True
                except BaseException as exc:
                    row["completed"] = False
                    row["cleanup_error"] = exception_receipt(exc)
                    if not primary:
                        raise
    # Keep the stopped service alive until both roots have completed so Python
    # cannot reuse its object identity for the second independently built service.
    return server


def tree_hashes(root):
    values, total = {}, 0
    for path in root.rglob("*"):
        require(not path.is_symlink(), "case root contains an unexpected link")
        if path.is_file():
            data = path.read_bytes()
            total += len(data)
            require(len(values) < 1024 and total <= 64 * 1024 * 1024, "case tree bounds")
            values[path.relative_to(root).as_posix()] = digest(data)
    return values


def quarantine(root, target):
    require(root.parent.resolve() == target.parent.resolve(), "quarantine must remain in the exact owned output parent")
    require(
        root.is_dir() and not root.is_symlink() and not target.exists() and not target.is_symlink(),
        "fresh quarantine target and plain owned source",
    )
    identity = root.stat()
    hashes = tree_hashes(root)
    os.rename(root, target)
    require(
        not root.exists() and tree_hashes(target) == hashes, "prior root is unavailable without changing any file bytes"
    )
    return identity.st_dev, identity.st_ino, hashes


def restore(root, target, identity):
    metadata = target.lstat()
    require(
        not target.is_symlink() and (metadata.st_dev, metadata.st_ino) == identity[:2],
        "only this case's exact quarantine is restored",
    )
    require(not root.exists() and not root.is_symlink(), "restore never overwrites another path")
    os.rename(target, root)
    require(tree_hashes(root) == identity[2], "prior root restored byte for byte")


def run_roots(binary, output, payload, report):
    root_b, root_c, offline = output / "root-b", output / "root-c", output / "root-b-offline"
    report["reconstructions"] = [{"label": "B"}, {"label": "C"}]
    service_b = reconstruct(binary, root_b, payload, report["reconstructions"][0], report)
    identity = quarantine(root_b, offline)
    report["B_unavailable_during_C"] = False
    try:
        require(not root_b.exists(), "old absolute root B is absent before reconstruction C")
        service_c = reconstruct(binary, root_c, payload, report["reconstructions"][1], report)
        require(not root_b.exists(), "old absolute root B stayed absent through C SDK shutdown")
        report["B_unavailable_during_C"] = True
        b, c = report["reconstructions"]
        require(
            b["library"] != c["library"]
            and b["library_identity"] != c["library_identity"]
            and b["registry_dir"] != c["registry_dir"],
            "two distinct owned libraries and registry directories",
        )
        require(
            service_b is not None and service_c is not None and service_b is not service_c,
            "two separately constructed in-process Core service objects",
        )
        report["separate_direct_service_objects_observed"] = True
        require_complete_state(b["complete_settings"], c["complete_settings"])
        require(b["rgba_sha256"] == c["rgba_sha256"], "all pixels equal across independent reconstruction roots")
        births = [(p["child"]["pid"], p["child"]["birth_ticks"]) for row in (b, c) for p in row["native_phases"]]
        require(len(set(births)) == 4, "four distinct actual owned native process births")
    finally:
        primary = sys.exc_info()[0] is not None
        try:
            restore(root_b, offline, identity)
            report["B_restored_unchanged"] = True
        except BaseException as exc:
            report["restore_error"] = exception_receipt(exc)
            if not primary:
                raise


def finalize_report(output, report):
    """A secondary evidence-I/O failure must not replace the recorded primary."""
    artifacts = []
    try:
        for path in sorted(output.rglob("*")):
            if path.name == "portable-recipe-report.json":
                continue
            try:
                if path.is_file() and not path.is_symlink():
                    data = path.read_bytes()
                    artifacts.append(
                        {"path": path.relative_to(output).as_posix(), "bytes": len(data), "sha256": digest(data)}
                    )
            except BaseException as exc:
                report["passed"] = False
                report.setdefault("artifact_capture_errors", []).append(
                    {"path": path.relative_to(output).as_posix(), **exception_receipt(exc)}
                )
    except BaseException as exc:
        report["passed"] = False
        report["artifact_inventory_error"] = exception_receipt(exc)
    report["artifacts"] = artifacts
    try:
        (output / "portable-recipe-report.json").write_text(json.dumps(report, indent=2) + "\n")
    except BaseException as exc:
        report["passed"] = False
        report["report_write_error"] = exception_receipt(exc)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lightcraft-cli", type=Path, required=True)
    parser.add_argument("--runtime-provenance", type=Path, required=True)
    parser.add_argument("--adapter-source-commit", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    require(
        platform.system() == "Linux" and platform.machine().lower() in {"x86_64", "amd64"}, "audited Linux runtime only"
    )
    actual = subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True, timeout=20).strip()
    require(actual == args.adapter_source_commit and len(actual) == 40, "exact case source commit")
    binary = args.lightcraft_cli.resolve(strict=True)
    args.output = args.output.resolve()
    args.output.mkdir(parents=True, exist_ok=False, mode=0o700)
    report = {
        "passed": False,
        "checks": [],
        "source_commit": actual,
        "scope": "Reconstruct current state from path-free recipe, not a portable native library",
        "native_library_portability_qualified": False,
        "photo_identity_preserved": False,
        "edit_history_preserved": False,
        "gui_qualified": False,
        "transport": "Existing standalone direct Core service to owned official SDK stdio child",
        "gateway_registration_attempted": False,
        "gateway_route_requested": False,
        "gateway_qualification_claimed": False,
    }
    try:
        provenance = json.loads(args.runtime_provenance.read_text())
        validate_runtime(provenance, binary)
        report["runtime_provenance"] = provenance
        report["versions"] = {
            name: version(name) for name in ("dcc-mcp-core", "dcc-mcp-server", "mcp", "dcc-mcp-lightcraft")
        }
        payload = build_bundle()
        package = args.output / "LightCraft-state-reconstruction-recipe.zip"
        with package.open("xb") as stream:
            stream.write(payload)
        report["clean_package"] = {
            "file": package.name,
            "bytes": len(payload),
            "sha256": digest(payload),
            "members": sorted(read_bundle(payload)["members"]),
        }
        run_roots(binary, args.output, package.read_bytes(), report)
        report["passed"] = True
    except BaseException as exc:
        report["error"] = exception_receipt(exc)
    finally:
        finalize_report(args.output, report)
    summary = {"passed": report["passed"], "scope": report["scope"]}
    for key in ("error", "artifact_inventory_error", "artifact_capture_errors", "report_write_error"):
        if key in report:
            summary[key] = report[key]
    print(json.dumps(summary))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
