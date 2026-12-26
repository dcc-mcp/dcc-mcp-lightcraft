"""Owned-library confinement and exposure round-trip helpers.

LightCraft has no automation read/write-root flags, so automation workflows
that create or mutate a library should isolate themselves inside a fresh,
caller-owned directory with a dedicated ``LIGHTCRAFT_CONFIG_DIR``. This module
provides those boundaries using only the Python standard library:

* It always creates a new private library tree beneath an existing workspace
  and never accepts an existing user library path.
* It never removes ``catalog.lock`` or adopts foreign lock files.
* It discovers command and develop-control ids from the installed CLI at call
  time rather than hardcoding upstream tables or catalog format versions.
* It is a confinement helper for well-behaved callers, not an OS sandbox.
"""

from __future__ import annotations

import math
import os
import re
import stat
import tempfile
from pathlib import Path
from typing import Any

from .cli_transport import CliError, CliTransport

_EXPORT_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\.png$", re.IGNORECASE)
_LOCK_NAMES = ("catalog.lock", "catalog.lock.owner")


class OwnedLibraryError(RuntimeError):
    """An owned-library boundary or persistence check failed."""


def validate_export_name(name: str) -> str:
    """Validate that an export name is a simple, create-new PNG basename."""
    if not isinstance(name, str) or not _EXPORT_NAME.fullmatch(name) or ".." in name:
        raise OwnedLibraryError("export name must be a simple PNG basename without path traversal")
    return name


def _directory_identity(path: Path) -> tuple[int, int]:
    metadata = path.lstat()
    if not stat.S_ISDIR(metadata.st_mode) or stat.S_ISLNK(metadata.st_mode):
        raise OwnedLibraryError(f"owned directory is missing or not a plain directory: {path.name}")
    return (metadata.st_dev, metadata.st_ino)


class OwnedLibrary:
    """A freshly created, process-owned LightCraft library workspace."""

    def __init__(self, workspace: str | Path) -> None:
        base = Path(workspace)
        if base.is_symlink():
            raise OwnedLibraryError("workspace must not be a symlink")
        if not base.exists() or not base.is_dir():
            raise OwnedLibraryError("workspace must be an existing directory")
        self._workspace = base.resolve(strict=True)
        self._private = Path(tempfile.mkdtemp(prefix="lightcraft-owned-", dir=str(self._workspace)))
        self._library = self._private / "library"
        self._config = self._private / "config"
        self._exports = self._private / "exports"
        self._temp = self._private / "tmp"
        for directory in (self._library, self._config, self._exports, self._temp):
            directory.mkdir(mode=0o700)
        self._identities: dict[Path, tuple[int, int]] = {
            directory: _directory_identity(directory)
            for directory in (self._workspace, self._private, self._library, self._config, self._exports, self._temp)
        }
        self._seen_lock_files: set[str] = set()
        self._catalog_lock_identity: tuple[int, int] | None = None

    @property
    def workspace(self) -> Path:
        return self._workspace

    @property
    def private(self) -> Path:
        return self._private

    @property
    def library(self) -> Path:
        return self._library

    @property
    def config(self) -> Path:
        return self._config

    @property
    def exports(self) -> Path:
        return self._exports

    @property
    def temp(self) -> Path:
        return self._temp

    def env(self) -> dict[str, str]:
        """Return process-local environment overrides for isolated CLI runs."""
        self.verify_boundaries()
        temp_dir = str(self._temp)
        return {
            "LIGHTCRAFT_CONFIG_DIR": str(self._config),
            "TMPDIR": temp_dir,
            "TMP": temp_dir,
            "TEMP": temp_dir,
        }

    def verify_boundaries(self) -> None:
        """Verify owned directory identities and lock-file integrity."""
        for directory, expected in self._identities.items():
            if _directory_identity(directory) != expected:
                raise OwnedLibraryError(f"owned directory identity changed: {directory.name}")
        for name in _LOCK_NAMES:
            candidate = self._library / name
            if candidate.exists() or candidate.is_symlink():
                metadata = candidate.lstat()
                if not stat.S_ISREG(metadata.st_mode) or stat.S_ISLNK(metadata.st_mode):
                    raise OwnedLibraryError(f"lock entry must be a plain regular file: {name}")
                if name == "catalog.lock":
                    identity = (metadata.st_dev, metadata.st_ino)
                    if self._catalog_lock_identity is None:
                        self._catalog_lock_identity = identity
                    elif identity != self._catalog_lock_identity:
                        raise OwnedLibraryError("catalog.lock identity changed after creation")
                self._seen_lock_files.add(name)
            elif name == "catalog.lock" and name in self._seen_lock_files:
                raise OwnedLibraryError("catalog.lock was removed after creation")

    def reserve_export_path(self, name: str) -> Path:
        """Return a new, non-existing PNG path inside the owned export folder."""
        self.verify_boundaries()
        safe_name = validate_export_name(name)
        destination = self._exports / safe_name
        if destination.exists() or destination.is_symlink():
            raise OwnedLibraryError(f"export target already exists: {safe_name}")
        if destination.resolve(strict=False).parent != self._exports.resolve(strict=True):
            raise OwnedLibraryError("export target escaped the owned export directory")
        return destination


def ensure_healthy_library_info(info: dict[str, Any]) -> None:
    """Reject ``library.info`` payloads that report persistence errors."""
    if not isinstance(info, dict):
        raise OwnedLibraryError("library.info must return an object")
    for key in ("lastError", "unsavedError"):
        value = info.get(key)
        if value:
            raise OwnedLibraryError(f"library.info reported {key}: {value}")


def find_exposure_control(controls: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Discover the exposure develop control from live ``controls --json`` data."""
    exact: dict[str, Any] | None = None
    fallback: dict[str, Any] | None = None
    for item in controls:
        if not isinstance(item, dict):
            continue
        control_id = item.get("id")
        if not isinstance(control_id, str) or not control_id:
            continue
        lowered_id = control_id.lower()
        if lowered_id == "exposure":
            return item
        if exact is None and lowered_id.endswith(".exposure"):
            exact = item
        label = item.get("label")
        if fallback is None and isinstance(label, str) and label.strip().lower() == "exposure":
            fallback = item
    return exact or fallback


def _validate_exposure_value(value: Any, control: dict[str, Any] | None = None) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise OwnedLibraryError("exposure value must be a finite number")
    number = float(value)
    minimum = control.get("min") if isinstance(control, dict) else None
    maximum = control.get("max") if isinstance(control, dict) else None
    if isinstance(minimum, (int, float)) and not isinstance(minimum, bool) and number < float(minimum):
        raise OwnedLibraryError(f"exposure {number} is below control minimum {minimum}")
    if isinstance(maximum, (int, float)) and not isinstance(maximum, bool) and number > float(maximum):
        raise OwnedLibraryError(f"exposure {number} is above control maximum {maximum}")
    return number


def _extract_control_value(payload: Any, control_id: str) -> Any:
    """Resolve a dotted develop-control id from a nested ``develop.get`` payload."""
    current = payload
    for part in control_id.split("."):
        if not isinstance(current, dict) or part not in current:
            return None
        current = current[part]
    return current


def run_exposure_round_trip(
    transport: CliTransport,
    owned: OwnedLibrary,
    *,
    exposure_value: float,
    import_path: str | Path | None = None,
    set_command: str | None = None,
    get_command: str | None = None,
) -> dict[str, Any]:
    """Check library health and run a single-attempt exposure round trip.

    Command and control identifiers are read from the host at call time. If the
    installed CLI does not expose both a usable exposure control and set/get
    commands, the workflow returns ``status: "skipped"`` rather than guessing.
    When ``import_path`` is provided, it is passed via ``--import`` to both
    invocations so ``develop.set`` has an active photo and ``develop.get``
    re-selects that same photo to verify persistence on disk.
    """
    owned.verify_boundaries()
    env = owned.env()
    commands = transport.commands()
    command_ids = {item["id"] for item in commands if isinstance(item, dict) and isinstance(item.get("id"), str)}
    controls = transport.controls()
    exposure_control = find_exposure_control(controls)
    target_value = _validate_exposure_value(exposure_value, exposure_control)

    before_info = transport.library_info(owned.library, env=env)
    ensure_healthy_library_info(before_info)
    owned.verify_boundaries()

    resolved_set = set_command or "develop.set"
    resolved_get = get_command or "develop.get"
    set_available = resolved_set in command_ids
    get_available = resolved_get in command_ids
    if exposure_control is None or not set_available or not get_available:
        return {
            "ok": True,
            "status": "skipped",
            "reason": "host did not advertise an exposure control and develop set/get commands",
            "exposure_control": exposure_control,
            "set_command": resolved_set if set_available else None,
            "get_command": resolved_get if get_available else None,
            "library_info_before": before_info,
            "retry_safe": False,
        }

    control_id = exposure_control["id"]
    try:
        set_result = transport.run_command(
            resolved_set,
            {"control": control_id, "value": target_value},
            library=owned.library,
            import_path=import_path,
            env=env,
        )
        get_result = transport.run_command(
            resolved_get,
            None,
            library=owned.library,
            import_path=import_path,
            env=env,
        )
        after_info = transport.library_info(owned.library, env=env)
        ensure_healthy_library_info(after_info)
    except CliError as exc:
        raise OwnedLibraryError(f"exposure round trip failed without automatic retry: {exc}") from exc
    owned.verify_boundaries()

    readback = _extract_control_value(get_result, control_id)
    matched = (
        isinstance(readback, (int, float))
        and not isinstance(readback, bool)
        and math.isclose(float(readback), target_value, rel_tol=1e-6, abs_tol=1e-6)
    )
    return {
        "ok": matched,
        "status": "completed" if matched else "mismatch",
        "control": control_id,
        "requested_value": target_value,
        "readback_value": readback,
        "set_result": set_result,
        "get_result": get_result,
        "library_info_before": before_info,
        "library_info_after": after_info,
        "retry_safe": False,
    }


def is_lock_file_present(owned: OwnedLibrary) -> bool:
    """Report whether ``catalog.lock`` exists as a regular file."""
    lock_path = owned.library / "catalog.lock"
    return lock_path.is_file() and not lock_path.is_symlink() and os.path.exists(lock_path)
