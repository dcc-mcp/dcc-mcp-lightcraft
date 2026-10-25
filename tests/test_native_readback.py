import copy
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from dcc_mcp_lightcraft.library import AdmissionError
from dcc_mcp_lightcraft.native import NativeSession


def healthy_info():
    return {
        "persistent": True,
        "path": "/owned/library",
        "photos": 1,
        "lastError": None,
        "unsavedError": None,
        "unsavedOps": 0,
        "settingsWarnings": [],
        "load": {"damaged": None, "tornBytes": 0, "created": False},
    }


@pytest.mark.parametrize(
    "field,value",
    [
        ("persistent", False),
        ("photos", True),
        ("photos", 2),
        ("path", "/user/library"),
        ("lastError", "disk error"),
        ("unsavedError", "not flushed"),
        ("unsavedOps", True),
        ("unsavedOps", 1),
        ("settingsWarnings", ["unreadable prefs"]),
    ],
)
def test_unhealthy_persistence_info_never_becomes_a_success(field, value):
    instance = NativeSession.__new__(NativeSession)
    instance._ids = {7}
    instance.owned_library = SimpleNamespace(library=Path("/owned/library"))
    info = healthy_info()
    info["path"] = str(instance.owned_library.library)
    info[field] = value
    with pytest.raises(AdmissionError):
        instance._check_info({"structuredContent": info})


def test_readback_does_not_resubmit_library_info_to_hide_a_prior_error():
    instance = NativeSession.__new__(NativeSession)
    instance._ids = {7}
    instance.owned_library = SimpleNamespace(library=Path("/owned/library"))
    instance.session = SimpleNamespace(
        call=lambda *_: pytest.fail("must validate the supplied result without another RPC")
    )
    info = healthy_info()
    info["path"] = str(instance.owned_library.library)
    assert instance._check_info({"structuredContent": info})["info"] == info


@pytest.mark.parametrize("failure", ["health", "original"])
def test_failed_preclose_admission_revokes_the_previously_ready_workflow(failure):
    instance = NativeSession.__new__(NativeSession)
    instance._lock, instance._ids, instance._settings = (
        threading.RLock(),
        {7},
        [{"process": 2, "light": {"exposure": 0.5}}],
    )
    guard = SimpleNamespace(state="active")
    guard.revoke = lambda: setattr(guard, "state", "revoked")
    instance.owned_library = guard
    instance.session = SimpleNamespace(state="ready", close=lambda: setattr(instance.session, "state", "closed"))
    instance._verified = True
    instance._ensure_ready = lambda: None

    def denied(*_):
        raise AdmissionError("fixture preclose readback failed")

    instance._check_info = denied if failure == "health" else lambda: {"info": healthy_info()}
    instance.workspace = SimpleNamespace(verify_copied_original=denied)
    instance._staged = {"original.png": {"sha256": "known"}}
    with pytest.raises(AdmissionError, match="fixture preclose"):
        instance.reopen_owned_library()
    assert instance.owned_library.state == "revoked" and instance.state == "closed"


def test_completed_but_unverified_import_keeps_the_exact_native_reply():
    raw = {
        "content": [{"type": "text", "text": "raw original response"}],
        "structuredContent": {"imported": [7, 8]},
        "isError": False,
    }
    instance = NativeSession.__new__(NativeSession)
    instance._lock, instance._ids, instance._import_attempted = threading.RLock(), set(), False
    instance._prepare = lambda *_: {}
    instance._ensure_ready = lambda: None
    instance.session = SimpleNamespace(call=lambda *_: raw)
    revoked = []
    instance._invalidate = revoked.append
    returned = instance.call("import", {"paths": ["original.png"]})
    assert returned["native"] == copy.deepcopy(raw)
    assert returned["outcome"] == "completed_unverified" and returned["validation"]["ok"] is False
    assert revoked and instance._import_attempted and instance._ids == set()


def test_completed_write_error_is_not_mistaken_for_a_native_rollback():
    raw = {"content": [{"type": "text", "text": "NotSaved: fixture disk full"}], "isError": True}
    instance = NativeSession.__new__(NativeSession)
    instance._lock, instance._ids, instance._import_attempted = threading.RLock(), set(), False
    instance._prepare = lambda *_: {}
    instance._ensure_ready = lambda: None
    instance.session = SimpleNamespace(call=lambda *_: raw)
    revoked = []
    instance._invalidate = revoked.append
    returned = instance.call("import", {"paths": ["original.png"]})
    assert returned["native"] == raw and returned["outcome"] == "native_error"
    assert returned["validation"]["ok"] is False and revoked


@pytest.mark.parametrize("state", ["closed", "indeterminate"])
def test_observed_stopped_sdk_revokes_the_owned_reopen_capability(state):
    instance = NativeSession.__new__(NativeSession)
    guard = SimpleNamespace(state="active")
    guard.revoke = lambda: setattr(guard, "state", "revoked")
    instance.session, instance.owned_library = SimpleNamespace(state=state), guard
    with pytest.raises(RuntimeError, match="not replayed"):
        instance._ensure_ready()
    assert guard.state == "revoked"
