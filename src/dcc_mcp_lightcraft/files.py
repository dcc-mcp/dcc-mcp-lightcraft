"""Single-PNG snapshots and create-new exports beneath explicitly owned roots."""

from __future__ import annotations

import hashlib
import os
import re
import stat
from pathlib import Path

from .library import OwnedLibrary
from .png import MAX_PNG_BYTES, inspect_png

_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\.png\Z", re.IGNORECASE)


def png_name(value: str) -> str:
    if not isinstance(value, str) or not _NAME.fullmatch(value):
        raise ValueError("PNG path must be a simple new artifact basename")
    return value


class FileWorkspace:
    def __init__(self, workspace: Path, owned: OwnedLibrary):
        self.owned = owned
        self.root = Path(workspace).resolve(strict=True)
        if self.root != owned.private.parent:
            raise ValueError("file workspace must be the owner of this fresh library")
        self.inputs, self.exports = owned.private / "inputs", owned.private / "exports"
        self.inputs.mkdir(mode=0o700)
        self.exports.mkdir(mode=0o700)
        self._directories = {
            path: (path.stat().st_dev, path.stat().st_ino) for path in (self.root, self.inputs, self.exports)
        }

    def _directory(self, path: Path) -> int:
        descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            metadata = os.fstat(descriptor)
            if (metadata.st_dev, metadata.st_ino) != self._directories[path]:
                raise ValueError("owned file directory identity changed")
            return descriptor
        except BaseException:
            os.close(descriptor)
            raise

    @staticmethod
    def _copy(source_fd: int, destination_fd: int, name: str, path: Path, expected_sha256: str | None = None) -> dict:
        before = os.fstat(source_fd)
        if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or before.st_size > MAX_PNG_BYTES:
            raise ValueError("PNG must be a bounded single-link regular file")
        output = os.open(name, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600, dir_fd=destination_fd)
        try:
            digest, count = hashlib.sha256(), 0
            while chunk := os.read(source_fd, 64 * 1024):
                count += len(chunk)
                if count > MAX_PNG_BYTES:
                    raise ValueError("PNG grew beyond its admitted byte size")
                digest.update(chunk)
                view = memoryview(chunk)
                while view:
                    written = os.write(output, view)
                    if written <= 0:
                        raise OSError("PNG publication did not progress")
                    view = view[written:]
            after = os.fstat(source_fd)
            if (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) != (
                after.st_dev,
                after.st_ino,
                after.st_size,
                after.st_mtime_ns,
            ):
                raise ValueError("PNG changed while being snapshotted")
            if expected_sha256 is not None and digest.hexdigest() != expected_sha256:
                raise ValueError("PNG changed between inspection and publication")
            os.fsync(output)
            return {"path": str(path / name), "bytes": count, "sha256": digest.hexdigest()}
        except BaseException:
            os.unlink(name, dir_fd=destination_fd)  # Only the new file created above.
            raise
        finally:
            os.close(output)

    @staticmethod
    def _inspect_fd(descriptor: int, *, source: bool) -> dict:
        metadata = os.fstat(descriptor)
        if not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1 or metadata.st_size > MAX_PNG_BYTES:
            raise ValueError("PNG must be a bounded single-link regular file")
        data = bytearray()
        while chunk := os.read(descriptor, min(64 * 1024, MAX_PNG_BYTES + 1 - len(data))):
            data.extend(chunk)
            if len(data) > MAX_PNG_BYTES:
                raise ValueError("PNG grew beyond the decode bound")
        os.lseek(descriptor, 0, os.SEEK_SET)
        return {**inspect_png(bytes(data), source=source), "sha256": hashlib.sha256(data).hexdigest()}

    def stage(self, source: Path, name: str) -> dict:
        name = png_name(name)
        descriptor = os.open(Path(source).absolute(), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        try:
            destination = self._directory(self.inputs)
            try:
                receipt = self._copy(descriptor, destination, name, self.inputs)
                copied = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=destination)
                try:
                    dimensions = self._inspect_fd(copied, source=True)
                    if dimensions["sha256"] != receipt["sha256"]:
                        raise ValueError("input snapshot changed before PNG admission")
                finally:
                    os.close(copied)
                return {**receipt, **dimensions}
            finally:
                os.close(destination)
        finally:
            os.close(descriptor)

    def export_path(self, name: str) -> Path:
        name = png_name(name)
        descriptor = self._directory(self.exports)
        try:
            try:
                os.stat(name, dir_fd=descriptor, follow_symlinks=False)
            except FileNotFoundError:
                return self.exports / name
            raise ValueError("native export must use a new output name")
        finally:
            os.close(descriptor)

    def publish(self, name: str, dimensions: dict) -> dict:
        name = png_name(name)
        source_root = self._directory(self.exports)
        try:
            destination = self._directory(self.root)
            try:
                descriptor = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=source_root)
                try:
                    actual = self._inspect_fd(descriptor, source=False)
                    if (actual["width"], actual["height"]) != (dimensions["width"], dimensions["height"]):
                        raise ValueError("native PNG dimensions differ from the admitted original")
                    return {
                        **self._copy(descriptor, destination, name, self.root, actual["sha256"]),
                        **actual,
                    }
                finally:
                    os.close(descriptor)
            finally:
                os.close(destination)
        finally:
            os.close(source_root)

    def verify_copied_original(self, receipt: dict) -> dict:
        library = self.owned._open_library_directory()
        try:
            originals = os.open("Originals", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=library)
            try:
                names = os.listdir(originals)
                if len(names) != 1 or Path(names[0]).suffix.lower() != ".png":
                    raise ValueError("native library must contain one copied PNG original")
                descriptor = os.open(names[0], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=originals)
                try:
                    actual = self._inspect_fd(descriptor, source=True)
                    if actual["sha256"] != receipt["sha256"]:
                        raise ValueError("native copied original differs from the staged PNG")
                    return {**receipt, **actual, "path": str(self.owned.library / "Originals" / names[0])}
                finally:
                    os.close(descriptor)
            finally:
                os.close(originals)
        finally:
            os.close(library)
