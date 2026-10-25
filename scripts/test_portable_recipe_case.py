"""Filesystem orchestration/failure tests only; no real or synthetic native peer."""

from pathlib import Path

import portable_recipe_acceptance as case
import portable_recipe_bundle as bundle
import pytest


def fake_reconstruction(_binary, root, _payload, row, _report):
    root.mkdir()
    (root / "proof.txt").write_bytes(b"source remains unchanged")
    base = 10 if row["label"] == "B" else 20
    row.update(
        library=str(root / "library"),
        library_identity={"device": 1, "inode": base},
        core_instance_id=None,
        registry_dir=str(root / "owned-registry"),
        complete_settings=bundle.captured_settings(),
        rgba_sha256="synthetic-only",
        completed=True,
        native_phases=[{"child": {"pid": base, "birth_ticks": 1}}, {"child": {"pid": base + 1, "birth_ticks": 2}}],
    )
    return object()


def test_cannot_resolve_live_tool_ambiguity():
    with pytest.raises(ValueError, match="unique"):
        case.choose([{"name": "native_call"}, {"name": "other__native_call"}], "native_call")
    assert case.choose([{"name": "fig__native_call"}], "native_call") == "fig__native_call"


def test_prior_root_is_unavailable_during_second_reconstruction_and_restored_exactly(monkeypatch, tmp_path):
    def reconstruct(binary, root, payload, row, report):
        if row["label"] == "C":
            assert not (tmp_path / "root-b").exists()
            assert (tmp_path / "root-b-offline/proof.txt").read_bytes() == b"source remains unchanged"
        return fake_reconstruction(binary, root, payload, row, report)

    monkeypatch.setattr(case, "reconstruct", reconstruct)
    report = {}
    case.run_roots(Path("not-executed"), tmp_path, b"synthetic-only", report)
    assert report["B_unavailable_during_C"] and report["B_restored_unchanged"]
    assert report["separate_direct_service_objects_observed"] is True
    assert all(row["core_instance_id"] is None for row in report["reconstructions"])
    assert (tmp_path / "root-b/proof.txt").read_bytes() == b"source remains unchanged"
    assert not (tmp_path / "root-b-offline").exists()


def test_reusing_one_core_service_object_is_rejected_without_replaying(monkeypatch, tmp_path):
    same_service = object()
    calls = []

    def reconstruct(binary, root, payload, row, report):
        calls.append(row["label"])
        fake_reconstruction(binary, root, payload, row, report)
        return same_service

    monkeypatch.setattr(case, "reconstruct", reconstruct)
    report = {}
    with pytest.raises(ValueError, match="separately constructed"):
        case.run_roots(Path("not-executed"), tmp_path, b"synthetic-only", report)
    assert calls == ["B", "C"] and report["B_restored_unchanged"]


def test_reusing_one_library_is_rejected_even_with_distinct_service_objects(monkeypatch, tmp_path):
    def reconstruct(binary, root, payload, row, report):
        service = fake_reconstruction(binary, root, payload, row, report)
        row["library"] = str(tmp_path / "same-library")
        return service

    monkeypatch.setattr(case, "reconstruct", reconstruct)
    report = {}
    with pytest.raises(ValueError, match="distinct owned libraries"):
        case.run_roots(Path("not-executed"), tmp_path, b"synthetic-only", report)
    assert report["B_restored_unchanged"]


def test_aliasing_one_library_inode_is_rejected_even_with_distinct_paths(monkeypatch, tmp_path):
    def reconstruct(binary, root, payload, row, report):
        service = fake_reconstruction(binary, root, payload, row, report)
        row["library_identity"] = {"device": 1, "inode": 10}
        return service

    monkeypatch.setattr(case, "reconstruct", reconstruct)
    report = {}
    with pytest.raises(ValueError, match="distinct owned libraries"):
        case.run_roots(Path("not-executed"), tmp_path, b"synthetic-only", report)
    assert report["B_restored_unchanged"]


def test_failed_second_reconstruction_stays_primary_and_does_not_replay(monkeypatch, tmp_path):
    calls = []

    def reconstruct(binary, root, payload, row, report):
        calls.append(row["label"])
        if row["label"] == "C":
            raise RuntimeError("primary controlled fixture failure")
        fake_reconstruction(binary, root, payload, row, report)

    monkeypatch.setattr(case, "reconstruct", reconstruct)
    report = {}
    with pytest.raises(RuntimeError, match="primary controlled"):
        case.run_roots(Path("not-executed"), tmp_path, b"synthetic-only", report)
    assert calls == ["B", "C"] and report["B_restored_unchanged"]
    assert report["B_unavailable_during_C"] is False


def test_restore_error_is_separate_from_original_failure(monkeypatch, tmp_path):
    def reconstruct(binary, root, payload, row, report):
        if row["label"] == "C":
            raise RuntimeError("original error remains primary")
        fake_reconstruction(binary, root, payload, row, report)

    def bad_restore(*_):
        raise OSError("separate restore error")

    monkeypatch.setattr(case, "reconstruct", reconstruct)
    monkeypatch.setattr(case, "restore", bad_restore)
    report = {}
    with pytest.raises(RuntimeError, match="original error"):
        case.run_roots(Path("not-executed"), tmp_path, b"synthetic-only", report)
    assert report["restore_error"]["type"] == "OSError"
    assert (tmp_path / "root-b-offline/proof.txt").is_file()


def test_quarantine_refuses_a_different_parent_or_existing_destination(tmp_path):
    root = tmp_path / "owned-b"
    root.mkdir()
    (root / "original.png").write_bytes(b"owned test data")
    other = tmp_path / "other"
    other.mkdir()
    with pytest.raises(ValueError, match="exact owned output parent"):
        case.quarantine(root, other / "escape")
    with pytest.raises(ValueError, match="fresh quarantine"):
        case.quarantine(root, other)
    assert (root / "original.png").read_bytes() == b"owned test data"


def test_artifact_capture_error_does_not_mask_the_recorded_primary(monkeypatch, tmp_path):
    (tmp_path / "artifact.bin").write_bytes(b"retained")
    report = {"passed": False, "error": {"type": "RuntimeError", "message": "PRIMARY"}}

    def broken_digest(_):
        raise OSError("SECONDARY capture failed")

    monkeypatch.setattr(case, "digest", broken_digest)
    case.finalize_report(tmp_path, report)
    assert report["error"]["message"] == "PRIMARY"
    assert report["artifact_capture_errors"][0]["message"] == "SECONDARY capture failed"
    assert report["passed"] is False
    assert '"PRIMARY"' in (tmp_path / "portable-recipe-report.json").read_text()


def test_report_write_error_is_separate_and_primary_is_retained(monkeypatch, tmp_path):
    report = {"passed": False, "error": {"type": "RuntimeError", "message": "PRIMARY"}}
    real_write = Path.write_text

    def reject_report(path, *_args, **_kwargs):
        if path.name == "portable-recipe-report.json":
            raise OSError("SECONDARY report write failed")
        return real_write(path, *_args, **_kwargs)

    monkeypatch.setattr(Path, "write_text", reject_report)
    case.finalize_report(tmp_path, report)
    assert report["error"]["message"] == "PRIMARY"
    assert report["report_write_error"]["message"] == "SECONDARY report write failed"


def test_registry_cleanup_error_cannot_replace_the_primary(monkeypatch, tmp_path):
    class FailingDirectory:
        name = "inert-registry"

        def __init__(self, **_):
            pass

        def cleanup(self):
            raise OSError("SECONDARY registry cleanup failed")

    monkeypatch.setattr(case.tempfile, "TemporaryDirectory", FailingDirectory)
    row = {"completed": True}
    with pytest.raises(RuntimeError, match="PRIMARY"):
        with case.owned_registry(tmp_path, row):
            raise RuntimeError("PRIMARY")
    assert row["completed"] is False
    assert row["registry_cleanup_error"]["message"] == "SECONDARY registry cleanup failed"
