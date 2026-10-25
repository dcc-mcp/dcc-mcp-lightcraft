import copy

import pytest

from dcc_mcp_lightcraft.catalog import canonical_settings, settings_token, validate_closed_catalog


@pytest.fixture
def case(tmp_path):
    original = {"path": str(tmp_path / "Originals" / "original.png"), "width": 8, "height": 6}
    settings = {"process": 2, "light": {"exposure": 0.5, "contrast": 0.0}}
    photo = {
        "id": 7,
        "file_name": "original.png",
        "source": {"type": "file", "path": original["path"]},
        "kind": "image",
        "format": "PNG",
        "width": 8,
        "height": 6,
        "deleted": False,
        "versions": [],
        "history": [{"label": "Exposure", "settings": copy.deepcopy(settings)}],
        "develop": copy.deepcopy(settings),
    }
    catalog = {"photos": {"7": photo}, "albums": {}, "next_photo": 8, "next_album": 1, "next_stack": 1}
    snapshot = {"format": "lightcraft-catalog", "version": 9, "seq": 4, "catalog": catalog}
    return snapshot, original, settings


def test_exact_v9_source_schema_and_captured_settings_are_admitted(case):
    snapshot, original, settings = case
    assert validate_closed_catalog(snapshot, 7, original, [settings]) == {
        "version": 9,
        "seq": 4,
        "photos": 1,
        "settings_match": True,
    }


@pytest.mark.parametrize(
    "field,value", [("version", 1), ("version", True), ("seq", -1), ("seq", True), ("format", "other")]
)
def test_unreviewed_snapshot_header_is_refused(case, field, value):
    snapshot, original, settings = case
    snapshot[field] = value
    with pytest.raises(ValueError):
        validate_closed_catalog(snapshot, 7, original, [settings])


@pytest.mark.parametrize("field", ["albums", "browsed", "folder_records", "stacks", "keyword_list", "label_names"])
def test_closed_slice_cannot_add_nonempty_secondary_reference_graphs(case, field):
    snapshot, original, settings = case
    snapshot["catalog"][field] = {"outside": {"path": "/user/library"}}
    with pytest.raises(ValueError, match="unreviewed references"):
        validate_closed_catalog(snapshot, 7, original, [settings])


@pytest.mark.parametrize(
    "field,value",
    [
        ("id", True),
        ("id", 8),
        ("kind", "raw"),
        ("kind", "video"),
        ("deleted", True),
        ("local", True),
        ("width", True),
        ("height", 999),
        ("format", "DNG"),
        ("versions", [{"settings": {}}]),
        ("copy_of", 8),
        ("copy_name", "virtual"),
        ("preview_only", "raw fallback"),
        ("import_look", {}),
        ("embedded_lens", {}),
        ("analysis", {}),
        ("history_cursor", 0),
        ("file_name", "different.png"),
        ("source", {"type": "file", "path": "/user/old.png"}),
        ("source", {"type": "demo", "scene": 2}),
    ],
)
def test_closed_photo_cannot_change_its_source_or_resource_kind(case, field, value):
    snapshot, original, settings = case
    snapshot["catalog"]["photos"]["7"][field] = value
    with pytest.raises(ValueError):
        validate_closed_catalog(snapshot, 7, original, [settings])


def test_boolean_number_drift_does_not_hide_in_python_dictionary_equality(case):
    snapshot, original, settings = case
    snapshot["catalog"]["photos"]["7"]["develop"]["light"]["contrast"] = False
    with pytest.raises(ValueError, match="develop settings"):
        validate_closed_catalog(snapshot, 7, original, [settings])
    assert settings_token({"light": {"exposure": 0}, "flag": False}) != settings_token(
        {"light": {"exposure": 0}, "flag": 0}
    )


def test_only_the_documented_missing_process_default_is_canonicalized():
    assert canonical_settings({"light": {"exposure": 0}}) == {"process": 1, "light": {"exposure": 0.0}}
    assert settings_token({"light": {"exposure": 0}}) == settings_token({"process": 1, "light": {"exposure": 0.0}})


@pytest.mark.parametrize("process", [0, 3, 99, True, 1.0, "2", None])
def test_unknown_or_coerced_process_does_not_use_native_latest_fallback(process):
    with pytest.raises(ValueError, match="process"):
        canonical_settings({"process": process, "light": {"exposure": 0.5}})


def test_history_cannot_introduce_an_uncaptured_settings_state(case):
    snapshot, original, settings = case
    snapshot["catalog"]["photos"]["7"]["history"][0]["settings"]["light"]["contrast"] = 12
    with pytest.raises(ValueError, match="history"):
        validate_closed_catalog(snapshot, 7, original, [settings])
