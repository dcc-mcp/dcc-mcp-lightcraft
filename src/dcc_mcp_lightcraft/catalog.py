"""Admission of the exact self-created LightCraft v9 closed-catalog slice."""

from __future__ import annotations

import copy
import json
import math
from pathlib import Path


def canonical_settings(value: dict) -> dict:
    if not isinstance(value, dict):
        raise ValueError("develop settings must be an object")
    result = copy.deepcopy(value)
    # Official V1 serialization omits this field; MCP get_develop inserts it.
    # Normalize only that documented default, without rewriting stored bytes.
    result.setdefault("process", 1)
    if type(result["process"]) is not int or result["process"] not in {1, 2}:
        raise ValueError("develop process is outside reviewed versions1/2")
    light = result.get("light")
    exposure = light.get("exposure") if isinstance(light, dict) else None
    if type(exposure) not in {int, float} or not math.isfinite(exposure) or not -2 <= exposure <= 2:
        raise ValueError("develop exposure is outside the reviewed finite range")
    result["light"]["exposure"] = float(exposure)
    if len(json.dumps(result, allow_nan=False).encode()) > 1024 * 1024:
        raise ValueError("develop settings exceed the readback bound")
    return result


def settings_token(value: dict) -> str:
    """Preserve boolean/number distinctions while matching the native f64 exposure."""
    return json.dumps(canonical_settings(value), sort_keys=True, separators=(",", ":"), allow_nan=False)


def validate_closed_catalog(document: dict, photo_id: int, original: dict, allowed_settings: list[dict]) -> dict:
    if (
        not isinstance(document, dict)
        or set(document) != {"format", "version", "seq", "catalog"}
        or document["format"] != "lightcraft-catalog"
        or type(document["version"]) is not int
        or document["version"] != 9
        or type(document["seq"]) is not int
        or not 0 <= document["seq"] <= 10000
    ):
        raise ValueError("closed catalog is not the reviewed LightCraft v9 snapshot")
    catalog = document["catalog"]
    required = {"photos", "albums", "next_photo", "next_album", "next_stack"}
    optional = {"stacks", "label_names", "browsed", "keyword_list", "folder_records"}
    if not isinstance(catalog, dict) or not required <= set(catalog) or set(catalog) - required - optional:
        raise ValueError("closed catalog contains unreviewed root fields")
    if any(catalog.get(key, {}) != {} for key in {"albums", *optional}):
        raise ValueError("closed catalog contains albums, Local folders or other unreviewed references")
    if any(type(catalog[key]) is not int or not 0 <= catalog[key] <= 10000 for key in required - {"photos", "albums"}):
        raise ValueError("closed catalog identity counters are outside the reviewed bound")
    photos = catalog["photos"]
    if not isinstance(photos, dict) or set(photos) != {str(photo_id)}:
        raise ValueError("closed catalog must retain exactly this workflow's photo identity")
    photo = photos[str(photo_id)]
    allowed_photo_fields = {
        "id",
        "source",
        "file_name",
        "kind",
        "format",
        "width",
        "height",
        "file_size",
        "captured",
        "imported",
        "meta",
        "rating",
        "flag",
        "label",
        "develop",
        "edited",
        "versions",
        "history",
        "history_cursor",
        "deleted",
        "local",
        "duration",
        "as_shot_wb",
        "content_hash",
        "embedded_lens",
        "copy_of",
        "copy_name",
        "import_look",
        "analysis",
        "preview_only",
        "preview_checked",
        "local_baseline",
    }
    if not isinstance(photo, dict) or set(photo) - allowed_photo_fields:
        raise ValueError("closed photo contains unreviewed fields")
    if (
        type(photo.get("id")) is not int
        or photo["id"] != photo_id
        or photo.get("source") != {"type": "file", "path": original["path"]}
        or photo.get("file_name") != Path(original["path"]).name
        or photo.get("kind") != "image"
        or str(photo.get("format", "")).lower() not in {"png", ".png"}
        or type(photo.get("width")) is not int
        or type(photo.get("height")) is not int
        or (photo["width"], photo["height"]) != (original["width"], original["height"])
        or photo.get("deleted") is not False
        or photo.get("local", False) is not False
        or photo.get("versions") != []
        or photo.get("preview_checked", "") != ""
    ):
        raise ValueError("closed photo no longer names the admitted copied PNG")
    unsupported = {
        "history_cursor",
        "copy_of",
        "copy_name",
        "preview_only",
        "embedded_lens",
        "import_look",
        "analysis",
        "duration",
        "as_shot_wb",
        "local_baseline",
    }
    if any(photo.get(key) is not None for key in unsupported):
        raise ValueError("closed photo contains unreviewed copies/raw/video/resource state")
    expected = [settings_token(value) for value in allowed_settings]
    if not expected or settings_token(photo.get("develop")) != expected[-1]:
        raise ValueError("closed develop settings differ from the last native readback")
    history = photo.get("history")
    if not isinstance(history, list) or len(history) > 16:
        raise ValueError("closed develop history exceeds the reviewed bound")
    for step in history:
        if (
            not isinstance(step, dict)
            or set(step) != {"label", "settings"}
            or not isinstance(step["label"], str)
            or len(step["label"]) > 256
            or settings_token(step["settings"]) not in expected
        ):
            raise ValueError("closed history contains an unreviewed develop state")
    return {"version": 9, "seq": document["seq"], "photos": 1, "settings_match": True}
