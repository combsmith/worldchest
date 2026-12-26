"""Import and export adapters for Minecraft Bedrock .mcworld ZIP archives."""

from __future__ import annotations

import contextlib
import hashlib
import os
import re
import struct
import tempfile
import zipfile
import zlib
from collections.abc import Mapping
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
_MAX_ENTRIES = 10_000
_READ_CHUNK_BYTES = 64 * 1024
_UNIX_FILE_TYPE_MASK = 0o170000
_UNIX_SYMLINK_MODE = 0o120000
_WORLDS_PREFIX = "minecraftWorlds"
_UNSAFE_ID_CHARS_RE = re.compile(r"[^A-Za-z0-9=+\-_]")


def _is_unix_symlink(info: zipfile.ZipInfo) -> bool:
    mode = (info.external_attr >> 16) & _UNIX_FILE_TYPE_MASK
    return mode == _UNIX_SYMLINK_MODE


def _read_zip_member(
    zf: zipfile.ZipFile,
    info: zipfile.ZipInfo,
    *,
    remaining_bytes: int,
) -> bytes:
    chunks: list[bytes] = []
    read_total = 0
    try:
        with zf.open(info, mode="r") as stream:
            while True:
                chunk = stream.read(_READ_CHUNK_BYTES)
                if not chunk:
                    break
                read_total += len(chunk)
                if read_total > remaining_bytes:
                    raise UnsafeArchiveError(
                        f"Archive member '{info.filename}' exceeds uncompressed size limit"
                    )
                chunks.append(chunk)
    except (zipfile.BadZipFile, EOFError, OSError, RuntimeError, zlib.error) as exc:
        raise UnsafeArchiveError(f"Failed to read archive member '{info.filename}': {exc}") from exc
    return b"".join(chunks)


def _has_nul_in_zip_filenames(archive_bytes: bytes, start_dir: int) -> bool:
    pos = start_dir
    while pos + 46 <= len(archive_bytes):
        if archive_bytes[pos : pos + 4] != b"PK\x01\x02":
            break
        fname_len, extra_len, comment_len = struct.unpack_from("<HHH", archive_bytes, pos + 28)
        name_start = pos + 46
        name_end = name_start + fname_len
        if name_end > len(archive_bytes):
            break
        if b"\x00" in archive_bytes[name_start:name_end]:
            return True
        pos = name_end + extra_len + comment_len
    return False


def _extract_safe_zip_files(
    archive_bytes: bytes,
    *,
    max_uncompressed_bytes: int,
) -> dict[str, bytes]:
    if max_uncompressed_bytes <= 0:
        raise UnsafeArchiveError("max_uncompressed_bytes must be positive")
    try:
        zf = zipfile.ZipFile(BytesIO(archive_bytes), mode="r")
    except (zipfile.BadZipFile, EOFError, OSError, ValueError) as exc:
        raise UnsafeArchiveError(f"Invalid .mcworld ZIP archive: {exc}") from exc

    with zf:
        if _has_nul_in_zip_filenames(archive_bytes, zf.start_dir):
            raise UnsafeArchiveError("Archive contains disallowed NUL byte in entry filename")
        infos = zf.infolist()
        if len(infos) > _MAX_ENTRIES:
            raise UnsafeArchiveError(
                f"Archive exceeds maximum entry limit ({len(infos)} > {_MAX_ENTRIES})"
            )

        extracted: dict[str, bytes] = {}
        remaining = max_uncompressed_bytes
        for info in infos:
            if _is_unix_symlink(info):
                raise UnsafeArchiveError(
                    f"Archive contains disallowed Unix symlink entry: {info.filename!r}"
                )
            if info.is_dir():
                stripped = info.filename.rstrip("/\\")
                if stripped:
                    validate_safe_relative_path(stripped)
                continue
            safe_name = validate_safe_relative_path(info.filename)
            if safe_name in extracted:
                raise UnsafeArchiveError(f"Archive contains duplicate entry path: {safe_name!r}")
            payload = _read_zip_member(zf, info, remaining_bytes=remaining)
            remaining -= len(payload)
            extracted[safe_name] = payload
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
) -> dict[str, bytes]:
    """Validate and import a .mcworld ZIP payload into com.mojang-relative world files."""
    extracted = _extract_safe_zip_files(
        archive_bytes,
        max_uncompressed_bytes=max_uncompressed_bytes,
    )
    root_prefix, world_dir_name = _detect_world_root(extracted)
    resolved_world_id = _resolve_world_id(world_id, world_dir_name, archive_bytes)

    inner_files: dict[str, bytes] = {}
    for path, payload in sorted(extracted.items()):
        inner_path = path.removeprefix(root_prefix)
        mojang_path = f"{_WORLDS_PREFIX}/{resolved_world_id}/{inner_path}"
        decision = classify_com_mojang_path(mojang_path, include_media=False)
        if decision.included:
            inner_files[inner_path] = payload

    extract_world_metadata(resolved_world_id, inner_files)
    return {
        f"{_WORLDS_PREFIX}/{resolved_world_id}/{inner_path}": payload
        for inner_path, payload in inner_files.items()
    }


def read_mcworld_archive(
    archive_path: Path,
    *,
    world_id: str | None = None,
) -> dict[str, bytes]:
    """Read a .mcworld file safely (rejecting symlinks/directories) and import it."""
    if archive_path.is_symlink():
        raise UnsafeArchiveError(f"Refusing to read symlinked .mcworld file: {archive_path}")
    if not archive_path.exists() or not archive_path.is_file():
        raise UnsafeArchiveError(f".mcworld archive file not found: {archive_path}")
    try:
        archive_bytes = archive_path.read_bytes()
    except OSError as exc:
        raise UnsafeArchiveError(f"Failed to read .mcworld file '{archive_path}': {exc}") from exc
    return import_mcworld_bytes(archive_bytes, world_id=world_id)


def _collect_world_export_entries(
    snapshot_files: Mapping[str, bytes],
    safe_id: str,
) -> dict[str, bytes]:
    prefix = f"{_WORLDS_PREFIX}/{safe_id}/"
    world_entries: dict[str, bytes] = {}
    for rel_path, payload in snapshot_files.items():
        normalized = validate_safe_relative_path(rel_path)
        if normalized.startswith(prefix):
            inner_path = validate_safe_relative_path(normalized.removeprefix(prefix))
            if inner_path in world_entries:
                raise UnsafeArchiveError(f"Duplicate normalized export path: {inner_path!r}")
            world_entries[inner_path] = payload
    if not world_entries:
        raise WorldChestError(f"No files found for world '{safe_id}' in snapshot")
    if "level.dat" not in world_entries:
        raise WorldChestError(f"World '{safe_id}' is missing required level.dat")
    return world_entries


def export_world_to_mcworld(
    snapshot_files: Mapping[str, bytes],
    world_id: str,
    output_path: Path,
) -> Path:
    """Export one world from snapshot files into a ZIP_DEFLATED .mcworld archive atomically."""
    if output_path.is_symlink() or output_path.parent.is_symlink():
        raise UnsafeArchiveError(f"Refusing symlink export path or parent: {output_path}")
    if output_path.is_dir():
        raise UnsafeArchiveError(f"Export output path is a directory: {output_path}")
    safe_id = safe_world_cli_arg(world_id).removeprefix("./")
    world_entries = _collect_world_export_entries(snapshot_files, safe_id)

    existing_ancestor = output_path.parent
    while not existing_ancestor.exists() and existing_ancestor != existing_ancestor.parent:
        existing_ancestor = existing_ancestor.parent
    if existing_ancestor != output_path.parent and existing_ancestor.is_symlink():
        raise UnsafeArchiveError(f"Refusing symlinked export ancestor: {existing_ancestor}")
    output_path.parent.mkdir(parents=True, exist_ok=True)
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
                zf.writestr(inner_path, world_entries[inner_path])
        if output_path.is_symlink():
            raise UnsafeArchiveError(f"Refusing to replace symlink export path: {output_path}")
        os.replace(tmp_path, output_path)
    except BaseException:
        with contextlib.suppress(OSError):
            tmp_path.unlink()
        raise
    return output_path
