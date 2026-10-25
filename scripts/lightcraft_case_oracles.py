"""Predeclared independent checks for the original LightCraft exposure sample.

PNG authoring is stdlib-only and deterministic. Actual native PNG decoding uses
Pillow in qualification CI; the full pixel contract is separately testable with
plain Python RGB arrays. It is not a Lightroom or color-management oracle.
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
import struct
import zlib
from pathlib import Path

WIDTH, HEIGHT = 128, 96
EXPOSURE = 0.5
PROCESS = 2
COLORS = ((32, 32, 32), (64, 64, 64), (96, 96, 96), (80, 48, 24))
SOURCE_SHA256 = "04a5e064a302defed7868ea05de5dbd6dd685cfc4f078f4b1895c5db22ceb928"
SOURCE_BYTES = 37131


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def source_pixels():
    return [COLORS[x // 32] for _y in range(HEIGHT) for x in range(WIDTH)]


def make_source_png():
    """Use one stored DEFLATE block so zlib versions do not change sample bytes."""
    scanlines = b"".join(b"\0" + b"".join(bytes(COLORS[x // 32]) for x in range(WIDTH)) for _ in range(HEIGHT))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    payload = (
        b"\x78\x01\x01"
        + struct.pack("<HH", len(scanlines), len(scanlines) ^ 0xFFFF)
        + scanlines
        + struct.pack(">I", zlib.adler32(scanlines) & 0xFFFFFFFF)
    )
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", WIDTH, HEIGHT, 8, 2, 0, 0, 0))
        + chunk(b"tEXt", b"Title\0LightCraft original exposure acceptance")
        + chunk(b"tEXt", b"Software\0DCC-MCP stdlib PNG author")
        + chunk(b"IDAT", payload)
        + chunk(b"IEND", b"")
    )


def declared_contract():
    return {
        "source": {
            "original": True,
            "authoring": "stdlib PNG with one stored DEFLATE block; no external media or font",
            "bytes": SOURCE_BYTES,
            "sha256": SOURCE_SHA256,
            "width": WIDTH,
            "height": HEIGHT,
            "bit_depth": 8,
            "color_type": "RGB",
            "vertical_32px_bands": [list(color) for color in COLORS],
            "embedded_color_profile": None,
            "ordinary_text_metadata": {
                "Title": "LightCraft original exposure acceptance",
                "Software": "DCC-MCP stdlib PNG author",
            },
        },
        "develop": {
            "baseline_exposure": 0.0,
            "edited_exposure": EXPOSURE,
            "rendering_process": PROCESS,
            "other_settings": "unchanged",
        },
        "export": {"format": "png", "width": WIDTH, "height": HEIGHT, "bit_depth": 8, "opaque": True},
        "pixel_oracle": {
            "scope": "Fixed exposure response and geometry, not Lightroom/ICC/OCIO equivalence",
            "whole_frame_channel_darken_tolerance": 1,
            "whole_frame_max_channel_increase": 64,
            "patch_interior_margin": 2,
            "gray_patch_channel_spread_max": 2,
            "gray_band_order_min_mean_gap": 8,
            "each_patch_each_channel_min_mean_increase": 2,
            "each_patch_each_channel_max_mean_increase": 64,
            "orange_channel_order_min_mean_gap": 4,
        },
        "reopen": {
            "fresh_native_process": True,
            "same_process_owned_library_only": True,
            "full_develop_settings": "exact JSON equality with edited settings",
            "exported_png": "byte-identical before and after fresh native process",
            "source_original": "original PNG SHA-256 unchanged, including copied Originals member",
        },
    }


def inspect_source(path):
    content = Path(path).read_bytes()
    require(content == make_source_png(), "source is the exact original predeclared PNG")
    require(
        len(content) == SOURCE_BYTES and hashlib.sha256(content).hexdigest() == SOURCE_SHA256, "fixed source digest"
    )
    return {"bytes": len(content), "sha256": SOURCE_SHA256, "width": WIDTH, "height": HEIGHT}


def decode_png(path):
    from PIL import Image

    path = Path(path)
    header = path.read_bytes()[:33]
    require(header.startswith(b"\x89PNG\r\n\x1a\n") and len(header) == 33, "actual PNG signature/IHDR required")
    width, height, depth, color_type = struct.unpack(">IIBB", header[16:26])
    require((width, height) == (WIDTH, HEIGHT), "export preserves exact declared source dimensions")
    require(depth == 8 and color_type in {2, 6}, "qualification accepts only8-bit RGB/RGBA PNG")
    with Image.open(path) as image:
        image.verify()
    with Image.open(path) as image:
        require(image.size == (WIDTH, HEIGHT) and image.mode in {"RGB", "RGBA"}, "independent decoder mode/geometry")
        if image.mode == "RGBA":
            require(image.getchannel("A").getextrema() == (255, 255), "all exported alpha samples stay opaque")
        pixels = list(image.convert("RGB").getdata())
        profile = image.info.get("icc_profile")
        metadata = {
            "mode": image.mode,
            "icc_sha256": hashlib.sha256(profile).hexdigest() if isinstance(profile, bytes) else None,
            "srgb_intent": image.info.get("srgb"),
            "gamma": image.info.get("gamma"),
        }
    return pixels, {"bytes": path.stat().st_size, "sha256": digest(path), "width": width, "height": height, **metadata}


def _validate_pixels(values):
    require(isinstance(values, list) and len(values) == WIDTH * HEIGHT, "pixel array has exact frame area")
    require(
        all(
            isinstance(pixel, (tuple, list))
            and len(pixel) == 3
            and all(isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= 255 for value in pixel)
            for pixel in values
        ),
        "pixel arrays contain bounded RGB integers",
    )


def exposure_pixel_contract(baseline, developed):
    _validate_pixels(baseline)
    _validate_pixels(developed)
    deltas = [
        b - a for before, after in zip(baseline, developed, strict=True) for a, b in zip(before, after, strict=True)
    ]
    require(min(deltas) >= -1, "positive exposure never darkens a full-frame channel by more than1")
    require(max(deltas) <= 64, "fixed half-stop workflow stays within declared full-frame delta bound")
    stages = []
    for pixels in (baseline, developed):
        bands = []
        for band in range(4):
            samples = [
                pixels[y * WIDTH + x] for y in range(2, HEIGHT - 2) for x in range(band * 32 + 2, band * 32 + 30)
            ]
            means = [math.fsum(sample[channel] for sample in samples) / len(samples) for channel in range(3)]
            if band < 3:
                require(
                    max(value for sample in samples for value in sample)
                    - min(value for sample in samples for value in sample)
                    <= 2,
                    "each fixed gray patch stays spatially uniform and neutral",
                )
            else:
                require(means[0] - means[1] >= 4 and means[1] - means[2] >= 4, "orange band keeps channel order")
            bands.append(means)
        require(bands[1][0] - bands[0][0] >= 8 and bands[2][0] - bands[1][0] >= 8, "gray band geometry/order persists")
        stages.append(bands)
    for before, after in zip(stages[0], stages[1], strict=True):
        require(
            all(2 <= b - a <= 64 for a, b in zip(before, after, strict=True)),
            "each band/channel has a measured positive response",
        )
    return {
        "passed": True,
        "frame_pixels_checked": WIDTH * HEIGHT,
        "channel_samples_checked": len(deltas),
        "minimum_channel_delta": min(deltas),
        "maximum_channel_delta": max(deltas),
        "baseline_patch_means": stages[0],
        "developed_patch_means": stages[1],
    }


def exposure_of(settings):
    require(isinstance(settings, dict) and isinstance(settings.get("light"), dict), "actual develop settings object")
    value = settings["light"].get("exposure")
    require(isinstance(value, (float, int)) and not isinstance(value, bool) and math.isfinite(value), "finite exposure")
    return value


def settings_contract(baseline, developed, reopened):
    require(exposure_of(baseline) == 0.0 and exposure_of(developed) == EXPOSURE, "declared exposure values read back")
    require(
        all(
            type(settings.get("process")) is int and settings["process"] == PROCESS
            for settings in (baseline, developed, reopened)
        ),
        "new original PNG uses the audited current rendering process2",
    )
    expected = copy.deepcopy(baseline)
    expected["light"]["exposure"] = EXPOSURE

    def canonical(value):
        # Python bool equals0/1 in dict equality; serialized JSON keeps their types distinct.
        return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)

    require(canonical(developed) == canonical(expected), "only the reviewed exposure setting changed")
    require(
        canonical(reopened) == canonical(developed) and exposure_of(reopened) == EXPOSURE,
        "all develop settings persist after fresh process",
    )
    return {
        "baseline_exposure": 0.0,
        "edited_exposure": EXPOSURE,
        "reopened_exposure": EXPOSURE,
        "process": PROCESS,
    }


def library_info_contract(value, library, *, photos):
    require(isinstance(value, dict) and value.get("persistent") is True, "library.info proves persistent library")
    require(value.get("path") == str(library), "library.info reports the exact process-owned library path")
    require(
        type(value.get("photos")) is int and value["photos"] == photos, "library contains only expected authored photos"
    )
    require(value.get("lastError") is None and value.get("unsavedError") is None, "no persistence error is hidden")
    require(
        type(value.get("unsavedOps")) is int and value["unsavedOps"] == 0 and value.get("settingsWarnings") == [],
        "no unsaved ops or damaged settings",
    )
    load = value.get("load")
    require(
        isinstance(load, dict)
        and load.get("damaged") is None
        and type(load.get("tornBytes")) is int
        and load["tornBytes"] == 0,
        "native catalog load is clean",
    )
    require(
        isinstance(value.get("seq"), int) and not isinstance(value["seq"], bool) and value["seq"] >= 0,
        "journal sequence",
    )
    return {"photos": photos, "seq": value["seq"], "persistent": True, "load": copy.deepcopy(load)}
