"""Local filesystem adapter for scanning and restoring com.mojang directories."""

from __future__ import annotations

import contextlib
import os
import re
import shutil
import tempfile
from collections.abc import Mapping
from pathlib import Path

from worldchest.domain.filter import classify_com_mojang_path, validate_safe_relative_path
from worldchest.domain.models import (
    DeviceAccessError,
    UnsafeArchiveError,
    WorldChestError,
    WorldMetadata,
)
from worldchest.domain.nbt import extract_world_metadata

_TIMESTAMP_TAG_RE = re.compile(r"^[A-Za-z0-9._\-]{1,64}$")
_WORLDS_DIR_NAME = "minecraftWorlds"
_WORLDS_PREFIX = f"{_WORLDS_DIR_NAME}/"


def _validate_timestamp_tag(timestamp_tag: str) -> str:
    if not _TIMESTAMP_TAG_RE.match(timestamp_tag):
        raise UnsafeArchiveError(f"Invalid timestamp tag: {timestamp_tag!r}")
    return timestamp_tag


def _check_symlink(entry_path: Path, resolved_root: Path) -> bool:
    if not entry_path.is_symlink():
        return False
    target = entry_path.resolve(strict=False)
    if not target.is_relative_to(resolved_root):
        raise UnsafeArchiveError(f"Refusing symlink escaping root directory: {entry_path}")
    return True


def _nearest_existing(path: Path) -> Path:
    current = path
    while not current.exists() and current != current.parent:
        current = current.parent
    return current


def _write_file_atomic(dest: Path, data: bytes | Path, base_resolved: Path) -> None:
    parent = dest.parent
    if dest.is_symlink() or parent.is_symlink():
        raise UnsafeArchiveError(f"Refusing symlink target or parent: {dest}")
    if not _nearest_existing(parent).resolve(strict=False).is_relative_to(base_resolved):
        raise UnsafeArchiveError(f"Refusing to write outside target root: {dest}")
    parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with contextlib.suppress(OSError):
        os.chmod(parent, 0o700)
    if not dest.resolve(strict=False).is_relative_to(base_resolved):
        raise UnsafeArchiveError(f"Refusing to write outside target root: {dest}")

    fd, tmp_name = tempfile.mkstemp(dir=parent, prefix=".worldchest-", suffix=".tmp")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            if isinstance(data, Path):
                with data.open("rb") as source:
                    shutil.copyfileobj(source, handle)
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
        if safe_rel in validated:
            raise UnsafeArchiveError(f"Duplicate normalized restore path: {safe_rel!r}")
        validated[safe_rel] = payload
        if safe_rel.startswith(_WORLDS_PREFIX):
            parts = safe_rel.split("/")
            if len(parts) < 3:
                raise UnsafeArchiveError(f"Invalid world file path: {safe_rel!r}")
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
    return validated, world_ids


def _has_existing_worlds(target_dir: Path) -> bool:
    if os.path.islink(target_dir):
        raise UnsafeArchiveError(f"Refusing symlinked worlds directory: {target_dir}")
    return target_dir.is_dir() and any(target_dir.iterdir())


def _promote_staged_tree(
    target_dir: Path,
    new_tree: Path,
    *,
    had_existing: bool,
    staged_path: Path,
) -> None:
    """Rotate the current worlds tree aside and promote the fully built replacement."""
    if had_existing:
        shutil.move(str(target_dir), str(staged_path))
    elif target_dir.is_dir():
        target_dir.rmdir()
    try:
        os.replace(new_tree, target_dir)
    except BaseException:
        if had_existing and not target_dir.exists():
            with contextlib.suppress(OSError):
                shutil.move(str(staged_path), str(target_dir))
        raise


def _copy_world_tree(entry: Path, dest_root: Path, base_resolved: Path) -> None:
    def _walk_error(exc: OSError) -> None:
        raise DeviceAccessError(f"Failed to read directory '{exc.filename}': {exc}") from exc

    for dirpath, dirnames, filenames in os.walk(entry, followlinks=False, onerror=_walk_error):
        current = Path(dirpath)
        for child in sorted(dirnames) + sorted(filenames):
            if (current / child).is_symlink():
                raise UnsafeArchiveError(f"Refusing symlink inside world: {current / child}")
        for filename in sorted(filenames):
            source_file = current / filename
            dest_file = dest_root / entry.name / source_file.relative_to(entry)
            try:
                _write_file_atomic(dest_file, source_file, base_resolved)
            except OSError as exc:
                raise DeviceAccessError(f"Failed to preserve file '{source_file}': {exc}") from exc


def _restore_unselected_worlds(
    source_root: Path,
    dest_root: Path,
    selected_world_ids: set[str],
    base_resolved: Path,
) -> set[str]:
    preserved_ids: set[str] = set()
    for entry in sorted(source_root.iterdir()):
        if entry.name in selected_world_ids:
            continue
        if entry.is_symlink():
            raise UnsafeArchiveError(f"Refusing symlinked world directory: {entry}")
        if not entry.is_dir():
            continue
        _copy_world_tree(entry, dest_root, base_resolved)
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


def _build_and_promote(
    worlds_root: Path,
    validated: Mapping[str, bytes],
    world_ids: set[str],
    *,
    had_existing: bool,
    staged_path: Path,
    preserve_unselected: bool,
) -> set[str]:
    """Build and verify the full replacement tree in a sibling dir, then promote it."""
    worlds_root.parent.mkdir(parents=True, exist_ok=True)
    new_tree = Path(tempfile.mkdtemp(dir=worlds_root.parent, prefix=".worldchest-restore-"))
    try:
        new_resolved = new_tree.resolve()
        for safe_rel, payload in validated.items():
            if safe_rel.startswith(_WORLDS_PREFIX):
                _write_file_atomic(
                    new_tree / safe_rel.removeprefix(_WORLDS_PREFIX), payload, new_resolved
                )
        preserved_ids: set[str] = set()
        if preserve_unselected and had_existing:
            preserved_ids = _restore_unselected_worlds(
                worlds_root, new_tree, world_ids, new_resolved
            )
        _verify_restored_worlds(new_tree, world_ids, preserved_ids)
        _promote_staged_tree(
            worlds_root, new_tree, had_existing=had_existing, staged_path=staged_path
        )
    except BaseException:
        shutil.rmtree(new_tree, ignore_errors=True)
        raise
    return preserved_ids


class FilesystemWorldAdapter:
    """Adapter for reading and restoring Bedrock worlds in local com.mojang folders."""

    @staticmethod
    def resolve_com_mojang_root(root: Path) -> tuple[Path, bool]:
        """Accept either a com.mojang directory or a minecraftWorlds directory directly."""
        if root.is_symlink():
            raise UnsafeArchiveError(f"Refusing symlinked root directory: {root}")
        if not root.exists() or not root.is_dir():
            raise DeviceAccessError(f"Directory does not exist or is not a folder: {root}")
        if (root / _WORLDS_DIR_NAME).is_dir():
            return root, False
        if root.name == _WORLDS_DIR_NAME:
            return root, True
        return root, False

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

        def _walk_error(exc: OSError) -> None:
            raise DeviceAccessError(f"Failed to read directory '{exc.filename}': {exc}") from exc

        for dirpath, dirnames, filenames in os.walk(
            base_dir, followlinks=False, onerror=_walk_error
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
                try:
                    collected[safe_rel] = file_path.read_bytes()
                except OSError as exc:
                    raise DeviceAccessError(f"Failed to read file '{file_path}': {exc}") from exc

        return dict(sorted(collected.items()))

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
        """Non-destructively stage existing worlds aside and write restored files atomically."""
        valid_tag = _validate_timestamp_tag(timestamp_tag)
        if root.is_symlink():
            raise UnsafeArchiveError(f"Refusing symlinked restore target: {root}")
        if root.exists() and not root.is_dir():
            raise DeviceAccessError(f"Restore target is not a directory: {root}")
        root.mkdir(parents=True, exist_ok=True)
        base_dir, is_direct_worlds_dir = FilesystemWorldAdapter.resolve_com_mojang_root(root)
        validated, world_ids = _collect_validated_world_ids(files)

        if is_direct_worlds_dir:
            non_world = [p for p in validated if not p.startswith(_WORLDS_PREFIX)]
            if non_world:
                raise UnsafeArchiveError(
                    f"Direct minecraftWorlds target cannot accept non-world path: {non_world[0]!r}"
                )

        worlds_root = base_dir if is_direct_worlds_dir else base_dir / _WORLDS_DIR_NAME
        base_resolved = base_dir.resolve()
        had_existing = _has_existing_worlds(worlds_root)
        staged_path = base_dir.parent / f"{base_dir.name}_pre_worldchest_{valid_tag}"
        if had_existing and staged_path.exists():
            raise DeviceAccessError(f"Staged backup directory already exists: {staged_path}")

        # Non-world files (packs, etc.) live outside the worlds tree being promoted.
        if not is_direct_worlds_dir:
            for safe_rel, payload in validated.items():
                if not safe_rel.startswith(_WORLDS_PREFIX):
                    _write_file_atomic(base_dir / safe_rel, payload, base_resolved)

        preserved_ids = _build_and_promote(
            worlds_root,
            validated,
            world_ids,
            had_existing=had_existing,
            staged_path=staged_path,
            preserve_unselected=preserve_unselected,
        )
        _verify_restored_worlds(worlds_root, world_ids, preserved_ids)
        return str(staged_path) if had_existing else None
