"""Pure domain snapshot comparison and rewind diff logic."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from worldchest.domain.models import (
    BedrockVersion,
    SnapshotFileEntry,
    SnapshotManifest,
    WorldMetadata,
)


@dataclass(frozen=True)
class WorldDiffEntry:
    """Difference summary for a single world between two snapshots."""

    world_id: str
    status: str
    old_level_name: str | None
    new_level_name: str | None
    old_min_version: BedrockVersion | None
    new_min_version: BedrockVersion | None
    old_bytes: int
    new_bytes: int
    bytes_delta: int
    file_count_delta: int
    ldb_file_count_delta: int
    changed_file_count: int

    def to_dict(self) -> dict[str, object]:
        """Serialize world diff entry to a JSON-compatible dictionary."""
        return {
            "world_id": self.world_id,
            "status": self.status,
            "old_level_name": self.old_level_name,
            "new_level_name": self.new_level_name,
            "old_min_version": (
                str(self.old_min_version) if self.old_min_version is not None else None
            ),
            "new_min_version": (
                str(self.new_min_version) if self.new_min_version is not None else None
            ),
            "old_bytes": self.old_bytes,
            "new_bytes": self.new_bytes,
            "bytes_delta": self.bytes_delta,
            "file_count_delta": self.file_count_delta,
            "ldb_file_count_delta": self.ldb_file_count_delta,
            "changed_file_count": self.changed_file_count,
        }


@dataclass(frozen=True)
class SnapshotDiffReport:
    """Deterministic comparison report between an earlier and later snapshot."""

    from_snapshot_id: str
    to_snapshot_id: str
    added_worlds: tuple[WorldDiffEntry, ...]
    removed_worlds: tuple[WorldDiffEntry, ...]
    modified_worlds: tuple[WorldDiffEntry, ...]
    unchanged_world_ids: tuple[str, ...]
    total_bytes_delta: int

    def to_dict(self) -> dict[str, object]:
        """Serialize snapshot diff report to a JSON-compatible dictionary."""
        return {
            "from_snapshot_id": self.from_snapshot_id,
            "to_snapshot_id": self.to_snapshot_id,
            "added_worlds": [entry.to_dict() for entry in self.added_worlds],
            "removed_worlds": [entry.to_dict() for entry in self.removed_worlds],
            "modified_worlds": [entry.to_dict() for entry in self.modified_worlds],
            "unchanged_world_ids": list(self.unchanged_world_ids),
            "total_bytes_delta": self.total_bytes_delta,
        }


def _group_world_files(files: tuple[SnapshotFileEntry, ...]) -> dict[str, dict[str, str]]:
    """Group snapshot file hashes by world_id using world-relative paths."""
    grouped: dict[str, dict[str, str]] = {}
    for entry in files:
        parts = entry.relative_path.split("/", 2)
        if len(parts) == 3 and parts[0].lower() == "minecraftworlds":
            grouped.setdefault(parts[1], {})[parts[2]] = entry.content_hash
    return grouped


def _build_added_entry(world: WorldMetadata, files: Mapping[str, str]) -> WorldDiffEntry:
    """Construct a diff entry for a world present only in the target snapshot."""
    return WorldDiffEntry(
        world_id=world.world_id,
        status="added",
        old_level_name=None,
        new_level_name=world.level_name,
        old_min_version=None,
        new_min_version=world.min_compatible_version,
        old_bytes=0,
        new_bytes=world.total_bytes,
        bytes_delta=world.total_bytes,
        file_count_delta=world.file_count,
        ldb_file_count_delta=world.ldb_file_count,
        changed_file_count=len(files),
    )


def _build_removed_entry(world: WorldMetadata, files: Mapping[str, str]) -> WorldDiffEntry:
    """Construct a diff entry for a world present only in the source snapshot."""
    return WorldDiffEntry(
        world_id=world.world_id,
        status="removed",
        old_level_name=world.level_name,
        new_level_name=None,
        old_min_version=world.min_compatible_version,
        new_min_version=None,
        old_bytes=world.total_bytes,
        new_bytes=0,
        bytes_delta=-world.total_bytes,
        file_count_delta=-world.file_count,
        ldb_file_count_delta=-world.ldb_file_count,
        changed_file_count=len(files),
    )


def _build_modified_entry(
    old_world: WorldMetadata,
    new_world: WorldMetadata,
    from_files: Mapping[str, str],
    to_files: Mapping[str, str],
) -> WorldDiffEntry | None:
    """Return a modified diff entry when file hashes or metadata differ, else None."""
    all_paths = from_files.keys() | to_files.keys()
    changed_file_count = sum(1 for path in all_paths if from_files.get(path) != to_files.get(path))
    has_metadata_change = (
        old_world.level_name != new_world.level_name
        or old_world.min_compatible_version != new_world.min_compatible_version
        or old_world.total_bytes != new_world.total_bytes
        or old_world.file_count != new_world.file_count
        or old_world.ldb_file_count != new_world.ldb_file_count
    )
    if changed_file_count == 0 and not has_metadata_change:
        return None
    return WorldDiffEntry(
        world_id=new_world.world_id,
        status="modified",
        old_level_name=old_world.level_name,
        new_level_name=new_world.level_name,
        old_min_version=old_world.min_compatible_version,
        new_min_version=new_world.min_compatible_version,
        old_bytes=old_world.total_bytes,
        new_bytes=new_world.total_bytes,
        bytes_delta=new_world.total_bytes - old_world.total_bytes,
        file_count_delta=new_world.file_count - old_world.file_count,
        ldb_file_count_delta=new_world.ldb_file_count - old_world.ldb_file_count,
        changed_file_count=changed_file_count,
    )


def diff_snapshots(
    from_snapshot: SnapshotManifest,
    to_snapshot: SnapshotManifest,
) -> SnapshotDiffReport:
    """Compare two snapshot manifests and return a deterministic diff report."""
    from_worlds = {world.world_id: world for world in from_snapshot.worlds}
    to_worlds = {world.world_id: world for world in to_snapshot.worlds}
    from_files_by_world = _group_world_files(from_snapshot.files)
    to_files_by_world = _group_world_files(to_snapshot.files)

    added: list[WorldDiffEntry] = []
    removed: list[WorldDiffEntry] = []
    modified: list[WorldDiffEntry] = []
    unchanged: list[str] = []

    for world_id in sorted(from_worlds.keys() | to_worlds.keys()):
        old_files = from_files_by_world.get(world_id, {})
        new_files = to_files_by_world.get(world_id, {})

        if world_id not in from_worlds:
            added.append(_build_added_entry(to_worlds[world_id], new_files))
        elif world_id not in to_worlds:
            removed.append(_build_removed_entry(from_worlds[world_id], old_files))
        else:
            entry = _build_modified_entry(
                from_worlds[world_id],
                to_worlds[world_id],
                old_files,
                new_files,
            )
            if entry is not None:
                modified.append(entry)
            else:
                unchanged.append(world_id)

    return SnapshotDiffReport(
        from_snapshot_id=from_snapshot.snapshot_id,
        to_snapshot_id=to_snapshot.snapshot_id,
        added_worlds=tuple(added),
        removed_worlds=tuple(removed),
        modified_worlds=tuple(modified),
        unchanged_world_ids=tuple(unchanged),
        total_bytes_delta=to_snapshot.total_bytes - from_snapshot.total_bytes,
    )
