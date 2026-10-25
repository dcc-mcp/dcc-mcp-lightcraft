"""Owned-library readmission for the reviewed Linux LightCraft0.14.0 profile.

No constructor accepts an existing library, and no operation removes a lock.
These guards do not provide an operating-system security sandbox or stop
another process modifying a file after a successful admission check.
"""

from __future__ import annotations

import errno
import hashlib
import json
import os
import stat
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

MAX_ENTRIES = 256
MAX_TOTAL_BYTES = 64 * 1024 * 1024
MAX_FILE_BYTES = 16 * 1024 * 1024
_ROOT_FILES = frozenset(
    {"catalog.snap", "catalog.log", "catalog.lock", "catalog.lock.owner", "presets.json", "view.json", "prefs.json"}
)
_ROOT_DIRECTORIES = frozenset({"Originals", "thumbs"})


class AdmissionError(RuntimeError):
    """The owned library cannot safely enter the next explicit session."""


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate catalog JSON key")
        result[key] = value
    return result


@dataclass(frozen=True)
class ChildIdentity:
    pid: int
    parent_pid: int
    birth_ticks: int
    executable_device: int
    executable_inode: int


def _supported() -> None:
    if sys.platform != "linux" or os.name != "posix" or not hasattr(os, "O_NOFOLLOW"):
        raise AdmissionError("owned library admission requires the reviewed Linux /proc and POSIX-lock profile")


def _directory_identity(path: Path) -> tuple[int, int]:
    metadata = path.lstat()
    if not stat.S_ISDIR(metadata.st_mode) or stat.S_ISLNK(metadata.st_mode):
        raise AdmissionError("owned directory was replaced or is not a plain directory")
    return metadata.st_dev, metadata.st_ino


def _read_regular(path: Path | str, limit: int, *, dir_fd: int | None = None) -> tuple[bytes, os.stat_result]:
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=dir_fd)
    try:
        before = os.fstat(fd)
        if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or before.st_size > limit:
            raise AdmissionError("library entries must be bounded single-link regular files")
        chunks, total = [], 0
        while chunk := os.read(fd, min(64 * 1024, limit + 1 - total)):
            total += len(chunk)
            if total > limit:
                raise AdmissionError("library entry grew beyond its admission limit")
            chunks.append(chunk)
        after = os.fstat(fd)
        if (before.st_size, before.st_mtime_ns, before.st_ino) != (
            after.st_size,
            after.st_mtime_ns,
            after.st_ino,
        ):
            raise AdmissionError("library entry changed during admission")
        return b"".join(chunks), before
    finally:
        os.close(fd)


def _process_identity(pid: int) -> ChildIdentity:
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 1:
        raise AdmissionError("invalid native child identity")
    proc = Path("/proc") / str(pid)
    try:
        # comm may contain spaces or ')'; fields after its last ')' begin at3.
        raw = (proc / "stat").read_bytes()
        if len(raw) > 4096:
            raise AdmissionError("unexpected process-stat record")
        fields = raw[raw.rindex(b")") + 2 :].split()
        parent, birth = int(fields[1]), int(fields[19])
        executable = (proc / "exe").stat()
    except FileNotFoundError as exc:
        raise ProcessLookupError(pid) from exc
    except (ValueError, IndexError, OSError) as exc:
        raise AdmissionError("cannot verify native child process metadata") from exc
    return ChildIdentity(pid, parent, birth, executable.st_dev, executable.st_ino)


def _own_child_pids() -> set[int]:
    """Read only this adapter process's thread children before any PID lookup."""
    children: set[int] = set()
    try:
        tasks = list(Path("/proc/self/task").iterdir())
        if len(tasks) > 512:
            raise AdmissionError("adapter thread inventory exceeds its admission bound")
        for task in tasks:
            try:
                data = (task / "children").read_bytes()
            except FileNotFoundError:
                continue  # A thread that exited while enumerating this process.
            if len(data) > 16384 or any(not token.isdigit() for token in data.split()):
                raise AdmissionError("invalid adapter-owned child inventory")
            children.update(int(token) for token in data.split())
            if len(children) > 1024:
                raise AdmissionError("adapter child inventory exceeds its admission bound")
    except OSError as exc:
        raise AdmissionError("cannot enumerate this adapter's own native children") from exc
    return children


def _probe_lock(path: Path | str, *, held: bool, dir_fd: int | None = None) -> tuple[int, int]:
    import fcntl

    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=dir_fd)
    acquired = False
    try:
        metadata = os.fstat(fd)
        if not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1:
            raise AdmissionError("catalog lock is not a single-link regular file")
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            acquired = True
        except OSError as exc:
            if exc.errno not in (errno.EAGAIN, errno.EWOULDBLOCK):
                raise AdmissionError("filesystem does not provide the required lock proof") from exc
        if acquired == held:
            raise AdmissionError("catalog lock ownership does not match the required session state")
        return metadata.st_dev, metadata.st_ino
    finally:
        try:
            if acquired:
                fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)


def _fdinfo_has_lock(data: bytes, child: ChildIdentity, identity: tuple[int, int]) -> bool:
    if len(data) > 16384:
        raise AdmissionError("owned lock descriptor metadata exceeds its byte bound")
    for line in data.splitlines():
        fields = line.split()
        if len(fields) < 9 or fields[0] != b"lock:" or fields[2:5] != [b"FLOCK", b"ADVISORY", b"WRITE"]:
            continue
        try:
            device_major, device_minor, inode = fields[6].split(b":")
            if (
                int(fields[5]) == child.pid
                and int(device_major, 16) == os.major(identity[0])
                and int(device_minor, 16) == os.minor(identity[0])
                and int(inode) == identity[1]
                and fields[7:9] == [b"0", b"EOF"]
            ):
                return True
        except (ValueError, IndexError):
            continue
    return False


def _child_has_lock_inode(child: ChildIdentity, identity: tuple[int, int]) -> bool:
    try:
        for descriptor in (Path("/proc") / str(child.pid) / "fd").iterdir():
            try:
                metadata = descriptor.stat()
            except FileNotFoundError:
                continue
            if (metadata.st_dev, metadata.st_ino) == identity:
                info = descriptor.parent.parent / "fdinfo" / descriptor.name
                if _fdinfo_has_lock(info.read_bytes(), child, identity):
                    return True
    except OSError as exc:
        raise AdmissionError("cannot prove the owned child has this catalog lock inode open") from exc
    return False


class OwnedLibrary:
    """Fresh process-owned paths and a single explicit close/reopen capability.

    Future service code must first complete the official MCP handshake and then
    call verify_live_child before advertising readiness. SDK shutdown owns child
    termination. This class never starts, attaches to, signals or kills a process.
    """

    def __init__(self, workspace: Path):
        _supported()
        supplied = Path(workspace)
        if supplied.is_symlink():
            raise AdmissionError("workspace must not be a symlink")
        root = supplied.resolve(strict=True)
        if not root.is_dir():
            raise AdmissionError("workspace must be an existing dedicated directory")
        self.private = Path(tempfile.mkdtemp(prefix=".lightcraft-owned-", dir=root))
        self.library = self.private / "library"
        self.configuration = self.private / "configuration"
        self.temporary = self.private / "temporary"
        for path in (self.library, self.configuration, self.temporary):
            path.mkdir(mode=0o700)
        self._directories = {
            path: _directory_identity(path) for path in (self.private, self.library, self.configuration, self.temporary)
        }
        self._child: ChildIdentity | None = None
        self._snapshot: tuple | None = None
        self._state = "fresh"

    @property
    def state(self) -> str:
        return self._state

    def revoke(self) -> None:
        """The owning SDK adapter must revoke this capability after an unknown outcome."""
        self._state, self._snapshot = "revoked", None

    def _check_directories(self) -> None:
        for path, identity in self._directories.items():
            if _directory_identity(path) != identity:
                raise AdmissionError("owned library directory identity changed")

    def child_environment(self) -> dict[str, str]:
        if self._state not in {"fresh", "reopening"}:
            raise AdmissionError("a child profile is only available for an explicit new session")
        self._check_directories()
        return {
            "LIGHTCRAFT_CONFIG_DIR": str(self.configuration),
            "TMPDIR": str(self.temporary),
            "TMP": str(self.temporary),
            "TEMP": str(self.temporary),
        }

    def _revoke(self, exc: BaseException):
        self.revoke()
        raise AdmissionError("owned library admission revoked: " + str(exc)) from exc

    def _open_library_directory(self) -> int:
        self._check_directories()
        fd = os.open(self.library, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            metadata = os.fstat(fd)
            if (metadata.st_dev, metadata.st_ino) != self._directories[self.library]:
                raise AdmissionError("opened library has a different directory identity")
            return fd
        except BaseException:
            os.close(fd)
            raise

    def verify_live_child(self, expected_binary: Path) -> ChildIdentity:
        if self._state not in {"fresh", "reopening", "active"}:
            raise AdmissionError("no live-child admission is available in state " + self._state)
        try:
            library_fd = self._open_library_directory()
            try:
                lock_inode = _probe_lock("catalog.lock", held=True, dir_fd=library_fd)
                raw, _ = _read_regular("catalog.lock.owner", 4096, dir_fd=library_fd)
            finally:
                os.close(library_fd)
            owner = json.loads(raw)
            if not isinstance(owner, dict) or owner.get("version") != "0.14.0":
                raise AdmissionError("the native owner record is not the reviewed LightCraft release")
            candidate = owner.get("pid")
            if type(candidate) is not int or candidate not in _own_child_pids():
                raise AdmissionError("catalog owner is not in this adapter's own child inventory")
            child = _process_identity(candidate)
            binary = Path(expected_binary).resolve(strict=True).stat()
            if child.parent_pid != os.getpid() or (
                child.executable_device,
                child.executable_inode,
            ) != (binary.st_dev, binary.st_ino):
                raise AdmissionError("catalog owner is not this process's expected native child")
            if self._child is not None and self._state == "active" and child != self._child:
                raise AdmissionError("the owned native child birth identity changed")
            if not _child_has_lock_inode(child, lock_inode):
                raise AdmissionError("native child does not hold the required catalog lock inode")
            self._child, self._state = child, "active"
            return child
        except (AdmissionError, OSError, ValueError, TypeError) as exc:
            self._revoke(exc)

    def _tree_snapshot(self) -> tuple:
        entries, total = [], 0
        pending = [(self._open_library_directory(), (), 0)]
        try:
            while pending:
                directory_fd, parts, depth = pending.pop()
                try:
                    if depth > 4:
                        raise AdmissionError("library tree exceeds the reviewed depth")
                    for name in sorted(os.listdir(directory_fd)):
                        relative = (*parts, name)
                        metadata = os.stat(name, dir_fd=directory_fd, follow_symlinks=False)
                        if len(entries) >= MAX_ENTRIES:
                            raise AdmissionError("library tree exceeds the reviewed entry count")
                        if stat.S_ISDIR(metadata.st_mode):
                            if depth == 0 and name not in _ROOT_DIRECTORIES:
                                raise AdmissionError("unreviewed root directory in library")
                            if relative[0] not in _ROOT_DIRECTORIES:
                                raise AdmissionError("unreviewed library directory")
                            child_fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=directory_fd)
                            try:
                                opened = os.fstat(child_fd)
                                if (opened.st_dev, opened.st_ino) != (metadata.st_dev, metadata.st_ino):
                                    raise AdmissionError("library directory changed during admission")
                            except BaseException:
                                os.close(child_fd)
                                raise
                            entries.append(("/".join(relative), "directory", opened.st_dev, opened.st_ino))
                            pending.append((child_fd, relative, depth + 1))
                        else:
                            if depth == 0 and name not in _ROOT_FILES:
                                raise AdmissionError("unreviewed root file in library")
                            if depth > 0 and relative[0] == "Originals" and Path(name).suffix.lower() != ".png":
                                raise AdmissionError("only the reviewed PNG original belongs in this library")
                            data, opened = _read_regular(name, MAX_FILE_BYTES, dir_fd=directory_fd)
                            if (opened.st_dev, opened.st_ino) != (metadata.st_dev, metadata.st_ino):
                                raise AdmissionError("library file changed during admission")
                            total += len(data)
                            if total > MAX_TOTAL_BYTES:
                                raise AdmissionError("library tree exceeds the reviewed byte count")
                            entries.append(
                                (
                                    "/".join(relative),
                                    "file",
                                    opened.st_dev,
                                    opened.st_ino,
                                    opened.st_size,
                                    opened.st_mtime_ns,
                                    hashlib.sha256(data).hexdigest(),
                                )
                            )
                finally:
                    os.close(directory_fd)
        finally:
            for descriptor, _, _ in pending:
                os.close(descriptor)
        names = {row[0] for row in entries}
        # LightCraft's normal LibraryLock::drop removes its owner metadata, not
        # catalog.lock. Active verification requires owner; closed admission
        # must accept its documented absence and retain it strictly if present.
        if "catalog.lock" not in names or not names.intersection({"catalog.snap", "catalog.log"}):
            raise AdmissionError("owned library has no supported persistent catalog")
        return tuple(sorted(entries))

    def _require_child_gone(self) -> None:
        if self._child is None:
            raise AdmissionError("no previously verified owned native child")
        if self._child.pid not in _own_child_pids():
            return  # Do not inspect a former PID that may now belong to another process.
        try:
            _process_identity(self._child.pid)
        except ProcessLookupError:
            return
        raise AdmissionError("previous child PID still exists; SDK shutdown must complete first")

    def seal_after_sdk_shutdown(self) -> dict:
        """Record only after successful owned SDK shutdown; never assume close saved."""
        if self._state != "active":
            raise AdmissionError("only an active verified child can enter closed readmission")
        try:
            self._require_child_gone()
            library_fd = self._open_library_directory()
            try:
                _probe_lock("catalog.lock", held=False, dir_fd=library_fd)
            finally:
                os.close(library_fd)
            self._snapshot = self._tree_snapshot()
            self._state = "sealed"
            return {"entries": len(self._snapshot), "sealed": True, "native_persistence_verified": False}
        except (AdmissionError, OSError, ValueError) as exc:
            self._revoke(exc)

    def admit_fresh_reopen(self) -> None:
        """Allow exactly one explicit fresh session on these same process-owned paths."""
        if self._state != "sealed" or self._snapshot is None:
            raise AdmissionError("there is no sealed owned-library reopen capability")
        try:
            self._require_child_gone()
            library_fd = self._open_library_directory()
            try:
                _probe_lock("catalog.lock", held=False, dir_fd=library_fd)
            finally:
                os.close(library_fd)
            if self._tree_snapshot() != self._snapshot:
                raise AdmissionError("closed library differs from its owned shutdown snapshot")
            self._state = "reopening"
        except (AdmissionError, OSError, ValueError) as exc:
            self._revoke(exc)

    def closed_catalog(self) -> dict:
        """Read only the still-matching in-memory sealed snapshot, never a caller path."""
        if self._state != "sealed" or self._snapshot is None:
            raise AdmissionError("closed catalog readback requires this service's sealed library")
        try:
            if self._tree_snapshot() != self._snapshot:
                raise AdmissionError("closed catalog tree changed before schema readback")
            descriptor = self._open_library_directory()
            try:
                snapshot, _ = _read_regular("catalog.snap", MAX_FILE_BYTES, dir_fd=descriptor)
                log, _ = _read_regular("catalog.log", MAX_FILE_BYTES, dir_fd=descriptor)
            finally:
                os.close(descriptor)
            if log:
                raise AdmissionError("normal closed snapshot must have a fully reset journal")

            def bad_number(value):
                raise ValueError("nonfinite catalog JSON number: " + value)

            value = json.loads(snapshot, object_pairs_hook=_unique_object, parse_constant=bad_number)
            if not isinstance(value, dict):
                raise AdmissionError("closed catalog is not a JSON object")
            return value
        except (AdmissionError, OSError, ValueError) as exc:
            self._revoke(exc)
