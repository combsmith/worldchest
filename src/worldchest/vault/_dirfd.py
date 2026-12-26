"""POSIX dir_fd and cross-platform Path helpers for TOCTOU-resistant vault file access."""

from __future__ import annotations

import contextlib
import errno
import hashlib
import json
import os
import stat
import sys
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import BinaryIO

from worldchest.domain.models import DeviceAccessError, UnsafeArchiveError, WorldChestError

type DirHandle = int | Path

DEFAULT_CHUNK_SIZE = 65_536

_USE_DIR_FD: bool = sys.platform != "win32" and os.open in os.supports_dir_fd
_O_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
_O_DIRECTORY = getattr(os, "O_DIRECTORY", 0)
_O_NONBLOCK = getattr(os, "O_NONBLOCK", 0)
_O_CLOEXEC = getattr(os, "O_CLOEXEC", 0)


def validate_entry_name(name: str, label: str = "entry name") -> str:
    """Reject empty, dot, dot-dot, slash, backslash, or NUL directory entry names."""
    if not name or name in (".", "..") or "/" in name or "\\" in name or "\x00" in name:
        raise UnsafeArchiveError(f"Invalid {label}: {name!r}")
    return name


def close_dir_handle(handle: DirHandle) -> None:
    """Close an integer directory descriptor; Path fallback handles are no-ops."""
    if isinstance(handle, int):
        os.close(handle)


def _enforce_private_dir_fd(dir_fd: int, display_path: Path | str) -> None:
    st = os.fstat(dir_fd)
    if not stat.S_ISDIR(st.st_mode):
        raise UnsafeArchiveError(f"Refusing non-directory vault path: {display_path}")
    if sys.platform != "win32":
        try:
            os.fchmod(dir_fd, 0o700)
        except OSError as exc:
            if (os.fstat(dir_fd).st_mode & 0o077) != 0:
                raise WorldChestError(
                    f"Failed to set private permissions (0700) on vault directory "
                    f"{display_path}: {exc}"
                ) from exc


def _enforce_private_dir_path(path: Path, display_path: Path | str) -> None:
    st = os.lstat(path)
    if stat.S_ISLNK(st.st_mode):
        raise UnsafeArchiveError(f"Refusing symlinked vault directory: {display_path}")
    if not stat.S_ISDIR(st.st_mode):
        raise UnsafeArchiveError(f"Refusing non-directory vault path: {display_path}")
    if sys.platform != "win32":
        try:
            os.chmod(path, 0o700)
        except OSError as exc:
            if (os.lstat(path).st_mode & 0o077) != 0:
                raise WorldChestError(
                    f"Failed to set private permissions (0700) on vault directory "
                    f"{display_path}: {exc}"
                ) from exc


def open_dir_fd(path: Path, *, create: bool = False) -> DirHandle:
    """Open a directory handle refusing a symlink target and enforcing mode 0700."""
    if path.is_symlink():
        raise UnsafeArchiveError(f"Refusing symlinked vault directory: {path}")
    if create:
        path.mkdir(parents=True, exist_ok=True, mode=0o700)
    if not _USE_DIR_FD:
        _enforce_private_dir_path(path, path)
        return path
    try:
        fd = os.open(path, os.O_RDONLY | _O_DIRECTORY | _O_NOFOLLOW | _O_CLOEXEC)
    except OSError as exc:
        if exc.errno in (errno.ELOOP, errno.ENOTDIR):
            raise UnsafeArchiveError(
                f"Refusing symlinked or non-directory vault path: {path}"
            ) from exc
        raise
    try:
        _enforce_private_dir_fd(fd, path)
    except BaseException:
        os.close(fd)
        raise
    return fd


def open_vault_dir_fd(vault_dir: Path, *, create: bool = False) -> DirHandle:
    """Open the vault root directory handle refusing symlinks and enforcing mode 0700."""
    return open_dir_fd(vault_dir, create=create)


def open_subdir_fd(
    parent_handle: DirHandle,
    name: str,
    *,
    create: bool = False,
    display_path: str = "",
) -> DirHandle:
    """Open a child directory anchored to parent_handle without following symlinks."""
    validate_entry_name(name, "directory name")
    label = display_path or name
    if not isinstance(parent_handle, int):
        child = parent_handle / name
        if child.is_symlink():
            raise UnsafeArchiveError(f"Refusing symlinked vault directory: {label}")
        if create:
            with contextlib.suppress(FileExistsError):
                child.mkdir(mode=0o700)
        _enforce_private_dir_path(child, label)
        return child
    if create:
        with contextlib.suppress(FileExistsError):
            os.mkdir(name, 0o700, dir_fd=parent_handle)
    try:
        fd = os.open(
            name,
            os.O_RDONLY | _O_DIRECTORY | _O_NOFOLLOW | _O_CLOEXEC,
            dir_fd=parent_handle,
        )
    except OSError as exc:
        if exc.errno in (errno.ELOOP, errno.ENOTDIR):
            raise UnsafeArchiveError(
                f"Refusing symlinked or non-directory vault path: {label}"
            ) from exc
        raise
    try:
        _enforce_private_dir_fd(fd, label)
    except BaseException:
        os.close(fd)
        raise
    return fd


def ensure_not_symlink_at(handle: DirHandle, name: str, *, display_path: str = "") -> bool:
    """Return True if entry exists and is not a symlink; raise UnsafeArchiveError if symlink."""
    validate_entry_name(name, "entry name")
    try:
        st = os.lstat(name, dir_fd=handle) if isinstance(handle, int) else os.lstat(handle / name)
    except FileNotFoundError:
        return False
    if stat.S_ISLNK(st.st_mode):
        raise UnsafeArchiveError(f"Refusing symlink inside vault: {display_path or name}")
    return True


def lstat_at(handle: DirHandle, name: str) -> os.stat_result:
    """lstat an entry relative to handle without following symlinks."""
    validate_entry_name(name, "entry name")
    if isinstance(handle, int):
        return os.lstat(name, dir_fd=handle)
    return os.lstat(handle / name)


def _open_regular_read_fd(dir_fd: int, filename: str, *, display_path: str = "") -> int:
    label = display_path or filename
    try:
        fd = os.open(
            filename,
            os.O_RDONLY | _O_NOFOLLOW | _O_NONBLOCK | _O_CLOEXEC,
            dir_fd=dir_fd,
        )
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise UnsafeArchiveError(f"Refusing symlink inside vault: {label}") from exc
        raise
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        os.close(fd)
        raise UnsafeArchiveError(f"Refusing non-regular file inside vault: {label}")
    return fd


@contextlib.contextmanager
def _open_regular_read_at(
    handle: DirHandle, filename: str, *, display_path: str = ""
) -> Iterator[BinaryIO]:
    validate_entry_name(filename, "filename")
    label = display_path or filename
    if isinstance(handle, int):
        fd = _open_regular_read_fd(handle, filename, display_path=label)
        with os.fdopen(fd, "rb") as stream:
            yield stream
        return
    target = handle / filename
    st = os.lstat(target)
    if stat.S_ISLNK(st.st_mode):
        raise UnsafeArchiveError(f"Refusing symlink inside vault: {label}")
    if not stat.S_ISREG(st.st_mode):
        raise UnsafeArchiveError(f"Refusing non-regular file inside vault: {label}")
    with open(target, "rb") as stream:
        yield stream


def read_regular_file_at(handle: DirHandle, filename: str, *, display_path: str = "") -> bytes:
    """Read a regular file relative to handle while rejecting symlinks and special files."""
    with _open_regular_read_at(handle, filename, display_path=display_path) as stream:
        return stream.read()


def read_bounded_regular_file_at(
    handle: DirHandle,
    filename: str,
    *,
    max_bytes: int,
    display_path: str = "",
) -> bytes | None:
    """Read up to max_bytes from a regular file handle; return None if larger than max_bytes."""
    with _open_regular_read_at(handle, filename, display_path=display_path) as stream:
        if os.fstat(stream.fileno()).st_size > max_bytes:
            return None
        data = stream.read(max_bytes + 1)
    return data if len(data) <= max_bytes else None


def stat_regular_file_size_at(handle: DirHandle, filename: str, *, display_path: str = "") -> int:
    """Open a regular file without following symlinks and return its fstat byte size."""
    with _open_regular_read_at(handle, filename, display_path=display_path) as stream:
        return os.fstat(stream.fileno()).st_size


def read_regular_file_stat_and_hashes_at(
    handle: DirHandle,
    filename: str,
    *,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    display_path: str = "",
) -> tuple[int, str, str]:
    """Stream (size_bytes, sha256_hex, md5_hex) for a regular file relative to handle."""
    sha256 = hashlib.sha256()
    md5 = hashlib.md5(usedforsecurity=False)
    total = 0
    with _open_regular_read_at(handle, filename, display_path=display_path) as stream:
        while chunk := stream.read(chunk_size):
            total += len(chunk)
            sha256.update(chunk)
            md5.update(chunk)
    return total, sha256.hexdigest(), md5.hexdigest()


def _create_temp_fd(handle: DirHandle, tmp_name: str) -> int:
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | _O_NOFOLLOW | _O_CLOEXEC
    if isinstance(handle, int):
        return os.open(tmp_name, flags, 0o600, dir_fd=handle)
    return os.open(handle / tmp_name, flags, 0o600)


def _unlink_at(handle: DirHandle, name: str) -> None:
    if isinstance(handle, int):
        os.unlink(name, dir_fd=handle)
    else:
        os.unlink(handle / name)


def _replace_in_dir(handle: DirHandle, tmp_name: str, target_name: str) -> None:
    if isinstance(handle, int):
        os.replace(tmp_name, target_name, src_dir_fd=handle, dst_dir_fd=handle)
    else:
        os.replace(handle / tmp_name, handle / target_name)


def _fchmod_private_file(fd: int) -> None:
    if sys.platform != "win32":
        with contextlib.suppress(OSError):
            os.fchmod(fd, 0o600)


def atomic_write_bytes_at(
    handle: DirHandle,
    filename: str,
    data: bytes,
    *,
    display_path: str = "",
) -> None:
    """Write bytes atomically relative to handle refusing symlink targets."""
    validate_entry_name(filename, "filename")
    label = display_path or filename
    ensure_not_symlink_at(handle, filename, display_path=label)
    tmp_name = f".{filename}.{os.urandom(6).hex()}.tmp"
    tmp_fd = _create_temp_fd(handle, tmp_name)
    try:
        with os.fdopen(tmp_fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
            _fchmod_private_file(stream.fileno())
        ensure_not_symlink_at(handle, filename, display_path=label)
        _replace_in_dir(handle, tmp_name, filename)
    except BaseException:
        with contextlib.suppress(OSError):
            _unlink_at(handle, tmp_name)
        raise


def atomic_write_json_at(
    handle: DirHandle,
    filename: str,
    payload: Mapping[str, object],
    *,
    display_path: str = "",
) -> None:
    """Serialize a mapping as UTF-8 JSON and persist it atomically relative to handle."""
    encoded = (json.dumps(payload, indent=2) + "\n").encode("utf-8")
    atomic_write_bytes_at(handle, filename, encoded, display_path=display_path)


def _blob_is_intact_at(shard_handle: DirHandle, content_hash: str, expected_size: int) -> bool:
    try:
        size, actual_sha256, _md5 = read_regular_file_stat_and_hashes_at(shard_handle, content_hash)
    except FileNotFoundError:
        return False
    return size == expected_size and actual_sha256 == content_hash


def store_blob_bytes_at(blobs_handle: DirHandle, content: bytes) -> tuple[int, str, str, bool]:
    """Store in-memory bytes as a sharded blob; return (size, sha256, md5, is_new)."""
    size = len(content)
    content_hash = hashlib.sha256(content).hexdigest()
    md5_digest = hashlib.md5(content, usedforsecurity=False).hexdigest()
    shard_handle = open_subdir_fd(blobs_handle, content_hash[:2], create=True)
    try:
        if ensure_not_symlink_at(shard_handle, content_hash) and _blob_is_intact_at(
            shard_handle, content_hash, size
        ):
            return size, content_hash, md5_digest, False
        atomic_write_bytes_at(shard_handle, content_hash, content)
        return size, content_hash, md5_digest, True
    finally:
        close_dir_handle(shard_handle)


def _open_source_fd(src_path: Path) -> int:
    if not _USE_DIR_FD and src_path.is_symlink():
        raise UnsafeArchiveError(f"Refusing symlinked source file: {src_path}")
    try:
        src_fd = os.open(src_path, os.O_RDONLY | _O_NOFOLLOW | _O_NONBLOCK | _O_CLOEXEC)
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise UnsafeArchiveError(f"Refusing symlinked source file: {src_path}") from exc
        raise DeviceAccessError(f"Failed to read source file '{src_path}': {exc}") from exc
    try:
        st = os.fstat(src_fd)
    except OSError as exc:
        os.close(src_fd)
        raise DeviceAccessError(f"Failed to read source file '{src_path}': {exc}") from exc
    if not stat.S_ISREG(st.st_mode):
        os.close(src_fd)
        raise UnsafeArchiveError(f"Refusing non-regular source file: {src_path}")
    return src_fd


def _read_source_chunk(src_handle: BinaryIO, src_path: Path, chunk_size: int) -> bytes:
    try:
        return src_handle.read(chunk_size)
    except OSError as exc:
        raise DeviceAccessError(f"Failed to read source file '{src_path}': {exc}") from exc


def _hash_fd(src_fd: int, src_path: Path, *, chunk_size: int) -> tuple[int, str, str]:
    sha256 = hashlib.sha256()
    md5 = hashlib.md5(usedforsecurity=False)
    total = 0
    with os.fdopen(src_fd, "rb", closefd=False) as src_handle:
        while chunk := _read_source_chunk(src_handle, src_path, chunk_size):
            total += len(chunk)
            sha256.update(chunk)
            md5.update(chunk)
    return total, sha256.hexdigest(), md5.hexdigest()


def _stream_fd_to_temp_fd(
    src_fd: int,
    src_path: Path,
    tmp_fd: int,
    *,
    chunk_size: int,
) -> tuple[int, str]:
    sha256 = hashlib.sha256()
    total = 0
    with (
        os.fdopen(tmp_fd, "wb") as dst_handle,
        os.fdopen(src_fd, "rb", closefd=False) as src_handle,
    ):
        while chunk := _read_source_chunk(src_handle, src_path, chunk_size):
            total += len(chunk)
            sha256.update(chunk)
            dst_handle.write(chunk)
        dst_handle.flush()
        os.fsync(dst_handle.fileno())
        _fchmod_private_file(dst_handle.fileno())
    return total, sha256.hexdigest()


def _copy_fd_to_blob_at(
    src_fd: int,
    src_path: Path,
    shard_handle: DirHandle,
    content_hash: str,
    *,
    expected_size: int,
    chunk_size: int,
) -> None:
    try:
        os.lseek(src_fd, 0, os.SEEK_SET)
    except OSError as exc:
        raise DeviceAccessError(f"Failed to read source file '{src_path}': {exc}") from exc
    tmp_name = f".{content_hash}.{os.urandom(6).hex()}.tmp"
    tmp_fd = _create_temp_fd(shard_handle, tmp_name)
    try:
        actual_size, actual_hash = _stream_fd_to_temp_fd(
            src_fd, src_path, tmp_fd, chunk_size=chunk_size
        )
        if actual_size != expected_size or actual_hash != content_hash:
            raise DeviceAccessError(
                f"Source file '{src_path}' changed during backup "
                f"(expected {expected_size} bytes / {content_hash}, "
                f"got {actual_size} bytes / {actual_hash})"
            )
        ensure_not_symlink_at(shard_handle, content_hash)
        _replace_in_dir(shard_handle, tmp_name, content_hash)
    except BaseException:
        with contextlib.suppress(OSError):
            _unlink_at(shard_handle, tmp_name)
        raise


def store_blob_from_path_at(
    blobs_handle: DirHandle,
    src_path: Path,
    *,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
) -> tuple[int, str, str, bool]:
    """Hash src_path first for zero-write dedup, then stream only if absent or corrupt."""
    src_fd = _open_source_fd(src_path)
    try:
        total, content_hash, md5_digest = _hash_fd(src_fd, src_path, chunk_size=chunk_size)
        shard_handle = open_subdir_fd(blobs_handle, content_hash[:2], create=True)
        try:
            if ensure_not_symlink_at(shard_handle, content_hash) and _blob_is_intact_at(
                shard_handle, content_hash, total
            ):
                return total, content_hash, md5_digest, False
            _copy_fd_to_blob_at(
                src_fd,
                src_path,
                shard_handle,
                content_hash,
                expected_size=total,
                chunk_size=chunk_size,
            )
            return total, content_hash, md5_digest, True
        finally:
            close_dir_handle(shard_handle)
    finally:
        os.close(src_fd)


def listdir_names_at(handle: DirHandle) -> list[str]:
    """Return sorted directory entry names anchored to handle."""
    return sorted(os.listdir(handle))
