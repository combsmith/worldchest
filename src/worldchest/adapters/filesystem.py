"""Local filesystem adapter for scanning and restoring com.mojang directories."""

from __future__ import annotations

import contextlib
import errno
import os
import re
import shutil
import stat
import sys
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from worldchest.domain.compatibility import UnreadableWorldDir, is_blank_world_title
from worldchest.domain.filter import (
    classify_com_mojang_path,
    summarize_skipped_paths,
    validate_safe_relative_path,
)
from worldchest.domain.models import (
    DeviceAccessError,
    UnsafeArchiveError,
    WorldChestError,
    WorldMetadata,
)
from worldchest.domain.nbt import extract_world_metadata, parse_bedrock_level_dat

_TIMESTAMP_TAG_RE = re.compile(r"^[A-Za-z0-9._\-]{1,64}$")
_WORLDS_DIR_NAME = "minecraftWorlds"
_WORLDS_PREFIX = f"{_WORLDS_DIR_NAME}/"
_MACOS_ALIAS_NAMES = frozenset({"var", "tmp", "etc"})
_MAX_LEVEL_DAT_BYTES = 16 * 1024 * 1024 + 8
_MAX_LEVELNAME_BYTES = 64 * 1024


def _raise_walk_error(exc: OSError) -> None:
    raise DeviceAccessError(f"Failed walking directory: {exc}") from exc


def _validate_timestamp_tag(timestamp_tag: str) -> str:
    if not _TIMESTAMP_TAG_RE.match(timestamp_tag):
        raise UnsafeArchiveError(f"Invalid timestamp tag: {timestamp_tag!r}")
    return timestamp_tag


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


def _check_relative_components_no_symlink(target: Path, base_dir: Path) -> None:
    try:
        rel = target.relative_to(base_dir)
    except ValueError as exc:
        raise UnsafeArchiveError(f"Refusing to write outside target root: {target}") from exc
    current = base_dir
    if current.is_symlink():
        raise UnsafeArchiveError(f"Refusing symlinked directory: {current}")
    for part in rel.parts:
        current = current / part
        if current.is_symlink():
            raise UnsafeArchiveError(f"Refusing symlink component inside target: {current}")


def _chmod_private_checked(directory: Path) -> None:
    try:
        os.chmod(directory, 0o700)
    except OSError as exc:
        if os.name == "posix" and (directory.stat().st_mode & 0o077) != 0:
            raise WorldChestError(
                f"Failed to set private permissions (0700) on directory {directory}: {exc}"
            ) from exc


def _ensure_private_dir_chain(target_dir: Path, base_dir: Path) -> None:
    _check_relative_components_no_symlink(target_dir, base_dir)
    rel = target_dir.relative_to(base_dir)
    current = base_dir
    for part in rel.parts:
        current = current / part
        if not current.exists():
            current.mkdir(mode=0o700)
        _chmod_private_checked(current)


def _open_regular_nofollow(path: Path) -> int:
    try:
        st = os.lstat(path)
    except OSError as exc:
        raise DeviceAccessError(f"Failed to inspect file '{path}': {exc}") from exc
    if stat.S_ISLNK(st.st_mode):
        raise UnsafeArchiveError(f"Refusing symlink file: {path}")
    if not stat.S_ISREG(st.st_mode):
        raise UnsafeArchiveError(f"Refusing non-regular file (FIFO/device/socket): {path}")

    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(path, flags)
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise UnsafeArchiveError(f"Refusing symlink file: {path}") from exc
        raise DeviceAccessError(f"Failed to read file '{path}': {exc}") from exc
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        os.close(fd)
        raise UnsafeArchiveError(f"Refusing non-regular file (FIFO/device/socket): {path}")
    return fd


def _read_regular_file_nofollow(path: Path, *, max_bytes: int | None = None) -> bytes:
    fd = _open_regular_nofollow(path)
    try:
        if max_bytes is not None and os.fstat(fd).st_size > max_bytes:
            raise UnsafeArchiveError(
                f"File '{path}' exceeds maximum allowed size of {max_bytes} bytes"
            )
        with os.fdopen(fd, "rb") as handle:
            fd = -1
            if max_bytes is None:
                return handle.read()
            data = handle.read(max_bytes + 1)
            if len(data) > max_bytes:
                raise UnsafeArchiveError(
                    f"File '{path}' exceeds maximum allowed size of {max_bytes} bytes"
                )
            return data
    except OSError as exc:
        raise DeviceAccessError(f"Failed to read file '{path}': {exc}") from exc
    finally:
        if fd >= 0:
            os.close(fd)


def _check_symlink(entry_path: Path, resolved_root: Path) -> bool:
    if not entry_path.is_symlink():
        return False
    target = entry_path.resolve(strict=False)
    if not target.is_relative_to(resolved_root):
        raise UnsafeArchiveError(f"Refusing symlink escaping root directory: {entry_path}")
    return True


def _check_path_prefix_collisions(paths: Mapping[str, object] | Sequence[str]) -> None:
    file_set = set(paths)
    dir_prefixes: set[str] = set()
    for rel_path in file_set:
        parts = rel_path.split("/")
        for depth in range(1, len(parts)):
            prefix = "/".join(parts[:depth])
            if prefix in file_set:
                raise UnsafeArchiveError(f"Path collision between file '{prefix}' and '{rel_path}'")
            dir_prefixes.add(prefix)
    overlap = sorted(file_set & dir_prefixes)
    if overlap:
        raise UnsafeArchiveError(f"Path collision involving '{overlap[0]}'")


def _write_file_atomic(
    dest: Path,
    data: bytes | Path,
    base_resolved: Path,
    *,
    base_dir: Path | None = None,
) -> None:
    anchor = base_dir if base_dir is not None else base_resolved
    _check_relative_components_no_symlink(dest, anchor)
    if not dest.resolve(strict=False).is_relative_to(base_resolved):
        raise UnsafeArchiveError(f"Refusing to write outside target root: {dest}")
    _ensure_private_dir_chain(dest.parent, anchor)

    fd, tmp_name = tempfile.mkstemp(dir=dest.parent, prefix=".worldchest-", suffix=".tmp")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            if isinstance(data, Path):
                src_fd = _open_regular_nofollow(data)
                with os.fdopen(src_fd, "rb") as src_handle:
                    shutil.copyfileobj(src_handle, handle)
            else:
                handle.write(data)
        if dest.is_symlink():
            raise UnsafeArchiveError(f"Refusing to replace symlink target: {dest}")
        os.replace(tmp_path, dest)
    except BaseException:
        with contextlib.suppress(OSError):
            tmp_path.unlink()
        raise


def _collect_validated_world_ids(files: Mapping[str, bytes]) -> tuple[dict[str, bytes], set[str]]:
    validated: dict[str, bytes] = {}
    world_ids: set[str] = set()
    world_level_dats: set[str] = set()
    for rel_path, payload in sorted(files.items()):
        safe_rel = validate_safe_relative_path(rel_path)
        if safe_rel.startswith(_WORLDS_PREFIX) and len(safe_rel.split("/")) < 3:
            raise UnsafeArchiveError(f"Invalid world file path: {safe_rel!r}")
        if not classify_com_mojang_path(safe_rel, include_media=True).included:
            raise UnsafeArchiveError(
                f"Disallowed restore path per Include/Skip rules: {safe_rel!r}"
            )
        if safe_rel in validated:
            raise UnsafeArchiveError(f"Duplicate normalized restore path: {safe_rel!r}")
        validated[safe_rel] = payload
        if safe_rel.startswith(_WORLDS_PREFIX):
            parts = safe_rel.split("/")
            world_id = parts[1]
            world_ids.add(world_id)
            if len(parts) == 3 and parts[2] == "level.dat":
                world_level_dats.add(world_id)

    if not world_ids:
        raise WorldChestError("Restore payload contains no minecraftWorlds entries")
    missing_level = sorted(world_ids - world_level_dats)
    if missing_level:
        raise WorldChestError(
            f"Restore payload missing level.dat for world(s): {', '.join(missing_level)}"
        )
    _check_path_prefix_collisions(validated)
    return validated, world_ids


def _copy_unselected_world_tree(
    entry: Path,
    dest_world_dir: Path,
    tmp_stage: Path,
    tmp_stage_resolved: Path,
) -> None:
    _ensure_private_dir_chain(dest_world_dir, tmp_stage)
    for dirpath, dirnames, filenames in os.walk(
        entry, followlinks=False, onerror=_raise_walk_error
    ):
        current = Path(dirpath)
        rel_dir = current.relative_to(entry)
        _ensure_private_dir_chain(dest_world_dir / rel_dir, tmp_stage)
        for dirname in sorted(dirnames):
            child_dir = current / dirname
            if child_dir.is_symlink():
                raise UnsafeArchiveError(f"Refusing symlink inside unselected world: {child_dir}")
        for filename in sorted(filenames):
            source_file = current / filename
            dest_file = dest_world_dir / rel_dir / filename
            _write_file_atomic(
                dest_file,
                source_file,
                tmp_stage_resolved,
                base_dir=tmp_stage,
            )


def _stage_unselected_worlds(
    existing_worlds_dir: Path,
    tmp_worlds_dir: Path,
    selected_world_ids: set[str],
    tmp_stage: Path,
    tmp_stage_resolved: Path,
) -> set[str]:
    if not existing_worlds_dir.exists():
        return set()
    if existing_worlds_dir.is_symlink():
        raise UnsafeArchiveError(f"Refusing symlinked worlds directory: {existing_worlds_dir}")
    preserved_ids: set[str] = set()
    for entry in sorted(existing_worlds_dir.iterdir()):
        if entry.name in selected_world_ids:
            continue
        if entry.is_symlink():
            raise UnsafeArchiveError(f"Refusing symlinked unselected world directory: {entry}")
        if not entry.is_dir():
            continue
        _copy_unselected_world_tree(
            entry,
            tmp_worlds_dir / entry.name,
            tmp_stage,
            tmp_stage_resolved,
        )
        preserved_ids.add(entry.name)
    return preserved_ids


def _verify_restored_worlds(
    worlds_root: Path,
    world_ids: set[str],
    preserved_ids: set[str],
) -> None:
    for world_id in sorted(world_ids):
        level_path = worlds_root / world_id / "level.dat"
        if not level_path.is_file():
            raise DeviceAccessError(
                f"Restore verification failed: missing {level_path} after write"
            )
    for world_id in sorted(preserved_ids):
        if not (worlds_root / world_id).is_dir():
            raise DeviceAccessError(
                f"Restore verification failed: missing preserved world {world_id}"
            )


def _preflight_promotion_targets(
    base_dir: Path,
    tmp_stage: Path,
    *,
    is_direct_worlds_dir: bool,
    staged_backup_path: Path,
    timestamp_tag: str,
) -> dict[str, Path]:
    if is_direct_worlds_dir:
        return {}
    if staged_backup_path.exists():
        raise DeviceAccessError(f"Staged backup directory already exists: {staged_backup_path}")
    media_backups: dict[str, Path] = {}
    for entry in sorted(tmp_stage.iterdir()):
        dest_sub = base_dir / entry.name
        if dest_sub.is_symlink():
            raise UnsafeArchiveError(f"Refusing symlinked restore subdirectory: {dest_sub}")
        if dest_sub.exists() and not dest_sub.is_dir():
            raise DeviceAccessError(f"Restore target subdirectory is not a directory: {dest_sub}")
        if entry.name != _WORLDS_DIR_NAME and dest_sub.exists() and any(dest_sub.iterdir()):
            media_backup = (
                base_dir.parent / f"{base_dir.name}_{entry.name}_pre_worldchest_{timestamp_tag}"
            )
            if media_backup.exists():
                raise DeviceAccessError(f"Staged backup directory already exists: {media_backup}")
            media_backups[entry.name] = media_backup
    return media_backups


def _promote_staged_restore(
    base_dir: Path,
    tmp_stage: Path,
    *,
    is_direct_worlds_dir: bool,
    staged_backup_path: Path,
    timestamp_tag: str,
) -> str | None:
    media_backups = _preflight_promotion_targets(
        base_dir,
        tmp_stage,
        is_direct_worlds_dir=is_direct_worlds_dir,
        staged_backup_path=staged_backup_path,
        timestamp_tag=timestamp_tag,
    )
    if is_direct_worlds_dir:
        had_existing = base_dir.exists() and any(base_dir.iterdir())
        if had_existing:
            shutil.move(str(base_dir), str(staged_backup_path))
        elif base_dir.exists():
            base_dir.rmdir()
        shutil.move(str(tmp_stage / _WORLDS_DIR_NAME), str(base_dir))
        return str(staged_backup_path) if had_existing else None

    staged_used: str | None = None
    for entry in sorted(tmp_stage.iterdir()):
        dest_sub = base_dir / entry.name
        if dest_sub.exists() and any(dest_sub.iterdir()):
            if entry.name == _WORLDS_DIR_NAME:
                shutil.move(str(dest_sub), str(staged_backup_path))
                staged_used = str(staged_backup_path)
            else:
                shutil.move(str(dest_sub), str(media_backups[entry.name]))
        elif dest_sub.exists():
            dest_sub.rmdir()
        shutil.move(str(entry), str(dest_sub))
    return staged_used


@dataclass(frozen=True)
class _MojangInspection:
    kept_files: dict[str, Path]
    seen_world_dirs: frozenset[str]
    world_stats: dict[str, tuple[int, int, int]]
    skipped_by_category: dict[str, dict[str, object]]


def _lstat_regular_size(path: Path) -> int:
    try:
        st = os.lstat(path)
    except OSError as exc:
        raise DeviceAccessError(f"Failed to inspect file '{path}': {exc}") from exc
    if stat.S_ISLNK(st.st_mode):
        raise UnsafeArchiveError(f"Refusing symlink file: {path}")
    if not stat.S_ISREG(st.st_mode):
        raise UnsafeArchiveError(f"Refusing non-regular file (FIFO/device/socket): {path}")
    return int(st.st_size)


def _lstat_skipped_size(path: Path) -> int:
    """Size of a skipped entry; special files are skipped unread and count as 0 bytes."""
    try:
        st = os.lstat(path)
    except OSError as exc:
        raise DeviceAccessError(f"Failed to inspect file '{path}': {exc}") from exc
    return int(st.st_size) if stat.S_ISREG(st.st_mode) else 0


def _record_world_file(
    world_stats: dict[str, tuple[int, int, int]],
    seen_world_dirs: set[str],
    safe_rel: str,
    size_bytes: int,
) -> None:
    if not safe_rel.startswith(_WORLDS_PREFIX):
        return
    remainder = safe_rel.removeprefix(_WORLDS_PREFIX)
    world_id, sep, inner_path = remainder.partition("/")
    if not sep or not inner_path:
        return
    seen_world_dirs.add(world_id)
    total_bytes, file_count, ldb_count = world_stats.get(world_id, (0, 0, 0))
    is_ldb = 1 if inner_path.lower().endswith(".ldb") else 0
    world_stats[world_id] = (total_bytes + size_bytes, file_count + 1, ldb_count + is_ldb)


def _inspect_mojang_tree(root: Path, *, include_media: bool) -> _MojangInspection:
    base_dir, is_direct_worlds_dir = FilesystemWorldAdapter.resolve_com_mojang_root(root)
    resolved_root = base_dir.resolve()
    worlds_dir = base_dir if is_direct_worlds_dir else base_dir / _WORLDS_DIR_NAME
    kept_files: dict[str, Path] = {}
    skipped_entries: list[tuple[str, int]] = []
    seen_world_dirs: set[str] = set()
    world_stats: dict[str, tuple[int, int, int]] = {}

    for dirpath, dirnames, filenames in os.walk(
        base_dir, followlinks=False, onerror=_raise_walk_error
    ):
        current = Path(dirpath)
        safe_dirs = [
            dirname
            for dirname in sorted(dirnames)
            if not _check_symlink(current / dirname, resolved_root)
        ]
        dirnames[:] = safe_dirs
        if current == worlds_dir:
            seen_world_dirs.update(safe_dirs)

        for filename in sorted(filenames):
            file_path = current / filename
            if _check_symlink(file_path, resolved_root):
                continue
            rel_posix = file_path.relative_to(base_dir).as_posix()
            mojang_rel = f"{_WORLDS_PREFIX}{rel_posix}" if is_direct_worlds_dir else rel_posix
            safe_rel = validate_safe_relative_path(mojang_rel)
            if not classify_com_mojang_path(safe_rel, include_media=include_media).included:
                skipped_entries.append((safe_rel, _lstat_skipped_size(file_path)))
                continue
            size_bytes = _lstat_regular_size(file_path)
            kept_files[safe_rel] = file_path
            _record_world_file(world_stats, seen_world_dirs, safe_rel, size_bytes)

    return _MojangInspection(
        kept_files=dict(sorted(kept_files.items())),
        seen_world_dirs=frozenset(seen_world_dirs),
        world_stats=world_stats,
        skipped_by_category=summarize_skipped_paths(skipped_entries, include_media=include_media),
    )


def _group_world_paths(kept_files: Mapping[str, Path]) -> dict[str, dict[str, Path]]:
    grouped: dict[str, dict[str, Path]] = {}
    for rel_path, file_path in kept_files.items():
        if not rel_path.startswith(_WORLDS_PREFIX):
            continue
        remainder = rel_path.removeprefix(_WORLDS_PREFIX)
        world_id, sep, inner_path = remainder.partition("/")
        if sep and inner_path:
            grouped.setdefault(world_id, {})[inner_path] = file_path
    return grouped


def _missing_level_unreadable(inspection: _MojangInspection) -> list[UnreadableWorldDir]:
    unreadable: list[UnreadableWorldDir] = []
    for world_id in sorted(inspection.seen_world_dirs):
        level_rel = f"{_WORLDS_PREFIX}{world_id}/level.dat"
        if level_rel in inspection.kept_files:
            continue
        total_bytes = inspection.world_stats.get(world_id, (0, 0, 0))[0]
        unreadable.append(
            UnreadableWorldDir(
                world_id=world_id,
                reason="missing_level_dat",
                detail="Missing level.dat",
                total_bytes=total_bytes,
            )
        )
    return unreadable


def _read_world_or_unreadable(
    world_id: str,
    world_paths: Mapping[str, Path],
    stats: tuple[int, int, int],
) -> tuple[WorldMetadata, bool] | UnreadableWorldDir:
    total_bytes, file_count, ldb_file_count = stats
    level_path = world_paths.get("level.dat")
    if level_path is None:
        return UnreadableWorldDir(
            world_id=world_id,
            reason="missing_level_dat",
            detail="Missing level.dat",
            total_bytes=total_bytes,
        )
    try:
        level_bytes = _read_regular_file_nofollow(level_path, max_bytes=_MAX_LEVEL_DAT_BYTES)
        header_files: dict[str, bytes] = {"level.dat": level_bytes}
        fallback_path = world_paths.get("levelname.txt")
        if fallback_path is not None:
            header_files["levelname.txt"] = _read_regular_file_nofollow(
                fallback_path, max_bytes=_MAX_LEVELNAME_BYTES
            )
        parsed = parse_bedrock_level_dat(level_bytes)
        metadata = extract_world_metadata(world_id, header_files)
    except (WorldChestError, ValueError, OSError) as exc:
        return UnreadableWorldDir(
            world_id=world_id,
            reason="corrupt_level_dat",
            detail=str(exc),
            total_bytes=total_bytes,
        )
    return (
        replace(
            metadata,
            total_bytes=total_bytes,
            file_count=file_count,
            ldb_file_count=ldb_file_count,
        ),
        is_blank_world_title(parsed, header_files.get("levelname.txt")),
    )


def _normalize_root_path(root: Path) -> Path:
    abs_root = Path(os.path.abspath(str(root)))
    _check_no_symlink_ancestors(abs_root)
    return abs_root


class FilesystemWorldAdapter:
    """Adapter for reading and restoring Bedrock worlds in local com.mojang folders."""

    @staticmethod
    def resolve_com_mojang_root(root: Path) -> tuple[Path, bool]:
        """Accept either a com.mojang directory or a minecraftWorlds directory directly."""
        if root.is_symlink():
            raise UnsafeArchiveError(f"Refusing symlinked root directory: {root}")
        abs_root = _normalize_root_path(root)
        if not abs_root.exists() or not abs_root.is_dir():
            raise DeviceAccessError(f"Directory does not exist or is not a folder: {root}")
        worlds_sub = abs_root / _WORLDS_DIR_NAME
        if worlds_sub.is_symlink():
            raise UnsafeArchiveError(f"Refusing symlinked minecraftWorlds directory: {worlds_sub}")
        if worlds_sub.is_dir():
            return abs_root, False
        if abs_root.name == _WORLDS_DIR_NAME:
            return abs_root, True
        return abs_root, False

    @staticmethod
    def scan_com_mojang_dir(
        root: Path,
        *,
        include_media: bool = False,
    ) -> dict[str, bytes]:
        """Walk root safely, apply Include/Skip filtering, and return kept file bytes."""
        base_dir, is_direct_worlds_dir = FilesystemWorldAdapter.resolve_com_mojang_root(root)
        resolved_root = base_dir.resolve()
        collected: dict[str, bytes] = {}

        for dirpath, dirnames, filenames in os.walk(
            base_dir, followlinks=False, onerror=_raise_walk_error
        ):
            current = Path(dirpath)
            safe_dirs: list[str] = []
            for dirname in sorted(dirnames):
                if not _check_symlink(current / dirname, resolved_root):
                    safe_dirs.append(dirname)
            dirnames[:] = safe_dirs

            for filename in sorted(filenames):
                file_path = current / filename
                if _check_symlink(file_path, resolved_root):
                    continue
                rel_posix = file_path.relative_to(base_dir).as_posix()
                mojang_rel = f"{_WORLDS_PREFIX}{rel_posix}" if is_direct_worlds_dir else rel_posix
                safe_rel = validate_safe_relative_path(mojang_rel)
                if not classify_com_mojang_path(safe_rel, include_media=include_media).included:
                    continue
                collected[safe_rel] = _read_regular_file_nofollow(file_path)

        return dict(sorted(collected.items()))

    @staticmethod
    def inspect_com_mojang_dir(
        root: Path,
        *,
        include_media: bool = False,
    ) -> tuple[dict[str, Path], list[UnreadableWorldDir], dict[str, dict[str, object]]]:
        """Walk root via lstat only, returning kept paths, missing-header dirs, and skip stats."""
        inspection = _inspect_mojang_tree(root, include_media=include_media)
        return (
            inspection.kept_files,
            _missing_level_unreadable(inspection),
            inspection.skipped_by_category,
        )

    @staticmethod
    def inspect_worlds_with_blanks_in_dir(
        root: Path,
    ) -> tuple[
        list[WorldMetadata],
        list[UnreadableWorldDir],
        dict[str, dict[str, object]],
        set[str],
    ]:
        """Inspect worlds reading only bounded headers, flagging blank titles in one pass."""
        inspection = _inspect_mojang_tree(root, include_media=False)
        grouped = _group_world_paths(inspection.kept_files)
        worlds: list[WorldMetadata] = []
        unreadable: list[UnreadableWorldDir] = []
        blank_ids: set[str] = set()
        for world_id in sorted(inspection.seen_world_dirs):
            outcome = _read_world_or_unreadable(
                world_id,
                grouped.get(world_id, {}),
                inspection.world_stats.get(world_id, (0, 0, 0)),
            )
            if isinstance(outcome, UnreadableWorldDir):
                unreadable.append(outcome)
            else:
                metadata, is_blank = outcome
                worlds.append(metadata)
                if is_blank:
                    blank_ids.add(world_id)
        return worlds, unreadable, inspection.skipped_by_category, blank_ids

    @staticmethod
    def inspect_worlds_in_dir(
        root: Path,
    ) -> tuple[list[WorldMetadata], list[UnreadableWorldDir], dict[str, dict[str, object]]]:
        """Inspect worlds reading only level.dat/levelname.txt and sizing all files via lstat."""
        worlds, unreadable, skipped, _blank_ids = (
            FilesystemWorldAdapter.inspect_worlds_with_blanks_in_dir(root)
        )
        return worlds, unreadable, skipped

    @staticmethod
    def list_worlds_in_dir(root: Path) -> list[WorldMetadata]:
        """Scan root and return sorted WorldMetadata records for all discovered worlds."""
        scanned = FilesystemWorldAdapter.scan_com_mojang_dir(root, include_media=False)
        grouped: dict[str, dict[str, bytes]] = {}
        for rel_path, payload in scanned.items():
            if not rel_path.startswith(_WORLDS_PREFIX):
                continue
            remainder = rel_path.removeprefix(_WORLDS_PREFIX)
            world_id, sep, inner_path = remainder.partition("/")
            if not sep or not inner_path:
                continue
            grouped.setdefault(world_id, {})[inner_path] = payload
        return [extract_world_metadata(world_id, grouped[world_id]) for world_id in sorted(grouped)]

    @staticmethod
    def restore_to_com_mojang_dir(
        root: Path,
        files: Mapping[str, bytes],
        *,
        timestamp_tag: str,
        preserve_unselected: bool = False,
    ) -> str | None:
        """Stage and verify restored worlds before atomically swapping out existing data."""
        valid_tag = _validate_timestamp_tag(timestamp_tag)
        if root.is_symlink():
            raise UnsafeArchiveError(f"Refusing symlinked restore target: {root}")
        abs_root = _normalize_root_path(root)
        if abs_root.exists() and not abs_root.is_dir():
            raise DeviceAccessError(f"Restore target is not a directory: {root}")
        _ensure_private_dir_chain(abs_root, abs_root.parent)
        base_dir, is_direct_worlds_dir = FilesystemWorldAdapter.resolve_com_mojang_root(abs_root)
        validated, world_ids = _collect_validated_world_ids(files)

        if is_direct_worlds_dir:
            non_world = [p for p in validated if not p.startswith(_WORLDS_PREFIX)]
            if non_world:
                raise UnsafeArchiveError(
                    f"Direct minecraftWorlds target cannot accept non-world path: {non_world[0]!r}"
                )

        staged_backup_path = base_dir.parent / f"{base_dir.name}_pre_worldchest_{valid_tag}"
        if staged_backup_path.exists():
            raise DeviceAccessError(f"Staged backup directory already exists: {staged_backup_path}")

        tmp_stage = Path(tempfile.mkdtemp(dir=base_dir.parent, prefix=".worldchest-stage-"))
        try:
            _chmod_private_checked(tmp_stage)
            tmp_stage_resolved = tmp_stage.resolve()
            for safe_rel, payload in validated.items():
                _write_file_atomic(
                    tmp_stage / safe_rel,
                    payload,
                    tmp_stage_resolved,
                    base_dir=tmp_stage,
                )

            tmp_worlds_dir = tmp_stage / _WORLDS_DIR_NAME
            existing_worlds_dir = base_dir if is_direct_worlds_dir else base_dir / _WORLDS_DIR_NAME
            preserved_ids: set[str] = set()
            if preserve_unselected:
                preserved_ids = _stage_unselected_worlds(
                    existing_worlds_dir,
                    tmp_worlds_dir,
                    world_ids,
                    tmp_stage,
                    tmp_stage_resolved,
                )

            _verify_restored_worlds(tmp_worlds_dir, world_ids, preserved_ids)
            return _promote_staged_restore(
                base_dir,
                tmp_stage,
                is_direct_worlds_dir=is_direct_worlds_dir,
                staged_backup_path=staged_backup_path,
                timestamp_tag=valid_tag,
            )
        finally:
            if tmp_stage.exists():
                shutil.rmtree(tmp_stage, ignore_errors=True)
