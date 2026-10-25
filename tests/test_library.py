import contextlib
import errno
import json
import os
import stat
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

import dcc_mcp_lightcraft.library as module
from dcc_mcp_lightcraft import AdmissionError, OwnedLibrary
from dcc_mcp_lightcraft.library import ChildIdentity

LINUX = sys.platform == "linux"
linux_only = pytest.mark.skipif(not LINUX, reason="real /proc/lock admission is explicitly Linux-only")


def test_other_platform_is_not_advertised_as_supported(monkeypatch):
    monkeypatch.setattr(module.sys, "platform", "win32")
    with pytest.raises(AdmissionError, match="reviewed Linux"):
        module._supported()


@pytest.mark.parametrize("pid", [True, False, 0, 1, -1, "123", None, 1.5])
def test_untrusted_pid_types_never_reach_proc(pid):
    with pytest.raises(AdmissionError, match="invalid native child"):
        module._process_identity(pid)


@pytest.mark.parametrize("state", ["fresh", "sealed", "reopening", "revoked"])
def test_shutdown_requires_previously_verified_active_child(state):
    lease = OwnedLibrary.__new__(OwnedLibrary)
    lease._state = state
    with pytest.raises(AdmissionError, match="active verified"):
        lease.seal_after_sdk_shutdown()


@pytest.mark.parametrize("state", ["fresh", "active", "reopening", "revoked"])
def test_caller_cannot_fabricate_reopen_from_another_state(state):
    lease = OwnedLibrary.__new__(OwnedLibrary)
    lease._state, lease._snapshot = state, ()
    with pytest.raises(AdmissionError, match="no sealed"):
        lease.admit_fresh_reopen()


def test_existing_child_forbids_sealing_even_after_caller_says_shutdown(monkeypatch):
    lease = OwnedLibrary.__new__(OwnedLibrary)
    lease._state, lease._child = "active", ChildIdentity(234, 123, 345, 1, 2)
    monkeypatch.setattr(module, "_process_identity", lambda _pid: lease._child)
    monkeypatch.setattr(module, "_own_child_pids", lambda: {234})
    with pytest.raises(AdmissionError, match="SDK shutdown"):
        lease.seal_after_sdk_shutdown()
    assert lease.state == "revoked"


def test_changed_library_cannot_be_admitted_by_repeating_a_request(monkeypatch):
    lease = OwnedLibrary.__new__(OwnedLibrary)
    lease._state, lease._snapshot = "sealed", ("old",)
    monkeypatch.setattr(lease, "_require_child_gone", lambda: None)
    monkeypatch.setattr(lease, "_open_library_directory", lambda: 987)
    monkeypatch.setattr(module.os, "close", lambda _fd: None)
    monkeypatch.setattr(module, "_probe_lock", lambda *_a, **_kw: (1, 2))
    monkeypatch.setattr(lease, "_tree_snapshot", lambda: ("changed",))
    with pytest.raises(AdmissionError, match="differs"):
        lease.admit_fresh_reopen()
    assert lease.state == "revoked"
    with pytest.raises(AdmissionError, match="no sealed"):
        lease.admit_fresh_reopen()


def test_sealing_never_claims_native_persistence_or_success(monkeypatch):
    lease = OwnedLibrary.__new__(OwnedLibrary)
    lease._state = "active"
    monkeypatch.setattr(lease, "_require_child_gone", lambda: None)
    monkeypatch.setattr(lease, "_open_library_directory", lambda: 987)
    monkeypatch.setattr(module.os, "close", lambda _fd: None)
    monkeypatch.setattr(module, "_probe_lock", lambda *_a, **_kw: (1, 2))
    monkeypatch.setattr(lease, "_tree_snapshot", lambda: ("own bytes",))
    assert lease.seal_after_sdk_shutdown() == {
        "entries": 1,
        "sealed": True,
        "native_persistence_verified": False,
    }
    assert lease.state == "sealed"


@pytest.mark.parametrize("failure", [errno.ENOTSUP, errno.EACCES])
def test_unsupported_lock_error_is_not_treated_as_a_held_lock(monkeypatch, failure):
    fcntl = SimpleNamespace(LOCK_EX=1, LOCK_NB=2, LOCK_UN=4)

    def unsupported(*_):
        raise OSError(failure, "fixture filesystem cannot prove the lock")

    fcntl.flock = unsupported
    monkeypatch.setitem(sys.modules, "fcntl", fcntl)
    monkeypatch.setattr(module.os, "O_NOFOLLOW", 0, raising=False)
    monkeypatch.setattr(module.os, "O_NONBLOCK", 0, raising=False)
    monkeypatch.setattr(module.os, "open", lambda *_a, **_kw: 987)
    monkeypatch.setattr(module.os, "close", lambda _fd: None)
    monkeypatch.setattr(module.os, "fstat", lambda _fd: SimpleNamespace(st_mode=stat.S_IFREG, st_nlink=1))
    with pytest.raises(AdmissionError, match="filesystem does not provide"):
        module._probe_lock("catalog.lock", held=True)


def test_probe_descriptor_closes_even_when_its_unlock_fails(monkeypatch):
    closed = []
    fcntl = SimpleNamespace(LOCK_EX=1, LOCK_NB=2, LOCK_UN=4)

    def fail_unlock(_fd, operation):
        if operation == fcntl.LOCK_UN:
            raise OSError(errno.EIO, "fixture unlock failure")

    fcntl.flock = fail_unlock
    monkeypatch.setitem(sys.modules, "fcntl", fcntl)
    monkeypatch.setattr(module.os, "O_NOFOLLOW", 0, raising=False)
    monkeypatch.setattr(module.os, "O_NONBLOCK", 0, raising=False)
    monkeypatch.setattr(module.os, "open", lambda *_a, **_kw: 987)
    monkeypatch.setattr(module.os, "close", closed.append)
    monkeypatch.setattr(
        module.os, "fstat", lambda _fd: SimpleNamespace(st_mode=stat.S_IFREG, st_nlink=1, st_dev=1, st_ino=2)
    )
    with pytest.raises(OSError, match="fixture unlock"):
        module._probe_lock("catalog.lock", held=False)
    assert closed == [987]


@pytest.mark.parametrize(
    "pid,kind,mode,device,inode",
    [
        (234, "FLOCK", "WRITE", "00:01", 12),
        (235, "FLOCK", "WRITE", "00:01", 12),
        (234, "FLOCK", "READ", "00:01", 12),
        (234, "POSIX", "WRITE", "00:01", 12),
        (234, "FLOCK", "WRITE", "00:01", 13),
    ],
)
def test_owned_lock_fdinfo_requires_actual_exclusive_child_record(monkeypatch, pid, kind, mode, device, inode):
    monkeypatch.setattr(module.os, "major", lambda _device: 0, raising=False)
    monkeypatch.setattr(module.os, "minor", lambda _device: 1, raising=False)
    child_identity = ChildIdentity(234, os.getpid(), 567, 1, 2)
    line = f"lock:\t1: {kind} ADVISORY {mode} {pid} {device}:{inode} 0 EOF\n".encode()
    assert module._fdinfo_has_lock(line, child_identity, (1, 12)) is (
        pid == 234 and kind == "FLOCK" and mode == "WRITE" and inode == 12
    )


@contextlib.contextmanager
def child(lease, mode="locked"):
    process = subprocess.Popen(
        [sys.executable, str(Path(__file__).with_name("fake_library_child.py")), str(lease.library), mode],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        assert process.stdout.readline().strip() == "ready"
        yield process
    finally:
        process.stdin.close()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.terminate()  # Only this explicitly created Python fixture handle.
            process.wait(timeout=5)
        process.stdout.close()
        process.stderr.close()


@linux_only
def test_real_owned_child_lock_and_explicit_readmission(tmp_path):
    lease = OwnedLibrary(tmp_path)
    environment = lease.child_environment()
    assert Path(environment["LIGHTCRAFT_CONFIG_DIR"]) == lease.configuration
    assert lease.library != lease.configuration
    assert lease.private.stat().st_mode & 0o077 == 0
    with child(lease) as process:
        identity = lease.verify_live_child(Path(sys.executable))
        assert identity.pid == process.pid and identity.parent_pid == os.getpid()
        assert lease.verify_live_child(Path(sys.executable)) == identity
        first_identity = identity
    old_lock = lease.library / "catalog.lock"
    lock_inode = old_lock.stat().st_ino
    assert lease.seal_after_sdk_shutdown()["native_persistence_verified"] is False
    lease.admit_fresh_reopen()
    assert lease.state == "reopening" and old_lock.stat().st_ino == lock_inode
    with child(lease) as second:
        identity = lease.verify_live_child(Path(sys.executable))
        assert identity.pid == second.pid and identity != first_identity
    assert lease.state == "active"
    assert old_lock.exists()  # Normal ownership checks never remove catalog.lock.


def test_unknown_native_outcome_revokes_reopen_capability():
    lease = OwnedLibrary.__new__(OwnedLibrary)
    lease._state, lease._snapshot = "active", ("prior bytes",)
    lease.revoke()
    assert lease.state == "revoked" and lease._snapshot is None
    with pytest.raises(AdmissionError, match="no sealed"):
        lease.admit_fresh_reopen()


@linux_only
@pytest.mark.parametrize("mode", ["unlocked", "parent-owner", "wrong-version"])
def test_open_without_credible_lock_owner_is_revoked(tmp_path, mode):
    lease = OwnedLibrary(tmp_path)
    with child(lease, mode):
        with pytest.raises(AdmissionError):
            lease.verify_live_child(Path(sys.executable))
    assert lease.state == "revoked"


@linux_only
def test_wrong_expected_executable_is_not_an_attach_fallback(tmp_path):
    lease = OwnedLibrary(tmp_path)
    with child(lease):
        with pytest.raises(AdmissionError, match="expected native child"):
            lease.verify_live_child(Path("/bin/true"))
    assert lease.state == "revoked"


@linux_only
@pytest.mark.parametrize("mutation", ["change", "replace", "extra", "hardlink", "symlink", "directory-link", "raw"])
def test_closed_tree_drift_fails_before_fresh_native_session(tmp_path, mutation):
    lease = OwnedLibrary(tmp_path)
    with child(lease):
        lease.verify_live_child(Path(sys.executable))
    lease.seal_after_sdk_shutdown()
    catalog = lease.library / "catalog.log"
    if mutation == "change":
        catalog.write_bytes(catalog.read_bytes() + b"drift")
    elif mutation == "replace":
        replacement = lease.private / "replacement"
        replacement.write_bytes(catalog.read_bytes())
        replacement.replace(catalog)
    elif mutation == "extra":
        (lease.library / "unexpected.script").write_bytes(b"not admitted")
    else:
        originals = lease.library / "Originals"
        originals.mkdir()
        external = tmp_path / "outside.png"
        external.write_bytes(b"outside remains untouched")
        if mutation == "hardlink":
            os.link(external, originals / "copy.png")
        elif mutation == "symlink":
            (originals / "copy.png").symlink_to(external)
        elif mutation == "directory-link":
            (lease.library / "thumbs").symlink_to(tmp_path, target_is_directory=True)
        elif mutation == "raw":
            (originals / "photo.dng").write_bytes(b"raw input is outside this profile")
    with pytest.raises(AdmissionError):
        lease.admit_fresh_reopen()
    assert lease.state == "revoked"


@linux_only
def test_configuration_directory_swap_is_detected(tmp_path):
    lease = OwnedLibrary(tmp_path)
    lease.configuration.rename(lease.private / "prior-configuration")
    lease.configuration.mkdir()
    with pytest.raises(AdmissionError, match="identity changed"):
        lease.child_environment()


@linux_only
@pytest.mark.parametrize("limit", ["entries", "bytes", "file"])
def test_snapshot_limits_are_finite(tmp_path, monkeypatch, limit):
    lease = OwnedLibrary(tmp_path)
    with child(lease):
        lease.verify_live_child(Path(sys.executable))
    monkeypatch.setattr(
        module, {"entries": "MAX_ENTRIES", "bytes": "MAX_TOTAL_BYTES", "file": "MAX_FILE_BYTES"}[limit], 1
    )
    with pytest.raises(AdmissionError):
        lease.seal_after_sdk_shutdown()
    assert lease.state == "revoked"


@linux_only
def test_owner_record_cannot_be_a_link_to_external_json(tmp_path):
    lease = OwnedLibrary(tmp_path)
    with child(lease):
        owner = lease.library / "catalog.lock.owner"
        original = json.loads(owner.read_text())
        outside = tmp_path / "unrelated.json"
        outside.write_text(json.dumps(original))
        owner.unlink()
        owner.symlink_to(outside)
        with pytest.raises(AdmissionError):
            lease.verify_live_child(Path(sys.executable))
    assert json.loads(outside.read_text()) == original
