"""Actual Linux LightCraft exposure/persistence proof through Core and owned MCP CLI.

The script runs only in opt-in qualification CI with the exact audited runtime.
It is never invoked by ordinary unit tests. No GUI, existing library or models.
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import socket
import sys
import tempfile
from importlib.metadata import version
from pathlib import Path

from fetch_qualification_runtime import PROFILE
from lightcraft_case_client import McpClient
from lightcraft_case_oracles import (
    EXPOSURE,
    HEIGHT,
    SOURCE_SHA256,
    WIDTH,
    declared_contract,
    decode_png,
    digest,
    exposure_pixel_contract,
    inspect_source,
    library_info_contract,
    make_source_png,
    require,
    settings_contract,
)


def check(report, condition, message):
    report["checks"].append({"name": message, "ok": bool(condition)})
    require(condition, message)


def detail(value):
    return value["result"] if isinstance(value, dict) and "result" in value else value


def exception_receipt(exc):
    value = {"type": type(exc).__name__, "message": str(exc)[:1500]}
    if exc.args and isinstance(exc.args[0], dict):
        value["mcp_response"] = exc.args[0]
    return value


def attempt(client, tool, arguments, report, *, native=False):
    """Keep the raw return or error before applying any independent assertion."""
    row = {"tool": tool, "arguments": copy.deepcopy(arguments)}
    report.setdefault("attempts", []).append(row)
    try:
        raw = client.call(tool, arguments)
        row["mcp_result"] = raw
        result = detail(raw)
        row["result"] = result
        if native:
            require(isinstance(result, dict) and isinstance(result.get("native"), dict), "native MCP receipt object")
            require(result["native"].get("isError") is False, "native completed with a tool error or missing status")
            validation = result.get("validation")
            require(
                isinstance(validation, dict) and validation.get("ok") is True,
                "native completed but adapter readback validation did not pass",
            )
        return result
    except BaseException as exc:
        row["error"] = exception_receipt(exc)
        raise


def native_json(result):
    native = result["native"]
    require(native.get("isError") is False, "native completed error or missing status cannot become successful data")
    if "structuredContent" in native and native["structuredContent"] is not None:
        return native["structuredContent"]
    texts = [row["text"] for row in native.get("content", []) if row.get("type") == "text"]
    require(len(texts) == 1, "this bounded workflow requires one native JSON text result")
    return json.loads(texts[0])


def initialize(client, product, report):
    raw = client.request(
        "initialize",
        {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "lightcraft-original-exposure-proof", "version": "1"},
        },
    )
    client.request("notifications/initialized", {}, notification=True)
    check(report, raw["serverInfo"]["name"] == "dcc-mcp-" + product, "actual Core identity: " + product)
    loaded = client.call("load_skill", {"skill_name": product + "-core"})
    check(report, loaded.get("loaded") is True, "packaged Skill loaded: " + product)
    names = [tool["name"] for tool in client.tools()]

    def name(suffix):
        matches = [tool for tool in names if tool == suffix or tool.endswith("__" + suffix)]
        require(len(matches) == 1, "one live packaged tool required: " + suffix)
        return matches[0]

    return name


def validate_runtime(provenance, binary):
    expected = {
        "repository": "storytold/lightcraft",
        "tag": PROFILE["tag"],
        "source_commit": PROFILE["commit"],
        "archive_sha256": PROFILE["archive_sha256"],
        "checksum_file_sha256": PROFILE["sums_sha256"],
        "cli_sha256": PROFILE["cli_sha256"],
        "license_mit_sha256": PROFILE["license_mit_sha256"],
        "license_apache_sha256": "0d542e0c8804e39aa7f37eb00da5a762149dc682d7829451287e11b938e94594",
        "notice_sha256": PROFILE["notice_sha256"],
    }
    require(isinstance(provenance, dict), "runtime provenance required")
    for key, value in expected.items():
        require(provenance.get(key) == value, "runtime differs from fixed release evidence: " + key)
    require(digest(binary) == PROFILE["cli_sha256"], "actual CLI bytes match fixed qualification")
    require(binary.stat().st_size == PROFILE["cli_bytes"], "actual CLI length matches fixed qualification")


def _published(result, workspace, name, report):
    receipt = result.get("receipt")
    check(report, isinstance(receipt, dict), "adapter published export receipt: " + name)
    path = Path(receipt["path"])
    check(
        report, path == workspace / name and not path.is_symlink(), "export remains a new operator-owned file: " + name
    )
    check(
        report,
        path.stat().st_size == receipt["bytes"] and digest(path) == receipt["sha256"],
        "actual export matches independent hash/size: " + name,
    )
    return path


def qualify_lightcraft(args, source, report):
    from dcc_mcp_lightcraft import LightCraftMcpServer

    workspace = args.output / "lightcraft"
    workspace.mkdir(mode=0o700)
    producer = {"completed": False, "attempts": []}
    report["lightcraft"] = producer
    with tempfile.TemporaryDirectory(prefix="core-registry-", dir=args.output) as registry:
        server = LightCraftMcpServer(
            cli=str(args.lightcraft_cli),
            workspace=workspace,
            input_paths={"original.png": source},
            registry_dir=registry,
            timeout=30,
        )
        client, port = None, None
        try:
            handle = server.start(install_atexit_hook=False)
            port = handle.port
            instance_id = server.instance_id
            producer.update(core_instance_id=instance_id, core_listener_port=port)
            client = McpClient(handle.mcp_url())
            name = initialize(client, "lightcraft", report)
            producer["live_catalog"] = attempt(client, name("native_tools"), {}, producer)

            def call(native_name, arguments):
                return attempt(
                    client, name("native_call"), {"name": native_name, "arguments": arguments}, producer, native=True
                )

            library = server.native.owned_library.library
            initial_info = native_json(call("run_command", {"command": "library.info"}))
            producer["initial_library_info"] = initial_info
            library_info_contract(initial_info, library, photos=0)
            imported = native_json(call("import", {"paths": ["original.png"]}))
            ids = imported.get("imported")
            check(
                report,
                isinstance(ids, list) and len(ids) == 1 and isinstance(ids[0], int) and not isinstance(ids[0], bool),
                "one original PNG imported by the actual engine",
            )
            photo_id = ids[0]
            queried = native_json(call("query_photos", {"offset": 0, "limit": 1}))
            producer["queried_photo"] = queried
            check(
                report,
                queried.get("total") == 1
                and len(queried.get("photos", [])) == 1
                and queried["photos"][0]["id"] == photo_id
                and (queried["photos"][0]["width"], queried["photos"][0]["height"]) == (WIDTH, HEIGHT),
                "native catalog confirms authored image geometry and isolated count",
            )
            call("set_develop", {"id": photo_id, "values": {"light.exposure": 0.0}})
            baseline_settings = native_json(call("get_develop", {"id": photo_id}))
            baseline = _published(
                call("export", {"id": photo_id, "path": "baseline.png"}), workspace, "baseline.png", report
            )
            call("set_develop", {"id": photo_id, "values": {"light.exposure": EXPOSURE}})
            edited_settings = native_json(call("get_develop", {"id": photo_id}))
            developed = _published(
                call("export", {"id": photo_id, "path": "developed.png"}), workspace, "developed.png", report
            )
            before_info = native_json(call("run_command", {"command": "library.info"}))
            producer["before_reopen_info"] = before_info
            library_info_contract(before_info, library, photos=1)
            (args.output / "settings-before-reopen.json").write_text(json.dumps(edited_settings, indent=2) + "\n")
            producer["native_phases_before_reopen"] = server.native.phase_receipts
            producer["reopen_result"] = attempt(client, name("reopen_owned_library"), {}, producer)
            check(report, server.instance_id == instance_id, "fresh native session keeps the same owning Core instance")
            check(
                report,
                server.native.owned_library.library == library,
                "explicit reopen uses the same process-owned library",
            )
            after_info = native_json(call("run_command", {"command": "library.info"}))
            producer["after_reopen_info"] = after_info
            library_info_contract(after_info, library, photos=1)
            check(
                report, after_info["seq"] >= before_info["seq"], "saved journal sequence survives fresh native process"
            )
            reopened_catalog = native_json(call("query_photos", {"offset": 0, "limit": 1}))
            producer["reopened_catalog"] = reopened_catalog
            check(
                report,
                reopened_catalog.get("total") == 1
                and len(reopened_catalog.get("photos", [])) == 1
                and reopened_catalog["photos"][0]["id"] == photo_id
                and (reopened_catalog["photos"][0]["width"], reopened_catalog["photos"][0]["height"])
                == (WIDTH, HEIGHT),
                "fresh native catalog retains exact photo identity and geometry",
            )
            reopened_settings = native_json(call("get_develop", {"id": photo_id}))
            reopened = _published(
                call("export", {"id": photo_id, "path": "reopened.png"}), workspace, "reopened.png", report
            )
            producer["settings"] = {
                "baseline": baseline_settings,
                "edited": edited_settings,
                "reopened": reopened_settings,
            }
            producer["settings_contract"] = settings_contract(baseline_settings, edited_settings, reopened_settings)
            (args.output / "settings-after-reopen.json").write_text(json.dumps(reopened_settings, indent=2) + "\n")
            baseline_pixels, baseline_png = decode_png(baseline)
            developed_pixels, developed_png = decode_png(developed)
            _, reopened_png = decode_png(reopened)
            producer["pixel_contract"] = exposure_pixel_contract(baseline_pixels, developed_pixels)
            producer["exported_pngs"] = {"baseline": baseline_png, "developed": developed_png, "reopened": reopened_png}
            check(
                report,
                developed.read_bytes() == reopened.read_bytes(),
                "fresh-process PNG matches edited export byte for byte",
            )
            copies = sorted((library / "Originals").rglob("*.png"))
            check(
                report,
                len(copies) == 1 and digest(copies[0]) == SOURCE_SHA256,
                "copy-mode library retains exact original PNG bytes",
            )
            producer["original_in_library"] = {"sha256": digest(copies[0]), "bytes": copies[0].stat().st_size}
            phases = server.native.phase_receipts
            producer["native_phases"] = phases
            check(report, len(phases) == 2, "exactly two explicitly owned native phases completed")
            first, second = phases[0]["child"], phases[1]["child"]
            check(
                report,
                (first["pid"], first["birth_ticks"]) != (second["pid"], second["birth_ticks"])
                and first["parent_pid"] == second["parent_pid"] == os.getpid(),
                "reopen proves a new native birth owned by the same adapter process",
            )
            producer.update(
                completed=True, native_steps=sum(row["tool"] == name("native_call") for row in producer["attempts"])
            )
            return reopened
        except BaseException as exc:
            producer["error"] = exception_receipt(exc)
            try:
                producer["native_phases"] = server.native.phase_receipts
            except BaseException as phase_error:
                # A missing diagnostic must not replace the original failure.
                producer["phase_receipt_error"] = exception_receipt(phase_error)
            raise
        finally:
            primary_error = sys.exc_info()[0] is not None
            if client is not None:
                producer["core_mcp_requests"] = client.counter
            try:
                server.stop()
                check(report, server.native.state == "closed", "owned LightCraft SDK child closed")
                if port is not None:
                    with socket.socket() as probe:
                        check(
                            report, probe.connect_ex(("127.0.0.1", port)) != 0, "owned LightCraft Core listener closed"
                        )
            except BaseException as exc:
                producer["completed"] = False
                producer["cleanup_error"] = exception_receipt(exc)
                report.setdefault("cleanup_errors", []).append(producer["cleanup_error"])
                if not primary_error:
                    raise


def asset_sync(args, image, report):
    from dcc_mcp_core import AssetSyncConflictError, FileAssetSyncStore

    before = digest(image)
    store = FileAssetSyncStore(args.output / "asset-sync-store")
    revision = store.publish(
        image,
        channel_id="lightcraft-image",
        asset_id="exposure",
        format="png",
        mime="image/png",
        expected_head_revision=0,
    )
    manifest = revision.to_dict()
    check(
        report, revision.digest == "sha256:" + before and revision.revision == 1, "Core AssetSync exact image revision1"
    )
    encoded = json.dumps(manifest)
    check(
        report,
        str(image) not in encoded and str(args.output) not in encoded,
        "Core asset manifest contains no local path",
    )
    conflicted = False
    try:
        store.publish(
            image,
            channel_id="lightcraft-image",
            asset_id="exposure",
            format="png",
            mime="image/png",
            expected_head_revision=0,
        )
    except AssetSyncConflictError:
        conflicted = True
    check(
        report,
        conflicted and store.read_head("lightcraft-image", "exposure").to_dict() == manifest,
        "stale revision fails without changing head",
    )
    destination = args.output / "consumer-inputs"
    destination.mkdir(mode=0o700)
    materialized = store.materialize(revision, destination)
    check(
        report,
        materialized.parent == destination and digest(materialized) == before,
        "Core materializes exact bytes under consumer root",
    )
    check(report, digest(image) == before, "asset handoff preserves the authored export")
    report["asset_sync"] = {
        "revision": manifest,
        "conflict_verified": conflicted,
        "materialized_sha256": digest(materialized),
    }
    (args.output / "asset-sync-revision.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return materialized


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lightcraft-cli", type=Path, required=True)
    parser.add_argument("--runtime-provenance", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    require(sys.platform == "linux", "this native ownership profile is explicitly Linux-only")
    args.lightcraft_cli = args.lightcraft_cli.resolve(strict=True)
    provenance = json.loads(args.runtime_provenance.read_text(encoding="utf-8"))
    validate_runtime(provenance, args.lightcraft_cli)
    args.output = args.output.resolve()
    args.output.mkdir(parents=True, exist_ok=False, mode=0o700)
    report = {
        "passed": False,
        "checks": [],
        "runtime_provenance": provenance,
        "installed_versions": {},
        "contract": declared_contract(),
        "transport": "Core MCP HTTP -> packaged Skill -> official SDK -> two explicit owned CLI phases",
        "gui": False,
        "model_actions_requested": False,
        "icc_ocio_or_lightroom_equivalence_claimed": False,
    }
    try:
        report["installed_versions"] = {name: version(name) for name in ("dcc-mcp-core", "mcp", "dcc-mcp-lightcraft")}
        # Fix the contract and exact source bytes before any vendor is launched.
        (args.output / "predeclared-contract.json").write_text(json.dumps(report["contract"], indent=2) + "\n")
        source = args.output / "original.png"
        source.write_bytes(make_source_png())
        report["original_png"] = inspect_source(source)
        check(report, True, "original PNG and contract fixed before native execution")
        reopened = qualify_lightcraft(args, source, report)
        materialized = asset_sync(args, reopened, report)
        report["actual_other_application_consumer"] = {
            "completed": False,
            "reason": "Core materialization verified; second application consumer remains unqualified",
            "materialized_png_sha256": digest(materialized),
        }
        check(report, digest(source) == SOURCE_SHA256, "source PNG remained unchanged across native and handoff phases")
        artifacts = []
        for path in sorted(args.output.rglob("*")):
            if path.is_file():
                require(
                    not path.is_symlink() and path.stat().st_size <= 64 * 1024 * 1024, "bounded regular evidence files"
                )
                artifacts.append(
                    {
                        "path": path.relative_to(args.output).as_posix(),
                        "bytes": path.stat().st_size,
                        "sha256": digest(path),
                    }
                )
        report["artifacts"] = artifacts
        report["passed"] = True
    except BaseException as exc:
        report["error"] = exception_receipt(exc)
        raise
    finally:
        (args.output / "native-report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"passed": report["passed"], "checks": len(report["checks"])}))


if __name__ == "__main__":
    main()
