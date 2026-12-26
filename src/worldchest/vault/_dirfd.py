"""POSIX dir_fd and O_NOFOLLOW helpers for TOCTOU-resistant vault file access."""

from __future__ import annotations

import contextlib
import errno
import hashlib
import json
import os
import stat
import sys
from collections.abc import Mapping
from pathlib import Path

from worldchest.domain.models import UnsafeArchiveError, WorldChestError

DEFAULT_CHUNK_SIZE = 65_536

_O_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
_O_DIRECTORY = getattr(os, "O_DIRECTORY", 0)
_O_NONBLOCK = getattr(os, "O_NONBLOCK", 0)
_O_CLOEXEC = getattr(os, "O_CLOEXEC", 0)


def validate_entry_name(name: str, label: str = "entry name") -> str:
    """Reject empty, dot, dot-dot, slash, backslash, or NUL directory entry names."""
    if not name or name in (".", "..") or "/" in name or "\\" in name or "\x00" in name:
        raise UnsafeArchiveError(f"Invalid {label}: {name!r}")
    return name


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


def open_dir_fd(path: Path, *, create: bool = False) -> int:
    """Open a directory descriptor refusing a symlink target and enforcing mode 0700."""
    if path.is_symlink():
        raise UnsafeArchiveError(f"Refusing symlinked vault directory: {path}")
    if create:
        path.mkdir(parents=True, exist_ok=True, mode=0o700)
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


def open_vault_dir_fd(vault_dir: Path, *, create: bool = False) -> int:
    """Open the vault root directory fd refusing symlinks and enforcing mode 0700."""
    return open_dir_fd(vault_dir, create=create)


def open_subdir_fd(
    parent_fd: int,
    name: str,
    *,
    create: bool = False,
    display_path: str = "",
) -> int:
    """Open a child directory anchored to parent_fd with O_NOFOLLOW and mode 0700."""
    validate_entry_name(name, "directory name")
    label = display_path or name
    if create:
        with contextlib.suppress(FileExistsError):
            os.mkdir(name, 0o700, dir_fd=parent_fd)
    try:
        fd = os.open(
            name,
            os.O_RDONLY | _O_DIRECTORY | _O_NOFOLLOW | _O_CLOEXEC,
            dir_fd=parent_fd,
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


def ensure_not_symlink_at(dir_fd: int, name: str, *, display_path: str = "") -> bool:
    """Return True if entry exists and is not a symlink; raise UnsafeArchiveError if symlink."""
    validate_entry_name(name, "entry name")
    try:
        st = os.lstat(name, dir_fd=dir_fd)
    except FileNotFoundError:
        return False
    if stat.S_ISLNK(st.st_mode):
        raise UnsafeArchiveError(f"Refusing symlink inside vault: {display_path or name}")
    return True


def lstat_at(dir_fd: int, name: str) -> os.stat_result:
    """lstat an entry relative to dir_fd without following symlinks."""
    validate_entry_name(name, "entry name")
    return os.lstat(name, dir_fd=dir_fd)


def _open_regular_read_fd(dir_fd: int, filename: str, *, display_path: str = "") -> int:
    validate_entry_name(filename, "filename")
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


def read_regular_file_at(dir_fd: int, filename: str, *, display_path: str = "") -> bytes:
    """Read a regular file relative to dir_fd while rejecting symlinks and special files."""
    fd = _open_regular_read_fd(dir_fd, filename, display_path=display_path)
    with os.fdopen(fd, "rb") as handle:
        return handle.read()


def read_regular_file_stat_and_hashes_at(
    dir_fd: int,
    filename: str,
    *,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    display_path: str = "",
) -> tuple[int, str, str]:
    """Stream (size_bytes, sha256_hex, md5_hex) for a regular file relative to dir_fd."""
    fd = _open_regular_read_fd(dir_fd, filename, display_path=display_path)
    sha256 = hashlib.sha256()
    md5 = hashlib.md5(usedforsecurity=False)
    total = 0
    with os.fdopen(fd, "rb") as handle:
        while chunk := handle.read(chunk_size):
            total += len(chunk)
            sha256.update(chunk)
            md5.update(chunk)
    return total, sha256.hexdigest(), md5.hexdigest()


def _create_temp_fd(dir_fd: int, tmp_name: str) -> int:
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | _O_NOFOLLOW | _O_CLOEXEC
    return os.open(tmp_name, flags, 0o600, dir_fd=dir_fd)


def _fchmod_private_file(fd: int) -> None:
    if sys.platform != "win32":
        with contextlib.suppress(OSError):
            os.fchmod(fd, 0o600)


def atomic_write_bytes_at(
    dir_fd: int,
    filename: str,
    data: bytes,
    *,
    display_path: str = "",
) -> None:
    """Write bytes atomically relative to dir_fd refusing symlink targets."""
    validate_entry_name(filename, "filename")
    label = display_path or filename
    ensure_not_symlink_at(dir_fd, filename, display_path=label)
    tmp_name = f".{filename}.{os.urandom(6).hex()}.tmp"
    tmp_fd = _create_temp_fd(dir_fd, tmp_name)
    try:
        with os.fdopen(tmp_fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
            _fchmod_private_file(handle.fileno())
        ensure_not_symlink_at(dir_fd, filename, display_path=label)
        os.replace(tmp_name, filename, src_dir_fd=dir_fd, dst_dir_fd=dir_fd)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp_name, dir_fd=dir_fd)
        raise


def atomic_write_json_at(
    dir_fd: int,
    filename: str,
    payload: Mapping[str, object],
    *,
    display_path: str = "",
) -> None:
    """Serialize a mapping as UTF-8 JSON and persist it atomically relative to dir_fd."""
    encoded = (json.dumps(payload, indent=2) + "\n").encode("utf-8")
    atomic_write_bytes_at(dir_fd, filename, encoded, display_path=display_path)


def _blob_is_intact_at(shard_fd: int, content_hash: str, expected_size: int) -> bool:
    try:
        size, actual_sha256, _md5 = read_regular_file_stat_and_hashes_at(shard_fd, content_hash)
    except FileNotFoundError:
        return False
    return size == expected_size and actual_sha256 == content_hash


def store_blob_bytes_at(blobs_fd: int, content: bytes) -> tuple[int, str, str, bool]:
    """Store in-memory bytes as a sharded blob via dir_fd; return (size, sha256, md5, is_new)."""
    size = len(content)
    content_hash = hashlib.sha256(content).hexdigest()
    md5_digest = hashlib.md5(content, usedforsecurity=False).hexdigest()
    shard_fd = open_subdir_fd(blobs_fd, content_hash[:2], create=True)
    try:
        if ensure_not_symlink_at(shard_fd, content_hash) and _blob_is_intact_at(
            shard_fd, content_hash, size
        ):
            return size, content_hash, md5_digest, False
        atomic_write_bytes_at(shard_fd, content_hash, content)
        return size, content_hash, md5_digest, True
    finally:
        os.close(shard_fd)


def _stream_source_to_temp(
    src_path: Path,
    blobs_fd: int,
    tmp_name: str,
    *,
    chunk_size: int,
) -> tuple[int, str, str]:
    try:
        src_fd = os.open(src_path, os.O_RDONLY | _O_NOFOLLOW | _O_NONBLOCK | _O_CLOEXEC)
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise UnsafeArchiveError(f"Refusing symlinked source file: {src_path}") from exc
        raise
    if not stat.S_ISREG(os.fstat(src_fd).st_mode):
        os.close(src_fd)
        raise UnsafeArchiveError(f"Refusing non-regular source file: {src_path}")
    sha256 = hashlib.sha256()
    md5 = hashlib.md5(usedforsecurity=False)
    total = 0
    with os.fdopen(src_fd, "rb") as src_handle:
        tmp_fd = _create_temp_fd(blobs_fd, tmp_name)
        with os.fdopen(tmp_fd, "wb") as dst_handle:
            while chunk := src_handle.read(chunk_size):
                total += len(chunk)
                sha256.update(chunk)
                md5.update(chunk)
                dst_handle.write(chunk)
            dst_handle.flush()
            os.fsync(dst_handle.fileno())
            _fchmod_private_file(dst_handle.fileno())
    return total, sha256.hexdigest(), md5.hexdigest()


def store_blob_from_path_at(
    blobs_fd: int,
    src_path: Path,
    *,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
) -> tuple[int, str, str, bool]:
    """Stream src_path into a sharded blob in one pass; return (size, sha256, md5, is_new)."""
    tmp_name = f".ingest.{os.urandom(6).hex()}.tmp"
    moved = False
    try:
        total, content_hash, md5_digest = _stream_source_to_temp(
            src_path, blobs_fd, tmp_name, chunk_size=chunk_size
        )
        shard_fd = open_subdir_fd(blobs_fd, content_hash[:2], create=True)
        try:
            if ensure_not_symlink_at(shard_fd, content_hash) and _blob_is_intact_at(
                shard_fd, content_hash, total
            ):
                return total, content_hash, md5_digest, False
            os.replace(tmp_name, content_hash, src_dir_fd=blobs_fd, dst_dir_fd=shard_fd)
            moved = True
            return total, content_hash, md5_digest, True
        finally:
            os.close(shard_fd)
    finally:
        if not moved:
            with contextlib.suppress(OSError):
                os.unlink(tmp_name, dir_fd=blobs_fd)


def listdir_names_at(dir_fd: int) -> list[str]:
    """Return sorted directory entry names anchored to dir_fd."""
    return sorted(os.listdir(dir_fd))
