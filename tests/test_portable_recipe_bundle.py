"""Portable data admission and full-state replay guards; no native processes."""

import copy
import hashlib
import io
import json
import stat
import zipfile

import pytest

from scripts import portable_recipe_bundle as bundle


def rewrite(data, name="recipe.json", transform=lambda value: value, *, extra=None, info_transform=None):
    output = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as source, zipfile.ZipFile(output, "w") as target:
        for original in source.infolist():
            value = source.read(original)
            info = copy.copy(original)
            if original.filename == name:
                value = transform(value)
                if info_transform is not None:
                    info_transform(info)
            target.writestr(info, value)
        if extra is not None:
            target.writestr(*extra)
    return output.getvalue()


def json_change(field, value):
    def transform(raw):
        document = json.loads(raw)
        document[field] = value
        return json.dumps(document).encode()

    return transform


def test_clean_recipe_carries_complete_state_and_only_five_source_files(tmp_path):
    data = bundle.build_bundle()
    payload = bundle.read_bundle(data)
    assert set(payload["members"]) == bundle.MEMBERS
    assert payload["recipe"]["native_library"] is False
    assert payload["recipe"]["preserves_photo_identity"] is False
    assert payload["recipe"]["preserves_edit_history"] is False
    assert len(payload["recipe"]["settings"]) == 27
    assert hashlib.sha256(bundle.canonical(payload["recipe"]["settings"])).hexdigest() == bundle.SETTINGS_SHA
    assert b"/home/runner" not in payload["members"]["recipe.json"]
    assert b"catalog.snap" not in data and b"catalog.log" not in data
    for name in ("root-b", "root-c"):
        bundle.materialize(data, tmp_path / name)
        assert (tmp_path / name / "original.png").read_bytes() == payload["members"]["original.png"]
        assert (tmp_path / name / "expected.png").read_bytes() == payload["members"]["expected.png"]


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("version", True),
        ("version", 1.0),
        ("native_library", 0),
        ("preserves_photo_identity", True),
        ("preserves_edit_history", True),
        ("path", "/home/runner/private/Originals/original.png"),
        ("runtime", {"tag": "v0.15.0"}),
        ("settings_sha256", "0" * 64),
    ],
)
def test_header_type_scope_path_and_runtime_changes_are_not_admitted(field, value):
    data = rewrite(bundle.build_bundle(), transform=json_change(field, value))
    with pytest.raises(ValueError, match="recipe fields or complete state"):
        bundle.read_bundle(data)


def test_changed_parameter_with_recomputed_caller_hash_still_cannot_widen_the_fixed_recipe():
    def mutate(raw):
        document = json.loads(raw)
        document["settings"]["crop"]["flip_h"] = True
        document["settings_sha256"] = hashlib.sha256(bundle.canonical(document["settings"])).hexdigest()
        return json.dumps(document).encode()

    with pytest.raises(ValueError, match="original state|recipe fields or complete state"):
        bundle.read_bundle(rewrite(bundle.build_bundle(), transform=mutate))


def test_duplicate_recipe_key_is_rejected_before_materialization():
    def duplicate(raw):
        return raw.replace(b'"version": 1', b'"version": 1, "version": 1', 1)

    with pytest.raises(ValueError, match="duplicate JSON key"):
        bundle.read_bundle(rewrite(bundle.build_bundle(), transform=duplicate))


@pytest.mark.parametrize("name", ["original.png", "expected.png"])
def test_source_and_oracle_content_are_both_digest_bound(name):
    with pytest.raises(ValueError, match="digest/size mismatch"):
        bundle.read_bundle(rewrite(bundle.build_bundle(), name, lambda raw: raw[:-1] + bytes([raw[-1] ^ 1])))


@pytest.mark.parametrize("name", ["../original.png", "/original.png", "catalog.snap", "raw.log"])
def test_foreign_catalogs_logs_and_traversal_members_are_not_part_of_the_payload(name):
    with pytest.raises(ValueError, match="five path-free"):
        bundle.read_bundle(rewrite(bundle.build_bundle(), extra=(name, b"not admitted")))


def test_duplicate_member_is_rejected():
    with pytest.warns(UserWarning, match="Duplicate name"), pytest.raises(ValueError, match="five path-free"):
        bundle.read_bundle(rewrite(bundle.build_bundle(), extra=("original.png", b"duplicate")))


def test_symlink_member_is_rejected_without_touching_a_target():
    def link(info):
        info.create_system = 3
        info.external_attr = (stat.S_IFLNK | 0o777) << 16

    with pytest.raises(ValueError, match="links and special"):
        bundle.read_bundle(rewrite(bundle.build_bundle(), "original.png", info_transform=link))


def test_member_metadata_and_archive_comment_cannot_hide_local_paths():
    data = rewrite(bundle.build_bundle(), info_transform=lambda info: setattr(info, "comment", b"/home/runner/private"))
    with pytest.raises(ValueError, match="member metadata"):
        bundle.read_bundle(data)
    output = io.BytesIO(bundle.build_bundle())
    with zipfile.ZipFile(output, "a") as archive:
        archive.comment = b"C:\\private\\Originals"
    with pytest.raises(ValueError, match="archive comment|comment-free ZIP"):
        bundle.read_bundle(output.getvalue())


def test_size_bounds_are_checked_before_extracting_payload_members():
    with pytest.raises(ValueError, match="archive byte bound"):
        bundle.read_bundle(b"x" * (bundle.MAX_ARCHIVE + 1))
    large = rewrite(bundle.build_bundle(), "original.png", lambda _: b"x" * (bundle.MAX_MEMBER + 1))
    with pytest.raises(ValueError, match="member byte bound"):
        bundle.read_bundle(large)


def test_materialization_never_overwrites_a_preexisting_directory(tmp_path):
    target = tmp_path / "existing"
    target.mkdir()
    (target / "original.png").write_bytes(b"keep")
    with pytest.raises(FileExistsError):
        bundle.materialize(bundle.build_bundle(), target)
    assert (target / "original.png").read_bytes() == b"keep"


def test_every_default_and_final_setting_is_checked_instead_of_silently_ignored():
    target = bundle.captured_settings()
    baseline = copy.deepcopy(target)
    baseline["light"]["exposure"] = 0.0
    bundle.require_replayable_default(baseline, target)
    bundle.require_complete_state(target, target)
    baseline["crop"]["flip_h"] = True
    with pytest.raises(ValueError, match="full defaults"):
        bundle.require_replayable_default(baseline, target)
    changed = copy.deepcopy(target)
    changed["curve"]["darks"] = 1.0
    with pytest.raises(ValueError, match="complete current state"):
        bundle.require_complete_state(changed, target)
    with pytest.raises(ValueError):
        bundle.require_complete_state({"light": {"exposure": 0.5}}, target)


def test_consumption_does_not_read_producer_checkout_fixtures_or_license(monkeypatch, tmp_path):
    data = bundle.build_bundle()
    monkeypatch.setattr(bundle, "FIXTURES", tmp_path / "absent-producer-fixtures")
    monkeypatch.setattr(bundle, "ROOT", tmp_path / "absent-producer-checkout")
    payload = bundle.read_bundle(data)
    assert payload["recipe"]["settings"]["light"]["exposure"] == 0.5
    bundle.materialize(data, tmp_path / "new-recipient")
    assert (tmp_path / "new-recipient/original.png").is_file()


@pytest.mark.parametrize("extra", [b"/home/runner/private", b"C:\\private\\catalog.log"])
def test_trailing_bytes_cannot_hide_nonmember_local_metadata(extra):
    with pytest.raises(ValueError, match="trailing data"):
        bundle.read_bundle(bundle.build_bundle() + extra)


def test_self_extracting_prefix_is_not_an_admitted_source_package():
    with pytest.raises(ValueError, match="archive prefix"):
        bundle.read_bundle(b"unreviewed prefix" + bundle.build_bundle())
