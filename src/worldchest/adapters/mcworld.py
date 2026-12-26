"""Import and export adapters for Minecraft Bedrock .mcworld ZIP archives."""

from __future__ import annotations

import contextlib
import errno
import hashlib
import os
import re
import stat
import struct
import sys
import tempfile
import zipfile
import zlib
from collections.abc import Mapping, Sequence
from io import BytesIO
from pathlib import Path

from worldchest.domain.filter import (
    classify_com_mojang_path,
    safe_world_cli_arg,
    validate_safe_relative_path,
)
from worldchest.domain.models import UnsafeArchiveError, WorldChestError
from worldchest.domain.nbt import extract_world_metadata

_DEFAULT_MAX_UNCOMPRESSED_BYTES = 512 * 1024 * 1024
_MAX_SINGLE_FILE_BYTES = 256 * 1024 * 1024
_MAX_COMPRESSION_RATIO = 100
_RATIO_CHECK_MIN_BYTES = 1 * 1024 * 1024
_MAX_ENTRIES = 10_000
_READ_CHUNK_BYTES = 64 * 1024
_UNIX_FILE_TYPE_MASK = 0o170000
_UNIX_SYMLINK_MODE = 0o120000
_UNIX_REGULAR_MODE = 0o100000
_UNIX_DIR_MODE = 0o040000
_UNICODE_PATH_EXTRA_ID = 0x7075
_DETERMINISTIC_ZIP_DATE = (1980, 1, 1, 0, 0, 0)
_WORLDS_PREFIX = "minecraftWorlds"
_UNSAFE_ID_CHARS_RE = re.compile(r"[^A-Za-z0-9=+\-_]")
_MACOS_ALIAS_NAMES = frozenset({"var", "tmp", "etc"})


def _is_macos_system_alias(path: Path) -> bool:
    if sys.platform != "darwin" or path.parent != Path("/") or path.name not in _MACOS_ALIAS_NAMES:
        return False
    return path.is_symlink() and os.readlink(path) == f"private/{path.name}"


def _check_no_symlink_ancestors(path: Path) -> None:
    for candidate in (path, *path.parents):
        if _is_macos_system_alias(candidate):
            continue
        if candidate.is_symlink():
            raise UnsafeArchiveError(f"Refusing symlink path or ancestor: {candidate}")


def _check_path_prefix_collisions(paths: Mapping[str, object] | Sequence[str]) -> None:
    file_set = set(paths)
    dir_prefixes: set[str] = set()
    for rel_path in file_set:
        parts = rel_path.split("/")
        for depth in range(1, len(parts)):
            prefix = "/".join(parts[:depth])
            if prefix in file_set:
                raise UnsafeArchiveError(
                    f"Archive path collision between file '{prefix}' and '{rel_path}'"
                )
            dir_prefixes.add(prefix)
    overlap = sorted(file_set & dir_prefixes)
    if overlap:
        raise UnsafeArchiveError(f"Archive path collision involving '{overlap[0]}'")


def _validate_zip_mode(info: zipfile.ZipInfo) -> None:
    file_type = (info.external_attr >> 16) & _UNIX_FILE_TYPE_MASK
    if file_type == _UNIX_SYMLINK_MODE:
        raise UnsafeArchiveError(
            f"Archive contains disallowed Unix symlink entry: {info.filename!r}"
        )
    if file_type not in (0, _UNIX_REGULAR_MODE, _UNIX_DIR_MODE):
        raise UnsafeArchiveError(
            f"Archive contains disallowed Unix special file entry: {info.filename!r}"
        )
    if file_type == _UNIX_DIR_MODE and not info.is_dir():
        raise UnsafeArchiveError(f"Archive contains slash-less directory entry: {info.filename!r}")


def _extra_has_nul_unicode_path(extra: bytes) -> bool:
    pos = 0
    while pos + 4 <= len(extra):
        header_id, data_size = struct.unpack_from("<HH", extra, pos)
        data_start = pos + 4
        data_end = data_start + data_size
        if data_end > len(extra):
            return True
        if (
            header_id == _UNICODE_PATH_EXTRA_ID
            and data_size >= 5
            and b"\x00" in extra[data_start + 5 : data_end]
        ):
            return True
        pos = data_end
    return False


def _validate_central_directory_entries(
    archive_bytes: bytes,
    start_dir: int,
) -> list[bytes]:
    cd_names: list[bytes] = []
    pos = start_dir
    while pos + 46 <= len(archive_bytes):
        if archive_bytes[pos : pos + 4] != b"PK\x01\x02":
            break
        fname_len, extra_len, comment_len = struct.unpack_from("<HHH", archive_bytes, pos + 28)
        name_start = pos + 46
        name_end = name_start + fname_len
        extra_end = name_end + extra_len
        if extra_end + comment_len > len(archive_bytes):
            raise UnsafeArchiveError("Archive central directory header is truncated")
        raw_name = archive_bytes[name_start:name_end]
        raw_extra = archive_bytes[name_end:extra_end]
        if b"\x00" in raw_name or _extra_has_nul_unicode_path(raw_extra):
            raise UnsafeArchiveError(
                "Archive contains disallowed NUL byte in entry filename or Unicode path field"
            )
        cd_names.append(raw_name)
        pos = extra_end + comment_len
    return cd_names


def _validate_local_file_headers(
    archive_bytes: bytes,
    infos: Sequence[zipfile.ZipInfo],
    cd_names: Sequence[bytes],
) -> None:
    for idx, info in enumerate(infos):
        offset = info.header_offset
        if offset + 30 > len(archive_bytes) or archive_bytes[offset : offset + 4] != b"PK\x03\x04":
            raise UnsafeArchiveError(f"Archive local header missing for entry: {info.filename!r}")
        fname_len, extra_len = struct.unpack_from("<HH", archive_bytes, offset + 26)
        name_start = offset + 30
        name_end = name_start + fname_len
        extra_end = name_end + extra_len
        if extra_end > len(archive_bytes):
            raise UnsafeArchiveError(f"Archive local header truncated for entry: {info.filename!r}")
        lfh_name = archive_bytes[name_start:name_end]
        lfh_extra = archive_bytes[name_end:extra_end]
        if b"\x00" in lfh_name or _extra_has_nul_unicode_path(lfh_extra):
            raise UnsafeArchiveError(
                "Archive contains disallowed NUL byte in local entry filename or Unicode field"
            )
        if idx < len(cd_names) and lfh_name != cd_names[idx]:
            raise UnsafeArchiveError(
                f"Archive local/central filename mismatch for entry: {info.filename!r}"
            )


def _check_compression_ratio(uncompressed: int, compressed: int, label: str) -> None:
    if uncompressed < _RATIO_CHECK_MIN_BYTES:
        return
    if compressed <= 0 or uncompressed > compressed * _MAX_COMPRESSION_RATIO:
        raise UnsafeArchiveError(
            f"{label} exceeds maximum compression ratio of {_MAX_COMPRESSION_RATIO}:1"
        )


def _read_zip_member(
    zf: zipfile.ZipFile,
    info: zipfile.ZipInfo,
    *,
    remaining_bytes: int,
    max_single_file_bytes: int,
) -> bytes:
    limit = min(remaining_bytes, max_single_file_bytes)
    chunks: list[bytes] = []
    read_total = 0
    try:
        with zf.open(info, mode="r") as stream:
            while True:
                chunk = stream.read(_READ_CHUNK_BYTES)
                if not chunk:
                    break
                read_total += len(chunk)
                if read_total > limit:
                    raise UnsafeArchiveError(
                        f"Archive member '{info.filename}' exceeds uncompressed size limit"
                    )
                chunks.append(chunk)
    except (zipfile.BadZipFile, EOFError, OSError, RuntimeError, zlib.error) as exc:
        raise UnsafeArchiveError(f"Failed to read archive member '{info.filename}': {exc}") from exc
    _check_compression_ratio(read_total, info.compress_size, f"Archive member '{info.filename}'")
    return b"".join(chunks)


def _extract_safe_zip_files(
    archive_bytes: bytes,
    *,
    max_uncompressed_bytes: int,
    max_single_file_bytes: int = _MAX_SINGLE_FILE_BYTES,
) -> dict[str, bytes]:
    if max_uncompressed_bytes <= 0 or max_single_file_bytes <= 0:
        raise UnsafeArchiveError(
            "max_uncompressed_bytes and max_single_file_bytes must be positive"
        )
    try:
        zf = zipfile.ZipFile(BytesIO(archive_bytes), mode="r")
    except (zipfile.BadZipFile, EOFError, OSError, ValueError) as exc:
        raise UnsafeArchiveError(f"Invalid .mcworld ZIP archive: {exc}") from exc

    with zf:
        cd_names = _validate_central_directory_entries(archive_bytes, zf.start_dir)
        infos = zf.infolist()
        if len(infos) > _MAX_ENTRIES:
            raise UnsafeArchiveError(
                f"Archive exceeds maximum entry limit ({len(infos)} > {_MAX_ENTRIES})"
            )
        _validate_local_file_headers(archive_bytes, infos, cd_names)

        extracted: dict[str, bytes] = {}
        remaining = max_uncompressed_bytes
        for info in infos:
            _validate_zip_mode(info)
            if info.is_dir():
                stripped = info.filename.rstrip("/\\")
                if stripped:
                    validate_safe_relative_path(stripped)
                continue
            safe_name = validate_safe_relative_path(info.filename)
            if safe_name in extracted:
                raise UnsafeArchiveError(f"Archive contains duplicate entry path: {safe_name!r}")
            payload = _read_zip_member(
                zf,
                info,
                remaining_bytes=remaining,
                max_single_file_bytes=max_single_file_bytes,
            )
            remaining -= len(payload)
            extracted[safe_name] = payload
        _check_compression_ratio(max_uncompressed_bytes - remaining, len(archive_bytes), "Archive")
        _check_path_prefix_collisions(extracted)
        return extracted


def _detect_world_root(files: Mapping[str, bytes]) -> tuple[str, str | None]:
    level_dat_paths = [path for path in files if path == "level.dat" or path.endswith("/level.dat")]
    if not level_dat_paths:
        raise UnsafeArchiveError("Archive does not contain a level.dat file")
    if len(level_dat_paths) > 1:
        raise UnsafeArchiveError(
            f"Archive contains multiple level.dat roots: {sorted(level_dat_paths)}"
        )
    level_dat_path = level_dat_paths[0]
    if level_dat_path == "level.dat":
        return "", None
    parts = level_dat_path.split("/")
    if len(parts) != 2:
        raise UnsafeArchiveError(
            f"Archive has unsupported nested level.dat path: {level_dat_path!r}"
        )
    world_dir_name = parts[0]
    prefix = f"{world_dir_name}/"
    stray = [path for path in files if not path.startswith(prefix)]
    if stray:
        raise UnsafeArchiveError(
            f"Archive contains files outside single world root '{world_dir_name}': {stray[0]!r}"
        )
    return prefix, world_dir_name


def _resolve_world_id(
    world_id: str | None,
    world_dir_name: str | None,
    archive_bytes: bytes,
) -> str:
    if world_id is not None:
        return safe_world_cli_arg(world_id).removeprefix("./")
    if world_dir_name is not None:
        sanitized = _UNSAFE_ID_CHARS_RE.sub("_", world_dir_name).strip("_")
        if sanitized and sanitized not in {".", ".."}:
            return safe_world_cli_arg(sanitized).removeprefix("./")
    return hashlib.sha256(archive_bytes).hexdigest()[:12]


def import_mcworld_bytes(
    archive_bytes: bytes,
    *,
    world_id: str | None = None,
    max_uncompressed_bytes: int = _DEFAULT_MAX_UNCOMPRESSED_BYTES,
    max_single_file_bytes: int = _MAX_SINGLE_FILE_BYTES,
) -> dict[str, bytes]:
    """Validate and import a .mcworld ZIP payload into com.mojang-relative world files."""
    extracted = _extract_safe_zip_files(
        archive_bytes,
        max_uncompressed_bytes=max_uncompressed_bytes,
        max_single_file_bytes=max_single_file_bytes,
    )
    root_prefix, world_dir_name = _detect_world_root(extracted)
    resolved_world_id = _resolve_world_id(world_id, world_dir_name, archive_bytes)

    inner_files: dict[str, bytes] = {}
    for path, payload in sorted(extracted.items()):
        inner_path = path.removeprefix(root_prefix)
        mojang_path = f"{_WORLDS_PREFIX}/{resolved_world_id}/{inner_path}"
        if classify_com_mojang_path(mojang_path, include_media=False).included:
            inner_files[inner_path] = payload

    extract_world_metadata(resolved_world_id, inner_files)
    return {
        f"{_WORLDS_PREFIX}/{resolved_world_id}/{inner_path}": payload
        for inner_path, payload in inner_files.items()
    }


def _open_regular_archive_fd(archive_path: Path) -> int:
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        return os.open(archive_path, flags)
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise UnsafeArchiveError(
                f"Refusing to read symlinked .mcworld file: {archive_path}"
            ) from exc
        if exc.errno == errno.ENOENT:
            raise UnsafeArchiveError(f".mcworld archive file not found: {archive_path}") from exc
        raise UnsafeArchiveError(f"Failed to read .mcworld file '{archive_path}': {exc}") from exc


def _read_regular_file_bounded(archive_path: Path, max_archive_bytes: int) -> bytes:
    fd = _open_regular_archive_fd(archive_path)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise UnsafeArchiveError(f".mcworld archive path is not a regular file: {archive_path}")
        if st.st_size > max_archive_bytes:
            raise UnsafeArchiveError(
                f".mcworld archive exceeds maximum file size ({st.st_size} > {max_archive_bytes})"
            )
        chunks: list[bytes] = []
        read_total = 0
        with os.fdopen(fd, "rb") as handle:
            fd = -1
            while True:
                chunk = handle.read(_READ_CHUNK_BYTES)
                if not chunk:
                    break
                read_total += len(chunk)
                if read_total > max_archive_bytes:
                    raise UnsafeArchiveError(
                        f".mcworld archive exceeds maximum file size ({max_archive_bytes})"
                    )
                chunks.append(chunk)
        return b"".join(chunks)
    except OSError as exc:
        raise UnsafeArchiveError(f"Failed to read .mcworld file '{archive_path}': {exc}") from exc
    finally:
        if fd >= 0:
            os.close(fd)


def read_mcworld_archive(
    archive_path: Path,
    *,
    world_id: str | None = None,
    max_archive_bytes: int = _DEFAULT_MAX_UNCOMPRESSED_BYTES,
) -> dict[str, bytes]:
    """Read a .mcworld file safely (O_NOFOLLOW, regular-file, bounded) and import it."""
    if max_archive_bytes <= 0:
        raise UnsafeArchiveError("max_archive_bytes must be positive")
    if archive_path.is_symlink():
        raise UnsafeArchiveError(f"Refusing to read symlinked .mcworld file: {archive_path}")
    archive_bytes = _read_regular_file_bounded(archive_path, max_archive_bytes)
    return import_mcworld_bytes(archive_bytes, world_id=world_id)


def _mkdir_private_new_parents(target_dir: Path) -> None:
    _check_no_symlink_ancestors(target_dir)
    missing: list[Path] = []
    cur = target_dir
    while not cur.exists():
        missing.append(cur)
        parent = cur.parent
        if parent == cur:
            break
        cur = parent
    for directory in reversed(missing):
        directory.mkdir(mode=0o700)
        try:
            os.chmod(directory, 0o700)
        except OSError as exc:
            if os.name == "posix" and (directory.stat().st_mode & 0o077) != 0:
                raise WorldChestError(
                    f"Failed to set private permissions (0700) on export directory "
                    f"{directory}: {exc}"
                ) from exc


def _collect_world_export_entries(
    snapshot_files: Mapping[str, bytes],
    safe_id: str,
) -> dict[str, bytes]:
    prefix = f"{_WORLDS_PREFIX}/{safe_id}/"
    world_entries: dict[str, bytes] = {}
    for rel_path, payload in snapshot_files.items():
        normalized = validate_safe_relative_path(rel_path)
        if not normalized.startswith(prefix):
            continue
        if not classify_com_mojang_path(normalized, include_media=False).included:
            continue
        inner_path = validate_safe_relative_path(normalized.removeprefix(prefix))
        if inner_path in world_entries:
            raise UnsafeArchiveError(f"Duplicate normalized export path: {inner_path!r}")
        world_entries[inner_path] = payload
    if not world_entries:
        raise WorldChestError(f"No files found for world '{safe_id}' in snapshot")
    if "level.dat" not in world_entries:
        raise WorldChestError(f"World '{safe_id}' is missing required level.dat")
    _check_path_prefix_collisions(world_entries)
    return world_entries


def export_world_to_mcworld(
    snapshot_files: Mapping[str, bytes],
    world_id: str,
    output_path: Path,
) -> Path:
    """Export one world from snapshot files into a deterministic .mcworld archive atomically."""
    _check_no_symlink_ancestors(output_path)
    if output_path.is_dir():
        raise UnsafeArchiveError(f"Export output path is a directory: {output_path}")
    safe_id = safe_world_cli_arg(world_id).removeprefix("./")
    world_entries = _collect_world_export_entries(snapshot_files, safe_id)

    _mkdir_private_new_parents(output_path.parent)
    fd, tmp_name = tempfile.mkstemp(
        dir=output_path.parent,
        prefix=".worldchest-",
        suffix=".tmp",
    )
    tmp_path = Path(tmp_name)
    try:
        os.close(fd)
        with zipfile.ZipFile(tmp_path, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
            for inner_path in sorted(world_entries):
                info = zipfile.ZipInfo(filename=inner_path, date_time=_DETERMINISTIC_ZIP_DATE)
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o100644 << 16
                zf.writestr(info, world_entries[inner_path])
        if output_path.is_symlink():
            raise UnsafeArchiveError(f"Refusing to replace symlink export path: {output_path}")
        os.replace(tmp_path, output_path)
    except BaseException:
        with contextlib.suppress(OSError):
            tmp_path.unlink()
        raise
    return output_path
