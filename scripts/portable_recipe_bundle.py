"""Bounded original exposure recipe; never an importable native library.

This case-only payload contains no catalog, journal, lock, CI paths or history.
It is deliberately pinned to one previously qualified procedural source/state.
Production adapter/SDK permissions and operations are unchanged.
"""

from __future__ import annotations

import copy
import hashlib
import io
import json
import stat
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests/fixtures/portable-recipe"
SOURCE_SHA = "04a5e064a302defed7868ea05de5dbd6dd685cfc4f078f4b1895c5db22ceb928"
EXPECTED_SHA = "ab78d4af5d693ea06cb2a9be81360299f31f85585c44d6bde113619398a43975"
SETTINGS_SHA = "deb9c4894c73b88016920e2aee39b9108ed56152e6d740c37778256a9e784417"
LICENSE_SHA = "0be42c034ca84c44ad567312d5e4e256160b05f15b74a3c11e33d0644ea9e66c"
CLI_SHA = "746152e432ecde6618101428f5954e3cdb2a3c2c5169ea66786ea52da658e353"
SOURCE_COMMIT = "03c88c166c054c009db2a47187d59991f6232b85"
MEMBERS = frozenset({"recipe.json", "original.png", "expected.png", "LICENSE.txt", "README.txt"})
MAX_ARCHIVE = 512 * 1024
MAX_MEMBER = 96 * 1024
README = (
    "LightCraft bounded state reconstruction recipe\n\n"
    "This is not a portable native library or a native catalog. It rebuilds a new\n"
    "photo and its current development state from an original procedural PNG.\n"
    "Original photo identity and edit history are not preserved.\n"
    "The recipe includes the complete qualified state, original source and fixed\n"
    "render oracle. A fresh native default must match every field except exposure;\n"
    "only then may the existing adapter apply its reviewed exposure operation.\n"
    "No new generic commands or settings permission is implied.\n"
    "This sample does not establish RAW, Lightroom, GUI, ICC or OCIO equivalence.\n"
).encode()


def require(condition, message):
    if not condition:
        raise ValueError("portable recipe: " + message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def _json_token(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def _license():
    return (ROOT / "LICENSE").read_bytes().replace(b"\r\n", b"\n")


def canonical(value):
    """Keep all JSON fields and boolean/number distinctions; normalize exposure only."""
    result = copy.deepcopy(value)
    require(isinstance(result, dict) and isinstance(result.get("light"), dict), "complete settings object required")
    exposure = result["light"].get("exposure")
    require(type(exposure) in {int, float}, "numeric exposure required")
    result["light"]["exposure"] = float(exposure)
    return _json_token(result)


def _unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "duplicate JSON key")
        result[key] = value
    return result


def _json(data):
    require(isinstance(data, bytes) and len(data) <= 64 * 1024, "JSON byte limit")

    def bad_number(value):
        raise ValueError("portable recipe: non-finite JSON number " + value)

    try:
        return json.loads(data, object_pairs_hook=_unique, parse_constant=bad_number)
    except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ValueError("portable recipe: malformed bounded JSON") from exc


def captured_settings():
    settings = _json((FIXTURES / "captured-settings.json").read_bytes())
    require(digest(canonical(settings)) == SETTINGS_SHA, "complete captured state differs from fixed source")
    return settings


def recipe_for(settings):
    require(digest(canonical(settings)) == SETTINGS_SHA, "only the declared full original state is admitted")
    return {
        "format": "dcc-mcp-lightcraft-state-recipe",
        "version": 1,
        "native_library": False,
        "preserves_photo_identity": False,
        "preserves_edit_history": False,
        "runtime": {
            "repository": "storytold/lightcraft",
            "tag": "v0.14.0",
            "source_commit": SOURCE_COMMIT,
            "cli_sha256": CLI_SHA,
        },
        "source": {"file": "original.png", "bytes": 37131, "sha256": SOURCE_SHA, "width": 128, "height": 96},
        "settings": copy.deepcopy(settings),
        "settings_sha256": SETTINGS_SHA,
        "replay": "fresh_import_then_exposure_only_after_exact_full_default_match",
        "expected_export": {
            "file": "expected.png",
            "bytes": 906,
            "sha256": EXPECTED_SHA,
            "width": 128,
            "height": 96,
            "bit_depth": 8,
            "alpha": "opaque",
        },
        "oracle": {
            "all_decoded_rgba_pixels_equal": True,
            "complete_settings_equal": True,
            "gui_or_color_management_parity": False,
        },
    }


def build_bundle():
    settings = captured_settings()
    original, expected = (FIXTURES / "original.png").read_bytes(), (FIXTURES / "expected.png").read_bytes()
    require(digest(original) == SOURCE_SHA and len(original) == 37131, "original fixture changed")
    require(digest(expected) == EXPECTED_SHA and len(expected) == 906, "render oracle fixture changed")
    members = {
        "recipe.json": json.dumps(recipe_for(settings), sort_keys=True, indent=2, allow_nan=False).encode() + b"\n",
        "original.png": original,
        "expected.png": expected,
        "LICENSE.txt": _license(),
        "README.txt": README,
    }
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, data in sorted(members.items()):
            info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | 0o600) << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, data)
    data = stream.getvalue()
    read_bundle(data)
    return data


def read_bundle(data):
    require(isinstance(data, bytes) and 0 < len(data) <= MAX_ARCHIVE, "archive byte bound")
    require(
        len(data) >= 22 and data[-22:-18] == b"PK\x05\x06" and data[-2:] == b"\0\0",
        "complete comment-free ZIP without trailing data required",
    )
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            require(not archive.comment, "archive comment is outside the path-free payload")
            infos = archive.infolist()
            require(infos and min(info.header_offset for info in infos) == 0, "archive prefix is not admitted")
            require(
                len(infos) == len(MEMBERS) and {i.filename for i in infos} == MEMBERS,
                "exact five path-free members required",
            )
            members = {}
            for info in infos:
                require(info.filename not in members and not info.is_dir(), "duplicate or directory member")
                require(not info.comment and not info.extra, "unreviewed member metadata")
                require(not info.flag_bits & 1, "encrypted member not admitted")
                require(info.compress_type in {zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED}, "unsupported compression")
                mode = info.external_attr >> 16
                require(stat.S_IFMT(mode) in {0, stat.S_IFREG}, "links and special members not admitted")
                require(0 < info.file_size <= MAX_MEMBER, "member byte bound")
                with archive.open(info) as stream:
                    member = stream.read(MAX_MEMBER + 1)
                require(len(member) == info.file_size <= MAX_MEMBER, "member size changed")
                members[info.filename] = member
    except (zipfile.BadZipFile, RuntimeError, EOFError) as exc:
        raise ValueError("portable recipe: invalid archive") from exc
    recipe = _json(members["recipe.json"])
    require(isinstance(recipe, dict) and isinstance(recipe.get("settings"), dict), "complete recipe object required")
    # Consumption is self-contained: full parameters come from the payload,
    # not the producer's checkout fixtures or any catalog/path on that machine.
    expected_recipe = recipe_for(recipe["settings"])
    require(_json_token(recipe) == _json_token(expected_recipe), "recipe fields or complete state differ")
    require(
        digest(members["original.png"]) == SOURCE_SHA and len(members["original.png"]) == 37131,
        "original digest/size mismatch",
    )
    require(
        digest(members["expected.png"]) == EXPECTED_SHA and len(members["expected.png"]) == 906,
        "oracle digest/size mismatch",
    )
    require(members["README.txt"] == README, "scope declaration changed")
    require(
        len(members["LICENSE.txt"]) == 1077 and digest(members["LICENSE.txt"]) == LICENSE_SHA,
        "original sample license changed",
    )
    return {"recipe": recipe, "members": members, "sha256": digest(data)}


def materialize(data, directory):
    payload = read_bundle(data)
    directory = Path(directory)
    require(directory.parent.is_dir() and not directory.parent.is_symlink(), "existing plain owned parent required")
    directory.mkdir(mode=0o700, exist_ok=False)
    for name, member in payload["members"].items():
        with (directory / name).open("xb") as stream:
            stream.write(member)
    return payload


def require_replayable_default(observed, target):
    """Existing production permission is exposure only: refuse any other drift."""
    require(digest(canonical(target)) == SETTINGS_SHA, "target is outside the complete fixed recipe")
    baseline = copy.deepcopy(target)
    baseline["light"]["exposure"] = 0.0
    require(
        canonical(observed) == canonical(baseline), "fresh full defaults cannot reproduce the recipe with exposure only"
    )


def require_complete_state(observed, target):
    require(digest(canonical(target)) == SETTINGS_SHA, "target is outside the complete fixed recipe")
    require(canonical(observed) == canonical(target), "complete current state does not equal recipe")
