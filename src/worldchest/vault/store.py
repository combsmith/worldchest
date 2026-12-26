"""Content-addressed local vault storage for snapshots, integrity checks, and receipts."""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import stat
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

from worldchest.domain.compatibility import is_blank_world_title
from worldchest.domain.filter import classify_com_mojang_path, validate_safe_relative_path
from worldchest.domain.models import (
    BedrockVersion,
    IntegrityMismatchError,
    RestoreReceipt,
    SnapshotFileEntry,
    SnapshotManifest,
    SnapshotNotFoundError,
    UnsafeArchiveError,
    WorldChestError,
    WorldMetadata,
)
from worldchest.domain.nbt import extract_world_metadata, parse_bedrock_level_dat
from worldchest.vault import _dirfd
from worldchest.vault.consent import ParentConsentManager, utc_now_iso

_SHA256_RE = re.compile(r"[0-9a-f]{64}")
_SHARD_RE = re.compile(r"[0-9a-f]{2}")
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{2,80}$")
_WORLD_PREFIX = "minecraftWorlds/"
_META_FILENAMES = frozenset({"level.dat", "levelname.txt"})
_MAX_LEVEL_DAT_BYTES = 16 * 1024 * 1024 + 8
_MAX_LEVELNAME_BYTES = 64 * 1024


def _validate_identifier(identifier: str, kind: str) -> str:
    """Validate snapshot and receipt identifiers against path traversal and drive prefixes."""
    if _ID_RE.fullmatch(identifier) is None or ".." in identifier:
        raise UnsafeArchiveError(f"Invalid {kind}: {identifier!r}")
    return identifier


def _generate_unique_id(prefix: str, dir_fd: _dirfd.DirHandle) -> str:
    """Generate a unique sortable ID verified not to collide inside dir_fd."""
    timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    while True:
        candidate = f"{prefix}-{timestamp}-{secrets.token_hex(4)}"
        try:
            _dirfd.lstat_at(dir_fd, f"{candidate}.json")
        except FileNotFoundError:
            return candidate


def _split_world_path(rel_path: str) -> tuple[str, str] | None:
    """Return (world_id, inner_path) for minecraftWorlds/<id>/<inner>, else None."""
    parts = rel_path.split("/", 2)
    if len(parts) < 3 or parts[0].lower() != "minecraftworlds":
        return None
    return parts[1], parts[2]


def _is_immutable_ldb(rel_path: str) -> bool:
    """Return True for LevelDB immutable table (.ldb) files inside a world db/ folder."""
    lowered = rel_path.lower()
    return lowered.endswith(".ldb") and "/db/" in lowered


def _parse_json_object(raw_bytes: bytes, path: Path, description: str) -> dict[str, object]:
    """Decode a UTF-8 JSON object from raw bytes, raising WorldChestError on malformed data."""
    try:
        raw: object = json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise WorldChestError(f"Corrupt {description} at {path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise WorldChestError(f"Corrupt {description} at {path}: expected a JSON object.")
    return raw


def _partition_kept_paths[T](
    files: Mapping[str, T], *, include_media: bool
) -> tuple[dict[str, dict[str, T]], dict[str, T]]:
    world_inner_files: dict[str, dict[str, T]] = {}
    media_files: dict[str, T] = {}
    for raw_path, value in files.items():
        safe_path = validate_safe_relative_path(raw_path)
        decision = classify_com_mojang_path(safe_path, include_media=include_media)
        if not decision.included:
            continue
        split = _split_world_path(safe_path)
        if split is None:
            if safe_path in media_files:
                raise UnsafeArchiveError(f"Colliding normalized path: {safe_path!r}")
            media_files[safe_path] = value
        else:
            world_id, inner_path = split
            world_map = world_inner_files.setdefault(world_id, {})
            if inner_path in world_map:
                raise UnsafeArchiveError(f"Colliding normalized path: {safe_path!r}")
            world_map[inner_path] = value
    return world_inner_files, media_files


def _select_world_ids(
    world_inner_files: Mapping[str, Mapping[str, object]],
    world_ids: Sequence[str] | None,
) -> list[str]:
    valid_world_ids = sorted(
        world_id for world_id, inner in world_inner_files.items() if "level.dat" in inner
    )
    if world_ids is not None:
        if not world_ids:
            raise ValueError("world_ids must not be empty when specified")
        requested = list(dict.fromkeys(world_ids))
        valid_set = set(valid_world_ids)
        missing = [wid for wid in requested if wid not in valid_set]
        if missing:
            raise WorldChestError(f"Unknown or invalid world ID(s): {', '.join(missing)}")
        return sorted(requested)
    if not valid_world_ids:
        raise WorldChestError("No valid Minecraft worlds (missing level.dat) found to snapshot.")
    return valid_world_ids


def _read_blob_by_hash_at(blobs_fd: _dirfd.DirHandle, content_hash: str) -> bytes:
    shard_fd = _dirfd.open_subdir_fd(blobs_fd, content_hash[:2])
    try:
        return _dirfd.read_regular_file_at(shard_fd, content_hash)
    finally:
        _dirfd.close_dir_handle(shard_fd)


def _read_bounded_blob_entry_at(
    blobs_fd: _dirfd.DirHandle, entry: SnapshotFileEntry, max_bytes: int
) -> bytes | None:
    if _SHA256_RE.fullmatch(entry.content_hash) is None or entry.size_bytes > max_bytes:
        return None
    shard_fd = _dirfd.open_subdir_fd(blobs_fd, entry.content_hash[:2])
    try:
        return _dirfd.read_bounded_regular_file_at(
            shard_fd,
            entry.content_hash,
            max_bytes=max_bytes,
            display_path=f"{entry.content_hash[:2]}/{entry.content_hash}",
        )
    finally:
        _dirfd.close_dir_handle(shard_fd)


def _is_manifest_world_blank(
    blobs_fd: _dirfd.DirHandle, meta_entries: Mapping[str, SnapshotFileEntry]
) -> bool:
    level_entry = meta_entries.get("level.dat")
    if level_entry is None:
        return False
    try:
        level_bytes = _read_bounded_blob_entry_at(blobs_fd, level_entry, _MAX_LEVEL_DAT_BYTES)
        if level_bytes is None:
            return False
        name_entry = meta_entries.get("levelname.txt")
        levelname_bytes = (
            _read_bounded_blob_entry_at(blobs_fd, name_entry, _MAX_LEVELNAME_BYTES)
            if name_entry is not None
            else None
        )
        if name_entry is not None and levelname_bytes is None:
            return False
    except OSError:
        return False
    try:
        parsed = parse_bedrock_level_dat(level_bytes)
    except (WorldChestError, ValueError):
        return False
    return is_blank_world_title(parsed, levelname_bytes)


def _verify_oversized_blob_entry_at(blobs_fd: _dirfd.DirHandle, entry: SnapshotFileEntry) -> None:
    try:
        shard_fd = _dirfd.open_subdir_fd(blobs_fd, entry.content_hash[:2])
        try:
            disk_size = _dirfd.stat_regular_file_size_at(
                shard_fd,
                entry.content_hash,
                display_path=f"{entry.content_hash[:2]}/{entry.content_hash}",
            )
        finally:
            _dirfd.close_dir_handle(shard_fd)
    except OSError as exc:
        raise IntegrityMismatchError(
            f"Stored metadata blob for {entry.relative_path!r} could not be read: {exc}"
        ) from exc
    if disk_size != entry.size_bytes:
        raise IntegrityMismatchError(
            f"Stored metadata blob for {entry.relative_path!r} size mismatch "
            f"(expected {entry.size_bytes}, got {disk_size})"
        )


def _is_manifest_level_dat_corrupt(
    blobs_fd: _dirfd.DirHandle, meta_entries: Mapping[str, SnapshotFileEntry]
) -> bool:
    level_entry = meta_entries.get("level.dat")
    if level_entry is None:
        return False
    if level_entry.size_bytes > _MAX_LEVEL_DAT_BYTES:
        _verify_oversized_blob_entry_at(blobs_fd, level_entry)
        return True
    try:
        level_bytes = _read_bounded_blob_entry_at(blobs_fd, level_entry, _MAX_LEVEL_DAT_BYTES)
    except OSError as exc:
        raise IntegrityMismatchError(
            f"Stored metadata blob for {level_entry.relative_path!r} could not be read: {exc}"
        ) from exc
    if (
        level_bytes is None
        or len(level_bytes) != level_entry.size_bytes
        or hashlib.sha256(level_bytes).hexdigest() != level_entry.content_hash
    ):
        raise IntegrityMismatchError(
            f"Stored metadata blob for {level_entry.relative_path!r} failed size/hash verification"
        )
    try:
        parse_bedrock_level_dat(level_bytes)
    except (WorldChestError, ValueError):
        return True
    return False


def _compare_blob_hashes(
    entry: SnapshotFileEntry,
    stats: tuple[int, str, str],
) -> list[str]:
    size, actual_sha256, actual_md5 = stats
    errors: list[str] = []
    if size != entry.size_bytes:
        errors.append(
            f"{entry.relative_path}: size mismatch (expected {entry.size_bytes}, got {size})"
        )
    if actual_sha256 != entry.content_hash:
        errors.append(
            f"{entry.relative_path}: sha256 mismatch "
            f"(expected {entry.content_hash}, got {actual_sha256})"
        )
    if actual_md5 != entry.md5_digest:
        errors.append(
            f"{entry.relative_path}: md5 mismatch (expected {entry.md5_digest}, got {actual_md5})"
        )
    return errors


def _validate_manifest_binding(
    safe_id: str, manifest: SnapshotManifest | None
) -> SnapshotManifest | None:
    if manifest is not None and manifest.snapshot_id != safe_id:
        raise WorldChestError(
            f"Manifest snapshot_id {manifest.snapshot_id!r} does not match requested {safe_id!r}"
        )
    return manifest


def _is_valid_blob_entry(shard_name: str, entry_name: str, entry_st: os.stat_result) -> bool:
    return (
        stat.S_ISREG(entry_st.st_mode)
        and _SHA256_RE.fullmatch(entry_name) is not None
        and entry_name.startswith(shard_name)
    )


def _lstat_or_none(handle: _dirfd.DirHandle, name: str) -> os.stat_result | None:
    try:
        return _dirfd.lstat_at(handle, name)
    except FileNotFoundError:
        return None


def _classify_blob_stat(shard_name: str, entry_name: str, entry_st: os.stat_result) -> str | None:
    if stat.S_ISLNK(entry_st.st_mode):
        return f"{shard_name}/{entry_name} (symlink)"
    if entry_name.startswith("."):
        return "skip"
    if not _is_valid_blob_entry(shard_name, entry_name, entry_st):
        return f"{shard_name}/{entry_name}"
    return None


def _read_blob_stats_cached(
    blobs_fd: _dirfd.DirHandle | None,
    content_hash: str,
    display_path: str,
    cache: dict[str, tuple[int, str, str] | str],
) -> tuple[int, str, str] | str:
    cached = cache.get(content_hash)
    if cached is not None:
        return cached
    if blobs_fd is None:
        result: tuple[int, str, str] | str = f"missing blob {content_hash}"
        cache[content_hash] = result
        return result
    try:
        shard_fd = _dirfd.open_subdir_fd(blobs_fd, content_hash[:2])
        try:
            result = _dirfd.read_regular_file_stat_and_hashes_at(
                shard_fd, content_hash, display_path=display_path
            )
        finally:
            _dirfd.close_dir_handle(shard_fd)
    except FileNotFoundError:
        result = f"missing blob {content_hash}"
    except UnsafeArchiveError as exc:
        result = str(exc)
    cache[content_hash] = result
    return result


class VaultStore:
    """Content-addressed local vault storing deduplicated snapshots and restore receipts."""

    def __init__(self, vault_dir: Path) -> None:
        self.vault_dir = vault_dir
        self.consent = ParentConsentManager(vault_dir)
        self._blobs_dir = vault_dir / "blobs"
        self._snapshots_dir = vault_dir / "snapshots"
        self._receipts_dir = vault_dir / "receipts"

    def blob_path(self, content_hash: str) -> Path:
        """Return the sharded blob path for a validated lowercase hex SHA-256 digest."""
        if _SHA256_RE.fullmatch(content_hash) is None:
            raise UnsafeArchiveError(f"Invalid SHA-256 content hash: {content_hash!r}")
        return self._blobs_dir / content_hash[:2] / content_hash

    def _ensure_no_symlink_escape(self, path: Path) -> None:
        if self.vault_dir.is_symlink():
            raise UnsafeArchiveError(f"Refusing symlinked vault directory: {self.vault_dir}")
        for vault_subdir in (self._blobs_dir, self._snapshots_dir, self._receipts_dir):
            if path.is_relative_to(vault_subdir) and vault_subdir.is_symlink():
                raise UnsafeArchiveError(f"Refusing symlinked vault subdirectory: {vault_subdir}")
        if path.parent.is_symlink() or path.is_symlink():
            raise UnsafeArchiveError(f"Refusing symlink inside vault: {path}")
        vault_resolved = self.vault_dir.resolve(strict=False)
        if not path.resolve(strict=False).is_relative_to(vault_resolved):
            raise UnsafeArchiveError(f"Vault path escapes vault root: {path}")

    def _check_subdir_symlink(self, subdir: Path) -> None:
        if self.vault_dir.is_symlink() or subdir.is_symlink():
            raise UnsafeArchiveError(f"Refusing symlinked vault directory: {subdir}")

    def create_snapshot(
        self,
        files: Mapping[str, bytes],
        *,
        source_kind: str,
        source_label: str,
        source_game_version: BedrockVersion | None = None,
        note: str = "",
        include_media: bool = False,
        world_ids: Sequence[str] | None = None,
    ) -> SnapshotManifest:
        """Validate, filter, deduplicate, and persist a point-in-time world snapshot."""
        self.consent.require_consent()
        self.consent.initialize()

        world_inner_files, media_files = _partition_kept_paths(files, include_media=include_media)
        valid_world_ids = _select_world_ids(world_inner_files, world_ids)
        worlds = tuple(
            extract_world_metadata(world_id, world_inner_files[world_id])
            for world_id in valid_world_ids
        )
        snapshot_files: dict[str, bytes] = dict(media_files)
        for world_id in valid_world_ids:
            for inner_path, content in world_inner_files[world_id].items():
                snapshot_files[f"{_WORLD_PREFIX}{world_id}/{inner_path}"] = content

        vault_fd = _dirfd.open_vault_dir_fd(self.vault_dir, create=True)
        try:
            blobs_fd = _dirfd.open_subdir_fd(
                vault_fd, "blobs", create=True, display_path=str(self._blobs_dir)
            )
            try:
                entries, newly_stored, deduplicated = self._store_blobs_at(blobs_fd, snapshot_files)
                snaps_fd = _dirfd.open_subdir_fd(
                    vault_fd, "snapshots", create=True, display_path=str(self._snapshots_dir)
                )
                try:
                    return self._write_snapshot_manifest(
                        snaps_fd,
                        source_kind=source_kind,
                        source_label=source_label,
                        source_game_version=source_game_version,
                        note=note,
                        worlds=worlds,
                        entries=entries,
                        newly_stored_bytes=newly_stored,
                        deduplicated_bytes=deduplicated,
                    )
                finally:
                    _dirfd.close_dir_handle(snaps_fd)
            finally:
                _dirfd.close_dir_handle(blobs_fd)
        finally:
            _dirfd.close_dir_handle(vault_fd)

    def create_snapshot_from_paths(
        self,
        files: Mapping[str, Path],
        *,
        source_kind: str,
        source_label: str,
        source_game_version: BedrockVersion | None = None,
        note: str = "",
        include_media: bool = False,
        world_ids: Sequence[str] | None = None,
    ) -> SnapshotManifest:
        """Stream source files from disk into a deduplicated snapshot without loading blobs."""
        self.consent.require_consent()
        self.consent.initialize()

        world_inner_paths, media_paths = _partition_kept_paths(files, include_media=include_media)
        valid_world_ids = _select_world_ids(world_inner_paths, world_ids)
        snapshot_paths: dict[str, Path] = dict(media_paths)
        for world_id in valid_world_ids:
            for inner_path, src_path in world_inner_paths[world_id].items():
                snapshot_paths[f"{_WORLD_PREFIX}{world_id}/{inner_path}"] = src_path

        vault_fd = _dirfd.open_vault_dir_fd(self.vault_dir, create=True)
        try:
            blobs_fd = _dirfd.open_subdir_fd(
                vault_fd, "blobs", create=True, display_path=str(self._blobs_dir)
            )
            try:
                entries, newly_stored, deduplicated = self._store_blob_paths_at(
                    blobs_fd, snapshot_paths
                )
                worlds = self._extract_streamed_worlds(blobs_fd, valid_world_ids, entries)
                snaps_fd = _dirfd.open_subdir_fd(
                    vault_fd, "snapshots", create=True, display_path=str(self._snapshots_dir)
                )
                try:
                    return self._write_snapshot_manifest(
                        snaps_fd,
                        source_kind=source_kind,
                        source_label=source_label,
                        source_game_version=source_game_version,
                        note=note,
                        worlds=worlds,
                        entries=entries,
                        newly_stored_bytes=newly_stored,
                        deduplicated_bytes=deduplicated,
                    )
                finally:
                    _dirfd.close_dir_handle(snaps_fd)
            finally:
                _dirfd.close_dir_handle(blobs_fd)
        finally:
            _dirfd.close_dir_handle(vault_fd)

    def _write_snapshot_manifest(
        self,
        snaps_fd: _dirfd.DirHandle,
        *,
        source_kind: str,
        source_label: str,
        source_game_version: BedrockVersion | None,
        note: str,
        worlds: tuple[WorldMetadata, ...],
        entries: list[SnapshotFileEntry],
        newly_stored_bytes: int,
        deduplicated_bytes: int,
    ) -> SnapshotManifest:
        snapshot_id = _generate_unique_id("snap", snaps_fd)
        manifest = SnapshotManifest(
            snapshot_id=snapshot_id,
            created_at=utc_now_iso(),
            source_kind=source_kind,
            source_label=source_label,
            source_game_version=source_game_version,
            note=note,
            worlds=worlds,
            files=tuple(entries),
            total_bytes=newly_stored_bytes + deduplicated_bytes,
            newly_stored_bytes=newly_stored_bytes,
            deduplicated_bytes=deduplicated_bytes,
        )
        _dirfd.atomic_write_json_at(
            snaps_fd,
            f"{snapshot_id}.json",
            manifest.to_dict(),
            display_path=str(self._snapshots_dir / f"{snapshot_id}.json"),
        )
        return manifest

    def list_snapshots(self) -> list[SnapshotManifest]:
        """Return all stored snapshot manifests sorted newest-first."""
        self._check_subdir_symlink(self._snapshots_dir)
        if not self.consent.is_initialized() and not self._snapshots_dir.is_dir():
            return []
        self.consent.require_consent()
        return self._list_snapshots_unlocked()

    def _list_snapshots_unlocked(self) -> list[SnapshotManifest]:
        self._check_subdir_symlink(self._snapshots_dir)
        if not self._snapshots_dir.is_dir():
            return []
        vault_fd = _dirfd.open_vault_dir_fd(self.vault_dir)
        try:
            try:
                snaps_fd = _dirfd.open_subdir_fd(
                    vault_fd, "snapshots", display_path=str(self._snapshots_dir)
                )
            except FileNotFoundError:
                return []
            try:
                snapshots = [
                    self._read_snapshot_at(snaps_fd, name)
                    for name in _dirfd.listdir_names_at(snaps_fd)
                    if name.endswith(".json") and not name.startswith(".")
                ]
            finally:
                _dirfd.close_dir_handle(snaps_fd)
        finally:
            _dirfd.close_dir_handle(vault_fd)
        snapshots.sort(key=lambda item: (item.created_at, item.snapshot_id), reverse=True)
        return snapshots

    def get_snapshot(self, snapshot_id: str) -> SnapshotManifest:
        """Load a single snapshot manifest by validated ID."""
        safe_id = _validate_identifier(snapshot_id, "snapshot_id")
        self._ensure_no_symlink_escape(self._snapshots_dir / f"{safe_id}.json")
        self.consent.require_consent()
        vault_fd = _dirfd.open_vault_dir_fd(self.vault_dir)
        try:
            try:
                snaps_fd = _dirfd.open_subdir_fd(
                    vault_fd, "snapshots", display_path=str(self._snapshots_dir)
                )
            except FileNotFoundError as exc:
                raise SnapshotNotFoundError(f"Snapshot not found: {safe_id}") from exc
            try:
                return self._read_snapshot_at(snaps_fd, f"{safe_id}.json")
            except FileNotFoundError as exc:
                raise SnapshotNotFoundError(f"Snapshot not found: {safe_id}") from exc
            finally:
                _dirfd.close_dir_handle(snaps_fd)
        finally:
            _dirfd.close_dir_handle(vault_fd)

    def find_blank_name_world_ids(self, manifest: SnapshotManifest) -> set[str]:
        """Return world IDs in manifest whose underlying level.dat/levelname.txt title is blank."""
        self.consent.require_consent()
        blank_ids = {world.world_id for world in manifest.worlds if not world.level_name.strip()}
        candidates = {
            world.world_id
            for world in manifest.worlds
            if world.level_name == world.world_id and world.world_id not in blank_ids
        }
        if not candidates:
            return blank_ids
        blank_ids |= self._scan_manifest_worlds(manifest, candidates, _is_manifest_world_blank)
        return blank_ids

    def find_corrupt_level_dat_world_ids(self, manifest: SnapshotManifest) -> set[str]:
        """Return world IDs whose stored level.dat cannot be parsed (fallback metadata only)."""
        self.consent.require_consent()
        candidates = {
            world.world_id
            for world in manifest.worlds
            if world.min_compatible_version is None and world.last_opened_version is None
        }
        return self._scan_manifest_worlds(
            manifest, candidates, _is_manifest_level_dat_corrupt, require_blobs=True
        )

    def _scan_manifest_worlds(
        self,
        manifest: SnapshotManifest,
        candidates: set[str],
        check: Callable[[_dirfd.DirHandle, Mapping[str, SnapshotFileEntry]], bool],
        *,
        require_blobs: bool = False,
    ) -> set[str]:
        meta_by_world: dict[str, dict[str, SnapshotFileEntry]] = {}
        for entry in manifest.files:
            split = _split_world_path(entry.relative_path)
            if split is not None and split[0] in candidates and split[1] in _META_FILENAMES:
                meta_by_world.setdefault(split[0], {})[split[1]] = entry
        matched: set[str] = set()
        if not meta_by_world:
            return matched
        vault_fd = _dirfd.open_vault_dir_fd(self.vault_dir)
        try:
            blobs_fd = self._open_optional_blobs_fd(vault_fd)
            if isinstance(blobs_fd, str):
                raise UnsafeArchiveError(blobs_fd)
            if blobs_fd is None:
                if require_blobs:
                    raise IntegrityMismatchError(
                        f"Stored metadata blobs directory is missing: {self._blobs_dir}"
                    )
                return matched
            try:
                for world_id, meta_entries in meta_by_world.items():
                    if check(blobs_fd, meta_entries):
                        matched.add(world_id)
            finally:
                _dirfd.close_dir_handle(blobs_fd)
        finally:
            _dirfd.close_dir_handle(vault_fd)
        return matched

    def verify_snapshot_integrity(
        self, snapshot_id: str, *, _manifest: SnapshotManifest | None = None
    ) -> list[str]:
        """Verify blob existence, size, SHA-256, and MD5 digests for every snapshot entry."""
        safe_id = _validate_identifier(snapshot_id, "snapshot_id")
        self._ensure_no_symlink_escape(self._snapshots_dir / f"{safe_id}.json")
        self.consent.require_consent()
        bound = _validate_manifest_binding(safe_id, _manifest)
        if bound is None:
            try:
                bound = self.get_snapshot(safe_id)
            except SnapshotNotFoundError:
                raise
            except WorldChestError as exc:
                return [str(exc)]
        vault_fd = _dirfd.open_vault_dir_fd(self.vault_dir)
        try:
            blobs_fd = self._open_optional_blobs_fd(vault_fd)
            if isinstance(blobs_fd, str):
                return [f"blobs: {blobs_fd}"]
            try:
                return self._verify_manifest_entries(blobs_fd, bound, {})
            finally:
                if blobs_fd is not None:
                    _dirfd.close_dir_handle(blobs_fd)
        finally:
            _dirfd.close_dir_handle(vault_fd)

    def verify_vault_integrity(self) -> dict[str, object]:
        """Audit all snapshots, receipts, and sharded blobs across the entire vault."""
        for subdir in (self._blobs_dir, self._snapshots_dir, self._receipts_dir):
            self._check_subdir_symlink(subdir)
        self.consent.require_consent()

        blob_cache: dict[str, tuple[int, str, str] | str] = {}
        vault_fd = _dirfd.open_vault_dir_fd(self.vault_dir)
        try:
            blobs_fd = self._open_optional_blobs_fd(vault_fd)
            if isinstance(blobs_fd, str):
                raise UnsafeArchiveError(blobs_fd)
            try:
                snap_count, verified_snaps, snap_errors, referenced = self._audit_snapshots(
                    vault_fd, blobs_fd, blob_cache
                )
                rcpt_count, rcpt_errors = self._audit_receipts(vault_fd)
                blob_count, orphaned, corrupt, misplaced = self._audit_blobs(
                    blobs_fd, referenced, blob_cache
                )
            finally:
                if blobs_fd is not None:
                    _dirfd.close_dir_handle(blobs_fd)
        finally:
            _dirfd.close_dir_handle(vault_fd)

        ok = not (snap_errors or rcpt_errors or corrupt or misplaced)
        return {
            "ok": ok,
            "snapshot_count": snap_count,
            "verified_snapshots": verified_snaps,
            "snapshot_errors": snap_errors,
            "receipt_count": rcpt_count,
            "receipt_errors": rcpt_errors,
            "blob_count": blob_count,
            "orphaned_blobs": orphaned,
            "corrupt_blobs": corrupt,
            "misplaced_blobs": misplaced,
        }

    def materialize_snapshot_files(
        self,
        snapshot_id: str,
        *,
        world_ids: Sequence[str] | None = None,
        include_media: bool | None = None,
        verify_integrity: bool = True,
        manifest: SnapshotManifest | None = None,
    ) -> dict[str, bytes]:
        """Verify integrity and reconstruct requested snapshot files from one bound manifest."""
        self.consent.require_consent()
        safe_id = _validate_identifier(snapshot_id, "snapshot_id")
        bound_manifest = _validate_manifest_binding(safe_id, manifest)
        if bound_manifest is None:
            bound_manifest = self.get_snapshot(safe_id)
        if verify_integrity:
            errors = self.verify_snapshot_integrity(safe_id, _manifest=bound_manifest)
            if errors:
                raise IntegrityMismatchError(
                    f"Snapshot {safe_id} failed integrity check: {'; '.join(errors)}"
                )

        selected_worlds = self._resolve_selected_worlds(safe_id, bound_manifest, world_ids)
        effective_include_media = (
            (selected_worlds is None) if include_media is None else include_media
        )
        vault_fd = _dirfd.open_vault_dir_fd(self.vault_dir)
        try:
            blobs_fd = self._open_optional_blobs_fd(vault_fd)
            if isinstance(blobs_fd, str):
                raise UnsafeArchiveError(blobs_fd)
            try:
                return self._materialize_entries(
                    safe_id,
                    blobs_fd,
                    bound_manifest,
                    selected_worlds,
                    effective_include_media,
                )
            finally:
                if blobs_fd is not None:
                    _dirfd.close_dir_handle(blobs_fd)
        finally:
            _dirfd.close_dir_handle(vault_fd)

    def record_restore_receipt(
        self,
        *,
        snapshot_id: str,
        target_kind: str,
        target_label: str,
        target_game_version: BedrockVersion | None,
        world_ids: Sequence[str],
        staged_backup_path: str | None,
        _consent_verified: bool = False,
    ) -> RestoreReceipt:
        """Persist an audit receipt for a restore or rewind operation."""
        if not _consent_verified:
            self.consent.require_consent()
        self.consent.initialize()
        vault_fd = _dirfd.open_vault_dir_fd(self.vault_dir, create=True)
        try:
            receipts_fd = _dirfd.open_subdir_fd(
                vault_fd, "receipts", create=True, display_path=str(self._receipts_dir)
            )
            try:
                receipt_id = _generate_unique_id("rcpt", receipts_fd)
                receipt = RestoreReceipt(
                    receipt_id=receipt_id,
                    restored_at=utc_now_iso(),
                    snapshot_id=snapshot_id,
                    target_kind=target_kind,
                    target_label=target_label,
                    target_game_version=target_game_version,
                    world_ids=tuple(world_ids),
                    staged_backup_path=staged_backup_path,
                )
                _dirfd.atomic_write_json_at(
                    receipts_fd,
                    f"{receipt_id}.json",
                    receipt.to_dict(),
                    display_path=str(self._receipts_dir / f"{receipt_id}.json"),
                )
                return receipt
            finally:
                _dirfd.close_dir_handle(receipts_fd)
        finally:
            _dirfd.close_dir_handle(vault_fd)

    def list_restore_receipts(self) -> list[RestoreReceipt]:
        """Return all stored restore receipts sorted newest-first."""
        self._check_subdir_symlink(self._receipts_dir)
        if not self.consent.is_initialized() and not self._receipts_dir.is_dir():
            return []
        self.consent.require_consent()
        return self._list_receipts_unlocked()

    def _list_receipts_unlocked(self) -> list[RestoreReceipt]:
        self._check_subdir_symlink(self._receipts_dir)
        if not self._receipts_dir.is_dir():
            return []
        vault_fd = _dirfd.open_vault_dir_fd(self.vault_dir)
        try:
            try:
                receipts_fd = _dirfd.open_subdir_fd(
                    vault_fd, "receipts", display_path=str(self._receipts_dir)
                )
            except FileNotFoundError:
                return []
            try:
                receipts = [
                    self._read_receipt_at(receipts_fd, name)
                    for name in _dirfd.listdir_names_at(receipts_fd)
                    if name.endswith(".json") and not name.startswith(".")
                ]
            finally:
                _dirfd.close_dir_handle(receipts_fd)
        finally:
            _dirfd.close_dir_handle(vault_fd)
        receipts.sort(key=lambda item: (item.restored_at, item.receipt_id), reverse=True)
        return receipts

    def get_restore_receipt(self, receipt_id: str) -> RestoreReceipt:
        """Load a single restore receipt by validated ID."""
        safe_id = _validate_identifier(receipt_id, "receipt_id")
        self._ensure_no_symlink_escape(self._receipts_dir / f"{safe_id}.json")
        self.consent.require_consent()
        vault_fd = _dirfd.open_vault_dir_fd(self.vault_dir)
        try:
            try:
                receipts_fd = _dirfd.open_subdir_fd(
                    vault_fd, "receipts", display_path=str(self._receipts_dir)
                )
            except FileNotFoundError as exc:
                raise SnapshotNotFoundError(f"Restore receipt not found: {safe_id}") from exc
            try:
                return self._read_receipt_at(receipts_fd, f"{safe_id}.json")
            except FileNotFoundError as exc:
                raise SnapshotNotFoundError(f"Restore receipt not found: {safe_id}") from exc
            finally:
                _dirfd.close_dir_handle(receipts_fd)
        finally:
            _dirfd.close_dir_handle(vault_fd)

    def confirm_worlds_loaded_in_game(
        self, receipt_id: str, verified_world_ids: Sequence[str], *, replace: bool = False
    ) -> RestoreReceipt:
        """Record parent confirmation that restored worlds opened cleanly in-game.

        By default IDs are merged into existing confirmations; ``replace=True`` makes them
        the complete confirmed set (allowing a mistaken confirmation to be withdrawn).
        """
        self.consent.require_consent()
        if not replace and not verified_world_ids:
            raise ValueError("At least one world_id is required to confirm in-game load")
        with self.consent.vault_lock():
            receipt = self.get_restore_receipt(receipt_id)
            allowed = set(receipt.world_ids)
            unknown = [wid for wid in verified_world_ids if wid not in allowed]
            if unknown:
                raise WorldChestError(
                    f"Unknown world ID(s) for receipt {receipt_id}: {', '.join(unknown)}"
                )
            base = set() if replace else set(receipt.verified_world_ids)
            merged = tuple(sorted(base | set(verified_world_ids)))
            updated = RestoreReceipt(
                receipt_id=receipt.receipt_id,
                restored_at=receipt.restored_at,
                snapshot_id=receipt.snapshot_id,
                target_kind=receipt.target_kind,
                target_label=receipt.target_label,
                target_game_version=receipt.target_game_version,
                world_ids=receipt.world_ids,
                staged_backup_path=receipt.staged_backup_path,
                verified_world_ids=merged,
            )
            vault_fd = _dirfd.open_vault_dir_fd(self.vault_dir, create=True)
            try:
                receipts_fd = _dirfd.open_subdir_fd(
                    vault_fd, "receipts", create=True, display_path=str(self._receipts_dir)
                )
                try:
                    _dirfd.atomic_write_json_at(
                        receipts_fd,
                        f"{receipt.receipt_id}.json",
                        updated.to_dict(),
                        display_path=str(self._receipts_dir / f"{receipt.receipt_id}.json"),
                    )
                finally:
                    _dirfd.close_dir_handle(receipts_fd)
            finally:
                _dirfd.close_dir_handle(vault_fd)
            return updated

    def storage_summary(self) -> dict[str, int]:
        """Return aggregate snapshot, receipt, blob, and deduplication byte metrics."""
        snapshots = self._list_snapshots_unlocked()
        receipts = self._list_receipts_unlocked()
        self._check_subdir_symlink(self._blobs_dir)
        unique_blob_count, vault_blob_bytes = self._count_unique_blobs()
        return {
            "snapshot_count": len(snapshots),
            "receipt_count": len(receipts),
            "unique_blob_count": unique_blob_count,
            "vault_blob_bytes": vault_blob_bytes,
            "logical_total_bytes": sum(snap.total_bytes for snap in snapshots),
            "total_deduplicated_bytes": sum(snap.deduplicated_bytes for snap in snapshots),
        }

    def _count_unique_blobs(self) -> tuple[int, int]:
        if not self._blobs_dir.is_dir():
            return 0, 0
        count = 0
        total_bytes = 0
        vault_fd = _dirfd.open_vault_dir_fd(self.vault_dir)
        try:
            blobs_fd = _dirfd.open_subdir_fd(vault_fd, "blobs", display_path=str(self._blobs_dir))
            try:
                for shard_name in _dirfd.listdir_names_at(blobs_fd):
                    shard_count, shard_bytes = self._count_shard_blobs(blobs_fd, shard_name)
                    count += shard_count
                    total_bytes += shard_bytes
            finally:
                _dirfd.close_dir_handle(blobs_fd)
        finally:
            _dirfd.close_dir_handle(vault_fd)
        return count, total_bytes

    @staticmethod
    def _count_shard_blobs(blobs_fd: _dirfd.DirHandle, shard_name: str) -> tuple[int, int]:
        if _SHARD_RE.fullmatch(shard_name) is None:
            return 0, 0
        st = _lstat_or_none(blobs_fd, shard_name)
        if st is None or not stat.S_ISDIR(st.st_mode):
            return 0, 0
        try:
            shard_fd = _dirfd.open_subdir_fd(blobs_fd, shard_name)
        except FileNotFoundError:
            return 0, 0
        count = 0
        total = 0
        try:
            for candidate in _dirfd.listdir_names_at(shard_fd):
                entry_st = _lstat_or_none(shard_fd, candidate)
                if entry_st is None:
                    continue
                if _is_valid_blob_entry(shard_name, candidate, entry_st):
                    count += 1
                    total += entry_st.st_size
        finally:
            _dirfd.close_dir_handle(shard_fd)
        return count, total

    def _open_optional_blobs_fd(self, vault_fd: _dirfd.DirHandle) -> _dirfd.DirHandle | str | None:
        try:
            return _dirfd.open_subdir_fd(vault_fd, "blobs", display_path=str(self._blobs_dir))
        except FileNotFoundError:
            return None
        except UnsafeArchiveError as exc:
            return str(exc)

    def _store_blobs_at(
        self, blobs_fd: _dirfd.DirHandle, snapshot_files: Mapping[str, bytes]
    ) -> tuple[list[SnapshotFileEntry], int, int]:
        entries: list[SnapshotFileEntry] = []
        newly_stored = 0
        deduplicated = 0
        for rel_path in sorted(snapshot_files):
            size, content_hash, md5_digest, is_new = _dirfd.store_blob_bytes_at(
                blobs_fd, snapshot_files[rel_path]
            )
            if is_new:
                newly_stored += size
            else:
                deduplicated += size
            entries.append(
                SnapshotFileEntry(
                    relative_path=rel_path,
                    content_hash=content_hash,
                    md5_digest=md5_digest,
                    size_bytes=size,
                    is_immutable_ldb=_is_immutable_ldb(rel_path),
                )
            )
        return entries, newly_stored, deduplicated

    def _store_blob_paths_at(
        self, blobs_fd: _dirfd.DirHandle, snapshot_paths: Mapping[str, Path]
    ) -> tuple[list[SnapshotFileEntry], int, int]:
        entries: list[SnapshotFileEntry] = []
        newly_stored = 0
        deduplicated = 0
        for rel_path in sorted(snapshot_paths):
            size, content_hash, md5_digest, is_new = _dirfd.store_blob_from_path_at(
                blobs_fd, snapshot_paths[rel_path]
            )
            if is_new:
                newly_stored += size
            else:
                deduplicated += size
            entries.append(
                SnapshotFileEntry(
                    relative_path=rel_path,
                    content_hash=content_hash,
                    md5_digest=md5_digest,
                    size_bytes=size,
                    is_immutable_ldb=_is_immutable_ldb(rel_path),
                )
            )
        return entries, newly_stored, deduplicated

    @staticmethod
    def _extract_streamed_worlds(
        blobs_fd: _dirfd.DirHandle,
        valid_world_ids: Sequence[str],
        entries: Sequence[SnapshotFileEntry],
    ) -> tuple[WorldMetadata, ...]:
        meta_hashes: dict[str, dict[str, str]] = {wid: {} for wid in valid_world_ids}
        total_bytes: dict[str, int] = {wid: 0 for wid in valid_world_ids}
        file_counts: dict[str, int] = {wid: 0 for wid in valid_world_ids}
        ldb_counts: dict[str, int] = {wid: 0 for wid in valid_world_ids}
        for entry in entries:
            split = _split_world_path(entry.relative_path)
            if split is None:
                continue
            world_id, inner_path = split
            total_bytes[world_id] += entry.size_bytes
            file_counts[world_id] += 1
            if inner_path.lower().endswith(".ldb"):
                ldb_counts[world_id] += 1
            if inner_path in _META_FILENAMES:
                meta_hashes[world_id][inner_path] = entry.content_hash
        worlds: list[WorldMetadata] = []
        for world_id in valid_world_ids:
            meta_files = {
                name: _read_blob_by_hash_at(blobs_fd, digest)
                for name, digest in meta_hashes[world_id].items()
            }
            base = extract_world_metadata(world_id, meta_files)
            worlds.append(
                replace(
                    base,
                    total_bytes=total_bytes[world_id],
                    file_count=file_counts[world_id],
                    ldb_file_count=ldb_counts[world_id],
                )
            )
        return tuple(worlds)

    def _verify_manifest_entries(
        self,
        blobs_fd: _dirfd.DirHandle | None,
        manifest: SnapshotManifest,
        blob_cache: dict[str, tuple[int, str, str] | str],
    ) -> list[str]:
        errors: list[str] = []
        seen_paths: set[str] = set()
        for entry in manifest.files:
            entry_errors = self._verify_entry_at(blobs_fd, entry, blob_cache)
            errors.extend(entry_errors)
            if not entry_errors:
                if entry.relative_path in seen_paths:
                    errors.append(
                        f"{entry.relative_path}: duplicate relative path in snapshot manifest"
                    )
                else:
                    seen_paths.add(entry.relative_path)
        return errors

    def _verify_entry_at(
        self,
        blobs_fd: _dirfd.DirHandle | None,
        entry: SnapshotFileEntry,
        blob_cache: dict[str, tuple[int, str, str] | str],
    ) -> list[str]:
        try:
            normalized = validate_safe_relative_path(entry.relative_path)
        except UnsafeArchiveError as exc:
            return [f"{entry.relative_path}: unsafe relative path ({exc})"]
        if normalized != entry.relative_path:
            return [f"{entry.relative_path}: non-canonical relative path (expected {normalized!r})"]
        try:
            blob = self.blob_path(entry.content_hash)
        except UnsafeArchiveError as exc:
            return [f"{entry.relative_path}: {exc}"]
        result = _read_blob_stats_cached(blobs_fd, entry.content_hash, str(blob), blob_cache)
        if isinstance(result, str):
            return [f"{entry.relative_path}: {result}"]
        return _compare_blob_hashes(entry, result)

    @staticmethod
    def _resolve_selected_worlds(
        snapshot_id: str,
        manifest: SnapshotManifest,
        world_ids: Sequence[str] | None,
    ) -> set[str] | None:
        if world_ids is None:
            return None
        known_worlds = {world.world_id for world in manifest.worlds}
        unknown = [wid for wid in world_ids if wid not in known_worlds]
        if unknown:
            raise WorldChestError(
                f"Unknown world ID(s) in snapshot {snapshot_id}: {', '.join(unknown)}"
            )
        return set(world_ids)

    def _materialize_entries(
        self,
        snapshot_id: str,
        blobs_fd: _dirfd.DirHandle | None,
        manifest: SnapshotManifest,
        selected_worlds: set[str] | None,
        include_media: bool,
    ) -> dict[str, bytes]:
        materialized: dict[str, bytes] = {}
        for entry in manifest.files:
            safe_path = validate_safe_relative_path(entry.relative_path)
            split = _split_world_path(safe_path)
            if split is None:
                if not include_media:
                    continue
            elif selected_worlds is not None and split[0] not in selected_worlds:
                continue
            if safe_path in materialized:
                raise UnsafeArchiveError(
                    f"Snapshot {snapshot_id} has colliding normalized path: {safe_path!r}"
                )
            if blobs_fd is None:
                raise IntegrityMismatchError(
                    f"Snapshot {snapshot_id}: missing blob for {entry.relative_path}"
                )
            data = self._read_verified_blob_at(snapshot_id, blobs_fd, entry)
            materialized[safe_path] = data
        return materialized

    def _read_verified_blob_at(
        self, snapshot_id: str, blobs_fd: _dirfd.DirHandle, entry: SnapshotFileEntry
    ) -> bytes:
        blob = self.blob_path(entry.content_hash)
        shard_fd = _dirfd.open_subdir_fd(
            blobs_fd, entry.content_hash[:2], display_path=str(blob.parent)
        )
        try:
            data = _dirfd.read_regular_file_at(shard_fd, entry.content_hash, display_path=str(blob))
        finally:
            _dirfd.close_dir_handle(shard_fd)
        if len(data) != entry.size_bytes or hashlib.sha256(data).hexdigest() != entry.content_hash:
            raise IntegrityMismatchError(
                f"Snapshot {snapshot_id}: blob for {entry.relative_path} changed "
                "during materialization"
            )
        return data

    def _audit_snapshots(
        self,
        vault_fd: _dirfd.DirHandle,
        blobs_fd: _dirfd.DirHandle | None,
        blob_cache: dict[str, tuple[int, str, str] | str],
    ) -> tuple[int, int, dict[str, list[str]], set[str]]:
        try:
            snaps_fd = _dirfd.open_subdir_fd(
                vault_fd, "snapshots", display_path=str(self._snapshots_dir)
            )
        except FileNotFoundError:
            return 0, 0, {}, set()
        snap_count = 0
        verified = 0
        snap_errors: dict[str, list[str]] = {}
        referenced: set[str] = set()
        try:
            for name in _dirfd.listdir_names_at(snaps_fd):
                if name.startswith(".") or not name.endswith(".json"):
                    continue
                snap_count += 1
                key = name[:-5]
                try:
                    manifest = self._read_snapshot_at(snaps_fd, name)
                except (WorldChestError, OSError) as exc:
                    snap_errors[key] = [str(exc)]
                    continue
                referenced.update(
                    entry.content_hash
                    for entry in manifest.files
                    if _SHA256_RE.fullmatch(entry.content_hash) is not None
                )
                errors = self._verify_manifest_entries(blobs_fd, manifest, blob_cache)
                if errors:
                    snap_errors[manifest.snapshot_id] = errors
                else:
                    verified += 1
        finally:
            _dirfd.close_dir_handle(snaps_fd)
        return snap_count, verified, snap_errors, referenced

    def _audit_receipts(self, vault_fd: _dirfd.DirHandle) -> tuple[int, dict[str, str]]:
        try:
            receipts_fd = _dirfd.open_subdir_fd(
                vault_fd, "receipts", display_path=str(self._receipts_dir)
            )
        except FileNotFoundError:
            return 0, {}
        count = 0
        errors: dict[str, str] = {}
        try:
            for name in _dirfd.listdir_names_at(receipts_fd):
                if name.startswith(".") or not name.endswith(".json"):
                    continue
                count += 1
                key = name[:-5]
                try:
                    self._read_receipt_at(receipts_fd, name)
                except (WorldChestError, OSError) as exc:
                    errors[key] = str(exc)
        finally:
            _dirfd.close_dir_handle(receipts_fd)
        return count, errors

    def _audit_blobs(
        self,
        blobs_fd: _dirfd.DirHandle | None,
        referenced: set[str],
        blob_cache: dict[str, tuple[int, str, str] | str],
    ) -> tuple[int, list[str], list[str], list[str]]:
        if blobs_fd is None:
            return 0, [], [], []
        blob_count = 0
        orphaned: list[str] = []
        corrupt: list[str] = []
        misplaced: list[str] = []
        for shard_name in _dirfd.listdir_names_at(blobs_fd):
            st = _lstat_or_none(blobs_fd, shard_name)
            if st is None:
                continue
            if stat.S_ISLNK(st.st_mode):
                misplaced.append(f"{shard_name} (symlink)")
                continue
            if shard_name.startswith("."):
                continue
            if not stat.S_ISDIR(st.st_mode) or _SHARD_RE.fullmatch(shard_name) is None:
                misplaced.append(shard_name)
                continue
            s_count, s_orphans, s_corrupt, s_misplaced = self._audit_shard(
                blobs_fd, shard_name, referenced, blob_cache
            )
            blob_count += s_count
            orphaned.extend(s_orphans)
            corrupt.extend(s_corrupt)
            misplaced.extend(s_misplaced)
        return blob_count, sorted(orphaned), sorted(corrupt), sorted(misplaced)

    def _audit_shard(
        self,
        blobs_fd: _dirfd.DirHandle,
        shard_name: str,
        referenced: set[str],
        blob_cache: dict[str, tuple[int, str, str] | str],
    ) -> tuple[int, list[str], list[str], list[str]]:
        try:
            shard_fd = _dirfd.open_subdir_fd(blobs_fd, shard_name)
        except FileNotFoundError:
            return 0, [], [], []
        blob_count = 0
        orphaned: list[str] = []
        corrupt: list[str] = []
        misplaced: list[str] = []
        try:
            for entry_name in _dirfd.listdir_names_at(shard_fd):
                entry_st = _lstat_or_none(shard_fd, entry_name)
                if entry_st is None:
                    continue
                issue = _classify_blob_stat(shard_name, entry_name, entry_st)
                if issue is not None:
                    if issue != "skip":
                        misplaced.append(issue)
                    continue
                blob_count += 1
                result = _read_blob_stats_cached(
                    blobs_fd,
                    entry_name,
                    str(self._blobs_dir / shard_name / entry_name),
                    blob_cache,
                )
                if isinstance(result, str) or result[1] != entry_name:
                    corrupt.append(entry_name)
                elif entry_name not in referenced:
                    orphaned.append(entry_name)
        finally:
            _dirfd.close_dir_handle(shard_fd)
        return blob_count, orphaned, corrupt, misplaced

    def _read_snapshot_at(self, snaps_fd: _dirfd.DirHandle, filename: str) -> SnapshotManifest:
        path = self._snapshots_dir / filename
        raw_bytes = _dirfd.read_regular_file_at(snaps_fd, filename, display_path=str(path))
        raw = _parse_json_object(raw_bytes, path, "snapshot manifest")
        try:
            manifest = SnapshotManifest.from_dict(raw)
        except ValueError as exc:
            raise WorldChestError(f"Corrupt snapshot manifest at {path}: {exc}") from exc
        if manifest.snapshot_id != path.stem:
            raise WorldChestError(
                f"Corrupt snapshot manifest at {path}: snapshot_id {manifest.snapshot_id!r} "
                f"does not match filename {path.stem!r}."
            )
        return manifest

    def _read_receipt_at(self, receipts_fd: _dirfd.DirHandle, filename: str) -> RestoreReceipt:
        path = self._receipts_dir / filename
        raw_bytes = _dirfd.read_regular_file_at(receipts_fd, filename, display_path=str(path))
        raw = _parse_json_object(raw_bytes, path, "restore receipt")
        try:
            receipt = RestoreReceipt.from_dict(raw)
        except ValueError as exc:
            raise WorldChestError(f"Corrupt restore receipt at {path}: {exc}") from exc
        if receipt.receipt_id != path.stem:
            raise WorldChestError(
                f"Corrupt restore receipt at {path}: receipt_id {receipt.receipt_id!r} "
                f"does not match filename {path.stem!r}."
            )
        return receipt
