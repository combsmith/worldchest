"""Content-addressed local vault storage for snapshots, integrity checks, and receipts."""

from __future__ import annotations

import hashlib
import json
import re
import secrets
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path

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
)
from worldchest.domain.nbt import extract_world_metadata
from worldchest.vault.consent import (
    ParentConsentManager,
    atomic_write_bytes,
    atomic_write_json,
    utc_now_iso,
)

_SHA256_RE = re.compile(r"[0-9a-f]{64}")
_SHARD_RE = re.compile(r"[0-9a-f]{2}")
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{2,80}$")
_WORLD_PREFIX = "minecraftWorlds/"


def _validate_identifier(identifier: str, kind: str) -> str:
    """Validate snapshot and receipt identifiers against path traversal and drive prefixes."""
    if _ID_RE.fullmatch(identifier) is None or ".." in identifier:
        raise UnsafeArchiveError(f"Invalid {kind}: {identifier!r}")
    return identifier


def _generate_unique_id(prefix: str, directory: Path) -> str:
    """Generate a unique sortable ID verified not to collide in directory."""
    timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    while True:
        candidate = f"{prefix}-{timestamp}-{secrets.token_hex(4)}"
        if not (directory / f"{candidate}.json").exists():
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


def _load_json_object(path: Path, description: str) -> dict[str, object]:
    """Load a JSON object from disk, raising WorldChestError on malformed data."""
    try:
        raw: object = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise WorldChestError(f"Corrupt {description} at {path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise WorldChestError(f"Corrupt {description} at {path}: expected a JSON object.")
    return raw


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

    def create_snapshot(
        self,
        files: Mapping[str, bytes],
        *,
        source_kind: str,
        source_label: str,
        source_game_version: BedrockVersion | None = None,
        note: str = "",
        include_media: bool = False,
    ) -> SnapshotManifest:
        """Validate, filter, deduplicate, and persist a point-in-time world snapshot."""
        self.consent.require_consent()
        self.consent.initialize()

        world_inner_files, media_files = self._partition_kept_files(
            files, include_media=include_media
        )
        valid_world_ids = sorted(
            world_id for world_id, inner in world_inner_files.items() if "level.dat" in inner
        )
        if not valid_world_ids:
            raise WorldChestError(
                "No valid Minecraft worlds (missing level.dat) found to snapshot."
            )

        worlds = tuple(
            extract_world_metadata(world_id, world_inner_files[world_id])
            for world_id in valid_world_ids
        )

        snapshot_files: dict[str, bytes] = dict(media_files)
        for world_id in valid_world_ids:
            for inner_path, content in world_inner_files[world_id].items():
                snapshot_files[f"{_WORLD_PREFIX}{world_id}/{inner_path}"] = content

        entries, newly_stored_bytes, deduplicated_bytes = self._store_blobs(snapshot_files)
        snapshot_id = _generate_unique_id("snap", self._snapshots_dir)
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
        atomic_write_json(self._snapshots_dir / f"{snapshot_id}.json", manifest.to_dict())
        return manifest

    def list_snapshots(self) -> list[SnapshotManifest]:
        """Return all stored snapshot manifests sorted newest-first."""
        if self.vault_dir.is_symlink() or self._snapshots_dir.is_symlink():
            raise UnsafeArchiveError(f"Refusing symlinked vault directory: {self._snapshots_dir}")
        if not self._snapshots_dir.is_dir():
            return []
        snapshots = [
            self._read_snapshot_file(path)
            for path in sorted(self._snapshots_dir.glob("*.json"))
            if not path.name.startswith(".")
        ]
        snapshots.sort(key=lambda item: (item.created_at, item.snapshot_id), reverse=True)
        return snapshots

    def get_snapshot(self, snapshot_id: str) -> SnapshotManifest:
        """Load a single snapshot manifest by validated ID."""
        safe_id = _validate_identifier(snapshot_id, "snapshot_id")
        path = self._snapshots_dir / f"{safe_id}.json"
        self._ensure_no_symlink_escape(path)
        if not path.is_file():
            raise SnapshotNotFoundError(f"Snapshot not found: {safe_id}")
        return self._read_snapshot_file(path)

    def verify_snapshot_integrity(self, snapshot_id: str) -> list[str]:
        """Verify blob existence, size, SHA-256, and MD5 digests for every snapshot entry."""
        safe_id = _validate_identifier(snapshot_id, "snapshot_id")
        path = self._snapshots_dir / f"{safe_id}.json"
        self._ensure_no_symlink_escape(path)
        if not path.is_file():
            raise SnapshotNotFoundError(f"Snapshot not found: {safe_id}")
        try:
            manifest = self._read_snapshot_file(path)
        except WorldChestError as exc:
            return [str(exc)]
        errors: list[str] = []
        seen_paths: set[str] = set()
        for entry in manifest.files:
            entry_error = self._verify_entry(entry)
            errors.extend(entry_error)
            if not entry_error:
                if entry.relative_path in seen_paths:
                    errors.append(
                        f"{entry.relative_path}: duplicate relative path in snapshot manifest"
                    )
                else:
                    seen_paths.add(entry.relative_path)
        return errors

    def _assert_snapshot_integrity(self, snapshot_id: str) -> None:
        errors = self.verify_snapshot_integrity(snapshot_id)
        if errors:
            raise IntegrityMismatchError(
                f"Snapshot {snapshot_id} failed integrity check: {'; '.join(errors)}"
            )

    def materialize_snapshot_files(
        self,
        snapshot_id: str,
        *,
        world_ids: Sequence[str] | None = None,
        include_media: bool = True,
        verify_integrity: bool = True,
    ) -> dict[str, bytes]:
        """Verify integrity and reconstruct requested snapshot files from blobs."""
        self.consent.require_consent()
        if verify_integrity:
            self._assert_snapshot_integrity(snapshot_id)

        manifest = self.get_snapshot(snapshot_id)
        selected_worlds: set[str] | None = None
        if world_ids is not None:
            known_worlds = {world.world_id for world in manifest.worlds}
            unknown = [wid for wid in world_ids if wid not in known_worlds]
            if unknown:
                raise WorldChestError(
                    f"Unknown world ID(s) in snapshot {snapshot_id}: {', '.join(unknown)}"
                )
            selected_worlds = set(world_ids)

        materialized: dict[str, bytes] = {}
        for entry in manifest.files:
            safe_path = validate_safe_relative_path(entry.relative_path)
            split = _split_world_path(safe_path)
            if split is None:
                if selected_worlds is not None or not include_media:
                    continue
            elif selected_worlds is not None and split[0] not in selected_worlds:
                continue
            if safe_path in materialized:
                raise UnsafeArchiveError(
                    f"Snapshot {snapshot_id} has colliding normalized path: {safe_path!r}"
                )
            blob = self.blob_path(entry.content_hash)
            self._ensure_no_symlink_escape(blob)
            data = blob.read_bytes()
            if (
                len(data) != entry.size_bytes
                or hashlib.sha256(data).hexdigest() != entry.content_hash
            ):
                raise IntegrityMismatchError(
                    f"Snapshot {snapshot_id}: blob for {entry.relative_path} changed "
                    "during materialization"
                )
            materialized[safe_path] = data
        return materialized

    def record_restore_receipt(
        self,
        *,
        snapshot_id: str,
        target_kind: str,
        target_label: str,
        target_game_version: BedrockVersion | None,
        world_ids: Sequence[str],
        staged_backup_path: str | None,
    ) -> RestoreReceipt:
        """Persist an audit receipt for a restore or rewind operation."""
        self.consent.require_consent()
        self.consent.initialize()
        receipt_id = _generate_unique_id("rcpt", self._receipts_dir)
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
        atomic_write_json(self._receipts_dir / f"{receipt_id}.json", receipt.to_dict())
        return receipt

    def list_restore_receipts(self) -> list[RestoreReceipt]:
        """Return all stored restore receipts sorted newest-first."""
        if self.vault_dir.is_symlink() or self._receipts_dir.is_symlink():
            raise UnsafeArchiveError(f"Refusing symlinked vault directory: {self._receipts_dir}")
        if not self._receipts_dir.is_dir():
            return []
        receipts = [
            self._read_receipt_file(path)
            for path in sorted(self._receipts_dir.glob("*.json"))
            if not path.name.startswith(".")
        ]
        receipts.sort(key=lambda item: (item.restored_at, item.receipt_id), reverse=True)
        return receipts

    def get_restore_receipt(self, receipt_id: str) -> RestoreReceipt:
        """Load a single restore receipt by validated ID."""
        safe_id = _validate_identifier(receipt_id, "receipt_id")
        path = self._receipts_dir / f"{safe_id}.json"
        self._ensure_no_symlink_escape(path)
        if not path.is_file():
            raise SnapshotNotFoundError(f"Restore receipt not found: {safe_id}")
        return self._read_receipt_file(path)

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
        atomic_write_json(self._receipts_dir / f"{receipt.receipt_id}.json", updated.to_dict())
        return updated

    def storage_summary(self) -> dict[str, int]:
        """Return aggregate snapshot, receipt, blob, and deduplication byte metrics."""
        snapshots = self.list_snapshots()
        receipts = self.list_restore_receipts()
        unique_blob_count = 0
        vault_blob_bytes = 0
        if self.vault_dir.is_symlink() or self._blobs_dir.is_symlink():
            raise UnsafeArchiveError(f"Refusing symlinked vault directory: {self._blobs_dir}")
        if self._blobs_dir.is_dir():
            for shard_dir in self._blobs_dir.iterdir():
                if (
                    shard_dir.is_symlink()
                    or not shard_dir.is_dir()
                    or _SHARD_RE.fullmatch(shard_dir.name) is None
                ):
                    continue
                for candidate in shard_dir.iterdir():
                    if (
                        candidate.is_symlink()
                        or not candidate.is_file()
                        or _SHA256_RE.fullmatch(candidate.name) is None
                        or not candidate.name.startswith(shard_dir.name)
                    ):
                        continue
                    unique_blob_count += 1
                    vault_blob_bytes += candidate.stat().st_size
        return {
            "snapshot_count": len(snapshots),
            "receipt_count": len(receipts),
            "unique_blob_count": unique_blob_count,
            "vault_blob_bytes": vault_blob_bytes,
            "logical_total_bytes": sum(snap.total_bytes for snap in snapshots),
            "total_deduplicated_bytes": sum(snap.deduplicated_bytes for snap in snapshots),
        }

    def _partition_kept_files(
        self, files: Mapping[str, bytes], *, include_media: bool
    ) -> tuple[dict[str, dict[str, bytes]], dict[str, bytes]]:
        world_inner_files: dict[str, dict[str, bytes]] = {}
        media_files: dict[str, bytes] = {}
        for raw_path, content in files.items():
            safe_path = validate_safe_relative_path(raw_path)
            decision = classify_com_mojang_path(safe_path, include_media=include_media)
            if not decision.included:
                continue
            split = _split_world_path(safe_path)
            if split is None:
                if safe_path in media_files:
                    raise UnsafeArchiveError(f"Colliding normalized path: {safe_path!r}")
                media_files[safe_path] = content
            else:
                world_id, inner_path = split
                world_map = world_inner_files.setdefault(world_id, {})
                if inner_path in world_map:
                    raise UnsafeArchiveError(f"Colliding normalized path: {safe_path!r}")
                world_map[inner_path] = content
        return world_inner_files, media_files

    def _store_blobs(
        self, snapshot_files: Mapping[str, bytes]
    ) -> tuple[list[SnapshotFileEntry], int, int]:
        entries: list[SnapshotFileEntry] = []
        newly_stored_bytes = 0
        deduplicated_bytes = 0
        for rel_path in sorted(snapshot_files):
            content = snapshot_files[rel_path]
            content_hash = hashlib.sha256(content).hexdigest()
            md5_digest = hashlib.md5(content, usedforsecurity=False).hexdigest()
            target = self.blob_path(content_hash)
            self._ensure_no_symlink_escape(target)
            if target.is_file() and self._blob_is_intact(target, content_hash, len(content)):
                deduplicated_bytes += len(content)
            else:
                atomic_write_bytes(target, content)
                newly_stored_bytes += len(content)
            entries.append(
                SnapshotFileEntry(
                    relative_path=rel_path,
                    content_hash=content_hash,
                    md5_digest=md5_digest,
                    size_bytes=len(content),
                    is_immutable_ldb=_is_immutable_ldb(rel_path),
                )
            )
        return entries, newly_stored_bytes, deduplicated_bytes

    @staticmethod
    def _blob_is_intact(target: Path, content_hash: str, size: int) -> bool:
        try:
            data = target.read_bytes()
        except OSError:
            return False
        return len(data) == size and hashlib.sha256(data).hexdigest() == content_hash

    def _verify_entry(self, entry: SnapshotFileEntry) -> list[str]:
        try:
            normalized = validate_safe_relative_path(entry.relative_path)
        except UnsafeArchiveError as exc:
            return [f"{entry.relative_path}: unsafe relative path ({exc})"]
        if normalized != entry.relative_path:
            return [f"{entry.relative_path}: non-canonical relative path (expected {normalized!r})"]
        try:
            blob = self.blob_path(entry.content_hash)
            self._ensure_no_symlink_escape(blob)
        except UnsafeArchiveError as exc:
            return [f"{entry.relative_path}: {exc}"]
        if not blob.is_file():
            return [f"{entry.relative_path}: missing blob {entry.content_hash}"]
        data = blob.read_bytes()
        errors: list[str] = []
        if len(data) != entry.size_bytes:
            errors.append(
                f"{entry.relative_path}: size mismatch "
                f"(expected {entry.size_bytes}, got {len(data)})"
            )
        actual_sha256 = hashlib.sha256(data).hexdigest()
        if actual_sha256 != entry.content_hash:
            errors.append(
                f"{entry.relative_path}: sha256 mismatch "
                f"(expected {entry.content_hash}, got {actual_sha256})"
            )
        actual_md5 = hashlib.md5(data, usedforsecurity=False).hexdigest()
        if actual_md5 != entry.md5_digest:
            errors.append(
                f"{entry.relative_path}: md5 mismatch "
                f"(expected {entry.md5_digest}, got {actual_md5})"
            )
        return errors

    def _read_snapshot_file(self, path: Path) -> SnapshotManifest:
        self._ensure_no_symlink_escape(path)
        raw = _load_json_object(path, "snapshot manifest")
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

    def _read_receipt_file(self, path: Path) -> RestoreReceipt:
        self._ensure_no_symlink_escape(path)
        raw = _load_json_object(path, "restore receipt")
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
