"""Oracle, source-admission and raw-failure tests; never execute a vendor binary."""

import copy
import hashlib
import io
import struct
import sys
import tarfile
import zlib
from pathlib import Path
from types import ModuleType, SimpleNamespace

import fetch_qualification_runtime as fetch
import lightcraft_case_oracles as oracle
import native_acceptance as case
import pytest


def test_original_png_bytes_are_fixed_independently_of_zlib_compression_versions(tmp_path):
    png = oracle.make_source_png()
    assert len(png) == 37131
    assert hashlib.sha256(png).hexdigest() == "04a5e064a302defed7868ea05de5dbd6dd685cfc4f078f4b1895c5db22ceb928"
    assert b"Title\0LightCraft original exposure acceptance" in png
    assert b"Software\0DCC-MCP stdlib PNG author" in png
    assert struct.unpack(">IIBBBBB", png[16:29]) == (128, 96, 8, 2, 0, 0, 0)
    position, idat = 8, bytearray()
    while position < len(png):
        length = struct.unpack(">I", png[position : position + 4])[0]
        kind, data = png[position + 4 : position + 8], png[position + 8 : position + 8 + length]
        assert (
            zlib.crc32(kind + data) & 0xFFFFFFFF
            == struct.unpack(">I", png[position + 8 + length : position + 12 + length])[0]
        )
        if kind == b"IDAT":
            idat.extend(data)
        position += 12 + length
    rows = zlib.decompress(idat)
    assert len(rows) == 96 * (1 + 128 * 3)
    assert rows[0] == 0 and rows[1:4] == bytes((32, 32, 32))
    source = tmp_path / "source.png"
    source.write_bytes(png)
    assert oracle.inspect_source(source)["sha256"] == oracle.SOURCE_SHA256


def _positive_pixels():
    baseline = oracle.source_pixels()
    developed = [tuple(channel + 12 for channel in pixel) for pixel in baseline]
    return baseline, developed


def test_exposure_contract_checks_the_full_frame_and_fixed_patch_geometry():
    report = oracle.exposure_pixel_contract(*_positive_pixels())
    assert report["frame_pixels_checked"] == 128 * 96
    assert report["channel_samples_checked"] == 128 * 96 * 3
    assert report["minimum_channel_delta"] == report["maximum_channel_delta"] == 12
    assert oracle.declared_contract()["reopen"]["fresh_native_process"] is True


@pytest.mark.parametrize("bad", ["unchanged", "darken", "huge", "neutrality", "white", "orange", "wrong-area", "bool"])
def test_predeclared_pixel_contract_rejects_corrupted_or_noop_exports(bad):
    baseline, developed = _positive_pixels()
    if bad == "unchanged":
        developed = baseline[:]
    elif bad == "darken":
        developed[0] = (30, 30, 30)
    elif bad == "huge":
        developed[0] = (255, 255, 255)
    elif bad == "neutrality":
        developed[10 * 128 + 10] = (44, 44, 51)
    elif bad == "white":
        baseline = [(150, 150, 150)] * (128 * 96)
        developed = [(180, 180, 180)] * (128 * 96)
    elif bad == "orange":
        for y in range(96):
            for x in range(96, 128):
                baseline[y * 128 + x] = (80, 48, 48)
                developed[y * 128 + x] = (92, 60, 60)
    elif bad == "wrong-area":
        developed = developed[:-1]
    elif bad == "bool":
        developed[0] = (True, 44, 44)
    with pytest.raises(AssertionError):
        oracle.exposure_pixel_contract(baseline, developed)


def _settings():
    baseline = {"light": {"exposure": 0.0, "contrast": 0.0}, "process": 2, "crop": {"rect": [0, 0, 1, 1]}}
    developed = copy.deepcopy(baseline)
    developed["light"]["exposure"] = 0.5
    return baseline, developed, copy.deepcopy(developed)


def test_full_settings_readback_survives_reopen_without_ignoring_other_fields():
    assert oracle.settings_contract(*_settings())["process"] == 2


@pytest.mark.parametrize("bad", ["baseline", "edited", "bool", "nan", "contrast", "bool-contrast", "process", "reopen"])
def test_settings_contract_rejects_other_edits_or_a_persistence_failure(bad):
    baseline, edited, reopened = _settings()
    if bad == "baseline":
        baseline["light"]["exposure"] = 0.1
    elif bad == "edited":
        edited["light"]["exposure"] = 0.6
    elif bad == "bool":
        edited["light"]["exposure"] = True
    elif bad == "nan":
        edited["light"]["exposure"] = float("nan")
    elif bad == "contrast":
        edited["light"]["contrast"] = 1.0
    elif bad == "bool-contrast":
        edited["light"]["contrast"] = False
    elif bad == "process":
        edited["process"] = 1
    elif bad == "reopen":
        reopened["light"]["exposure"] = 0.0
    with pytest.raises(AssertionError):
        oracle.settings_contract(baseline, edited, reopened)


def _library_info():
    return {
        "persistent": True,
        "path": str(Path("/owned/library")),
        "photos": 1,
        "seq": 3,
        "lastError": None,
        "unsavedError": None,
        "unsavedOps": 0,
        "settingsWarnings": [],
        "load": {"created": False, "replayed": 3, "tornBytes": 0, "damaged": None},
    }


@pytest.mark.parametrize(
    "field,value",
    [
        ("persistent", False),
        ("path", "/user/existing-library"),
        ("photos", True),
        ("lastError", "disk full"),
        ("unsavedError", "append failed"),
        ("unsavedOps", 1),
        ("unsavedOps", False),
        ("settingsWarnings", ["bad prefs"]),
        ("seq", True),
        ("seq", -1),
    ],
)
def test_real_library_info_errors_cannot_be_inferred_as_persistence_success(field, value):
    info = _library_info()
    info[field] = value
    with pytest.raises(AssertionError):
        oracle.library_info_contract(info, Path("/owned/library"), photos=1)


@pytest.mark.parametrize(
    "load",
    [
        {"tornBytes": 1, "damaged": None},
        {"tornBytes": 0, "damaged": "catalog.corrupt"},
        {"tornBytes": False, "damaged": None},
        {"tornBytes": 0, "damaged": False},
        None,
    ],
)
def test_catalog_damage_is_a_null_or_string_not_a_guessed_boolean(load):
    info = _library_info()
    info["load"] = load
    with pytest.raises(AssertionError):
        oracle.library_info_contract(info, Path("/owned/library"), photos=1)


def test_clean_library_info_is_accepted_as_metadata_not_as_an_os_lock_proof():
    assert oracle.library_info_contract(_library_info(), Path("/owned/library"), photos=1)["persistent"] is True


def test_raw_completed_error_is_saved_before_native_assertion():
    raw = {"native": {"isError": True, "content": [{"type": "text", "text": "disk full"}]}}
    client, report = SimpleNamespace(call=lambda *_: raw), {}
    with pytest.raises(AssertionError, match="tool error"):
        case.attempt(client, "native_call", {"name": "export"}, report, native=True)
    assert report["attempts"][0]["mcp_result"] is raw
    assert report["attempts"][0]["error"]["type"] == "AssertionError"


def test_raw_core_error_payload_is_saved_without_masking_it():
    error = {"isError": True, "content": [{"type": "text", "text": "transport outcome unknown"}]}

    def fail(*_):
        raise RuntimeError(error)

    report = {}
    with pytest.raises(RuntimeError):
        case.attempt(SimpleNamespace(call=fail), "native_call", {}, report)
    assert report["attempts"][0]["error"]["mcp_response"] == error


def test_one_native_json_text_or_structured_value_is_required():
    assert case.native_json({"native": {"structuredContent": {"value": 1}, "isError": False}}) == {"value": 1}
    assert case.native_json({"native": {"isError": False, "content": [{"type": "text", "text": '{"value":1}'}]}}) == {
        "value": 1
    }
    with pytest.raises(AssertionError):
        case.native_json(
            {"native": {"isError": False, "content": [{"type": "text", "text": "a"}, {"type": "text", "text": "b"}]}}
        )


def test_completed_native_result_cannot_launder_failed_adapter_readback():
    raw = {
        "native": {"isError": False, "structuredContent": {"saved": True}},
        "outcome": "completed_unverified",
        "validation": {"ok": False, "error": "output receipt mismatch"},
    }
    report = {}
    with pytest.raises(AssertionError, match="readback validation"):
        case.attempt(SimpleNamespace(call=lambda *_: raw), "native_call", {}, report, native=True)
    assert report["attempts"][0]["mcp_result"] is raw
    assert report["attempts"][0]["result"]["native"]["structuredContent"] == {"saved": True}


@pytest.mark.parametrize(
    "advertised,expected",
    [(["native_call"], "native_call"), (["lightcraft_core__native_call"], "lightcraft_core__native_call")],
)
def test_tools_are_resolved_from_live_catalog_not_load_skill_slug(advertised, expected):
    client = SimpleNamespace(
        request=lambda *_a, **_kw: {"serverInfo": {"name": "dcc-mcp-lightcraft"}},
        call=lambda *_: {"loaded": True, "slug": "different-unused-slug"},
        tools=lambda: [{"name": item} for item in advertised],
    )
    choose = case.initialize(client, "lightcraft", {"checks": []})
    assert choose("native_call") == expected


@pytest.mark.parametrize(
    "advertised", [[], ["native_call", "lightcraft_core__native_call"], ["native_call", "native_call"]]
)
def test_missing_or_ambiguous_current_tool_names_fail(advertised):
    client = SimpleNamespace(
        request=lambda *_a, **_kw: {"serverInfo": {"name": "dcc-mcp-lightcraft"}},
        call=lambda *_: {"loaded": True},
        tools=lambda: [{"name": item} for item in advertised],
    )
    choose = case.initialize(client, "lightcraft", {"checks": []})
    with pytest.raises(AssertionError, match="one live packaged"):
        choose("native_call")


def test_original_native_error_survives_cleanup_error(tmp_path, monkeypatch):
    class Server:
        native = SimpleNamespace(
            phase_receipts=[{"phase": 0, "last_settings_readback": {"isError": True, "content": "fixture raw failure"}}]
        )
        instance_id = "fixture-core"

        def __init__(self, **_):
            pass

        def start(self, **_):
            return SimpleNamespace(port=1234, mcp_url=lambda: "http://fixture-unused")

        def stop(self):
            raise RuntimeError("cleanup failed")

    stub = ModuleType("dcc_mcp_lightcraft")
    stub.LightCraftMcpServer = Server
    monkeypatch.setitem(sys.modules, "dcc_mcp_lightcraft", stub)
    monkeypatch.setattr(case, "McpClient", lambda *_: SimpleNamespace(counter=0))

    def primary(*_):
        raise RuntimeError("original native failure")

    monkeypatch.setattr(case, "initialize", primary)
    report = {"checks": []}
    args = SimpleNamespace(output=tmp_path, lightcraft_cli=tmp_path / "never-executed")
    with pytest.raises(RuntimeError, match="original native failure"):
        case.qualify_lightcraft(args, tmp_path / "original.png", report)
    assert report["lightcraft"]["error"]["message"] == "original native failure"
    assert report["cleanup_errors"][0]["message"] == "cleanup failed"
    assert report["lightcraft"]["native_phases"][0]["last_settings_readback"]["content"] == "fixture raw failure"


def test_runtime_provenance_requires_exact_tag_source_archive_and_cli(monkeypatch):
    profile = fetch.PROFILE
    receipt = {
        "repository": "storytold/lightcraft",
        "tag": profile["tag"],
        "source_commit": profile["commit"],
        "archive_sha256": profile["archive_sha256"],
        "checksum_file_sha256": profile["sums_sha256"],
        "cli_sha256": profile["cli_sha256"],
        "license_mit_sha256": profile["license_mit_sha256"],
        "license_apache_sha256": "0d542e0c8804e39aa7f37eb00da5a762149dc682d7829451287e11b938e94594",
        "notice_sha256": profile["notice_sha256"],
    }
    monkeypatch.setattr(case, "digest", lambda _: profile["cli_sha256"])
    binary = SimpleNamespace(stat=lambda: SimpleNamespace(st_size=profile["cli_bytes"]))
    case.validate_runtime(receipt, binary)
    for key in receipt:
        changed = dict(receipt, **{key: "different"})
        with pytest.raises(AssertionError):
            case.validate_runtime(changed, binary)


@pytest.mark.parametrize("bad", ["traversal", "absolute", "duplicate", "symlink", "oversize"])
def test_runtime_extractor_refuses_unreviewed_archive_shape(tmp_path, monkeypatch, bad):
    archive = tmp_path / "runtime.tar.gz"
    with tarfile.open(archive, "w:gz") as bundle:
        names = ["lightcraft/bin/lightcraft-cli"]
        if bad == "traversal":
            names = ["../lightcraft-cli"]
        elif bad == "absolute":
            names = ["/lightcraft-cli"]
        elif bad == "duplicate":
            names *= 2
        for name in names:
            item = tarfile.TarInfo(name)
            if bad == "symlink":
                item.type, item.linkname = tarfile.SYMTYPE, "outside"
                bundle.addfile(item)
            else:
                item.size = 4
                bundle.addfile(item, io.BytesIO(b"fake"))
    if bad == "oversize":
        monkeypatch.setattr(fetch, "MAX_CLI", 3)
    output = tmp_path / "extract"
    output.mkdir()
    with pytest.raises(ValueError):
        fetch.extract_cli(archive, output, "lightcraft")
    assert not list(output.iterdir())


def test_independent_pillow_decoder_reads_original_metadata_png(tmp_path):
    pytest.importorskip("PIL.Image")
    source = tmp_path / "original.png"
    source.write_bytes(oracle.make_source_png())
    pixels, receipt = oracle.decode_png(source)
    assert pixels == oracle.source_pixels()
    assert receipt["sha256"] == oracle.SOURCE_SHA256
    assert receipt["mode"] == "RGB" and receipt["icc_sha256"] is None


def test_independent_decoder_refuses_transparency_and_wrong_dimensions(tmp_path):
    Image = pytest.importorskip("PIL.Image")
    transparent = tmp_path / "transparent.png"
    Image.new("RGBA", (128, 96), (32, 32, 32, 254)).save(transparent)
    with pytest.raises(AssertionError, match="opaque"):
        oracle.decode_png(transparent)
    wrong = tmp_path / "wrong.png"
    Image.new("RGB", (127, 96), (32, 32, 32)).save(wrong)
    with pytest.raises(AssertionError, match="dimensions"):
        oracle.decode_png(wrong)
