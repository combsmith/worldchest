"""Unit tests for pure domain snapshot comparison and rewind diffing."""

from __future__ import annotations

import json

import pytest

from worldchest.domain.diff import diff_snapshots
from worldchest.domain.models import (
    BedrockVersion,
    GameMode,
    SnapshotFileEntry,
    SnapshotManifest,
    WorldMetadata,
)

_HASH_A = "a" * 64
_HASH_B = "b" * 64
_HASH_C = "c" * 64
_HASH_D = "d" * 64
_MD5_A = "1" * 32
_MD5_B = "2" * 32


def _make_world(
    world_id: str,
    level_name: str,
    *,
    min_version: str | None = "1.21.50",
    total_bytes: int = 1024,
    file_count: int = 2,
    ldb_file_count: int = 1,
) -> WorldMetadata:
    return WorldMetadata(
        world_id=world_id,
        level_name=level_name,
        min_compatible_version=(
            BedrockVersion.parse(min_version) if min_version is not None else None
        ),
        last_opened_version=(
            BedrockVersion.parse(min_version) if min_version is not None else None
        ),
        last_played_epoch=1700000000,
        game_mode=GameMode.SURVIVAL,
        total_bytes=total_bytes,
        file_count=file_count,
        ldb_file_count=ldb_file_count,
        is_default_my_world=False,
        has_experimental_flags=False,
    )


def _make_file(
    relative_path: str,
    content_hash: str,
    *,
    size_bytes: int = 512,
    is_immutable_ldb: bool = False,
) -> SnapshotFileEntry:
    return SnapshotFileEntry(
        relative_path=relative_path,
        content_hash=content_hash,
        md5_digest=_MD5_A if content_hash == _HASH_A else _MD5_B,
        size_bytes=size_bytes,
        is_immutable_ldb=is_immutable_ldb,
    )


def _make_snapshot(
    snapshot_id: str,
    worlds: tuple[WorldMetadata, ...],
    files: tuple[SnapshotFileEntry, ...],
    *,
    total_bytes: int | None = None,
) -> SnapshotManifest:
    computed_total = sum(world.total_bytes for world in worlds)
    return SnapshotManifest(
        snapshot_id=snapshot_id,
        created_at="2026-12-26T12:00:00Z",
        source_kind="folder",
        source_label="Tablet",
        source_game_version=BedrockVersion.parse("1.21.50"),
        note="test snapshot",
        worlds=worlds,
        files=files,
        total_bytes=computed_total if total_bytes is None else total_bytes,
        newly_stored_bytes=0,
        deduplicated_bytes=0,
    )


def test_diff_identical_snapshots_reports_all_unchanged() -> None:
    world_a = _make_world("w_alpha", "Alpha")
    world_b = _make_world("w_beta", "Beta")
    files = (
        _make_file("minecraftWorlds/w_alpha/level.dat", _HASH_A),
        _make_file("minecraftWorlds/w_alpha/db/000001.ldb", _HASH_B, is_immutable_ldb=True),
        _make_file("minecraftWorlds/w_beta/level.dat", _HASH_C),
        _make_file("minecraftWorlds/w_beta/db/000002.ldb", _HASH_D, is_immutable_ldb=True),
    )
    snap_1 = _make_snapshot("snap-001", (world_b, world_a), files)
    snap_2 = _make_snapshot("snap-002", (world_a, world_b), files)

    report = diff_snapshots(snap_1, snap_2)

    assert report.from_snapshot_id == "snap-001"
    assert report.to_snapshot_id == "snap-002"
    assert report.added_worlds == ()
    assert report.removed_worlds == ()
    assert report.modified_worlds == ()
    assert report.unchanged_world_ids == ("w_alpha", "w_beta")
    assert report.total_bytes_delta == 0


def test_diff_mixed_added_removed_modified_and_unchanged_worlds() -> None:
    unchanged = _make_world("w_keep", "Keep", total_bytes=1000, file_count=2, ldb_file_count=1)
    removed = _make_world(
        "w_gone",
        "Gone",
        min_version="1.20.80",
        total_bytes=2000,
        file_count=2,
        ldb_file_count=1,
    )
    mod_old = _make_world(
        "w_hash",
        "Castle",
        min_version="1.21.40",
        total_bytes=1500,
        file_count=2,
        ldb_file_count=1,
    )
    mod_new = _make_world(
        "w_hash",
        "Castle",
        min_version="1.21.40",
        total_bytes=1500,
        file_count=2,
        ldb_file_count=1,
    )
    ldb_old = _make_world("w_ldb", "Cave", total_bytes=1000, file_count=2, ldb_file_count=1)
    ldb_new = _make_world("w_ldb", "Cave", total_bytes=1600, file_count=3, ldb_file_count=2)
    added = _make_world(
        "w_new",
        "Skybase",
        min_version=None,
        total_bytes=3000,
        file_count=2,
        ldb_file_count=1,
    )

    from_snap = _make_snapshot(
        "snap-001",
        (unchanged, removed, mod_old, ldb_old),
        (
            _make_file("minecraftWorlds/w_keep/level.dat", _HASH_A),
            _make_file("minecraftWorlds/w_keep/db/000001.ldb", _HASH_B, is_immutable_ldb=True),
            _make_file("minecraftWorlds/w_gone/level.dat", _HASH_A),
            _make_file("minecraftWorlds/w_gone/db/000002.ldb", _HASH_B, is_immutable_ldb=True),
            _make_file("minecraftWorlds/w_hash/level.dat", _HASH_A),
            _make_file("minecraftWorlds/w_hash/db/000003.ldb", _HASH_B, is_immutable_ldb=True),
            _make_file("minecraftWorlds/w_ldb/level.dat", _HASH_A),
            _make_file("minecraftWorlds/w_ldb/db/000004.ldb", _HASH_B, is_immutable_ldb=True),
        ),
    )
    to_snap = _make_snapshot(
        "snap-002",
        (unchanged, added, mod_new, ldb_new),
        (
            _make_file("minecraftWorlds/w_keep/level.dat", _HASH_A),
            _make_file("minecraftWorlds/w_keep/db/000001.ldb", _HASH_B, is_immutable_ldb=True),
            _make_file("minecraftWorlds/w_hash/level.dat", _HASH_C),
            _make_file("minecraftWorlds/w_hash/db/000003.ldb", _HASH_B, is_immutable_ldb=True),
            _make_file("minecraftWorlds/w_ldb/level.dat", _HASH_A),
            _make_file("minecraftWorlds/w_ldb/db/000004.ldb", _HASH_B, is_immutable_ldb=True),
            _make_file(
                "minecraftWorlds/w_ldb/db/000005.ldb",
                _HASH_D,
                size_bytes=600,
                is_immutable_ldb=True,
            ),
            _make_file("minecraftWorlds/w_new/level.dat", _HASH_A),
            _make_file("minecraftWorlds/w_new/db/000006.ldb", _HASH_C, is_immutable_ldb=True),
        ),
    )

    report = diff_snapshots(from_snap, to_snap)

    assert len(report.added_worlds) == 1
    assert report.added_worlds[0].world_id == "w_new"
    assert report.added_worlds[0].status == "added"
    assert report.added_worlds[0].old_level_name is None
    assert report.added_worlds[0].new_level_name == "Skybase"
    assert report.added_worlds[0].old_min_version is None
    assert report.added_worlds[0].new_min_version is None
    assert report.added_worlds[0].old_bytes == 0
    assert report.added_worlds[0].new_bytes == 3000
    assert report.added_worlds[0].bytes_delta == 3000
    assert report.added_worlds[0].file_count_delta == 2
    assert report.added_worlds[0].ldb_file_count_delta == 1
    assert report.added_worlds[0].changed_file_count == 2

    assert len(report.removed_worlds) == 1
    assert report.removed_worlds[0].world_id == "w_gone"
    assert report.removed_worlds[0].status == "removed"
    assert report.removed_worlds[0].old_level_name == "Gone"
    assert report.removed_worlds[0].new_level_name is None
    assert report.removed_worlds[0].old_min_version == BedrockVersion.parse("1.20.80")
    assert report.removed_worlds[0].new_min_version is None
    assert report.removed_worlds[0].old_bytes == 2000
    assert report.removed_worlds[0].new_bytes == 0
    assert report.removed_worlds[0].bytes_delta == -2000
    assert report.removed_worlds[0].file_count_delta == -2
    assert report.removed_worlds[0].ldb_file_count_delta == -1
    assert report.removed_worlds[0].changed_file_count == 2

    assert [entry.world_id for entry in report.modified_worlds] == ["w_hash", "w_ldb"]
    hash_entry, ldb_entry = report.modified_worlds
    assert hash_entry.status == "modified"
    assert hash_entry.bytes_delta == 0
    assert hash_entry.file_count_delta == 0
    assert hash_entry.ldb_file_count_delta == 0
    assert hash_entry.changed_file_count == 1

    assert ldb_entry.status == "modified"
    assert ldb_entry.bytes_delta == 600
    assert ldb_entry.file_count_delta == 1
    assert ldb_entry.ldb_file_count_delta == 1
    assert ldb_entry.changed_file_count == 1

    assert report.unchanged_world_ids == ("w_keep",)
    assert report.total_bytes_delta == (3000 - 2000 + 600)


@pytest.mark.parametrize(
    ("new_level_name", "new_min_version", "new_bytes", "new_files", "new_ldbs"),
    [
        ("Renamed World", "1.21.50", 1024, 2, 1),
        ("Original World", "1.21.60", 1024, 2, 1),
        ("Original World", "1.21.50", 2048, 2, 1),
        ("Original World", "1.21.50", 1024, 3, 1),
        ("Original World", "1.21.50", 1024, 2, 2),
    ],
)
def test_diff_detects_metadata_only_modifications(
    new_level_name: str,
    new_min_version: str,
    new_bytes: int,
    new_files: int,
    new_ldbs: int,
) -> None:
    files = (_make_file("minecraftWorlds/w_meta/level.dat", _HASH_A),)
    from_snap = _make_snapshot(
        "snap-001",
        (_make_world("w_meta", "Original World"),),
        files,
    )
    to_snap = _make_snapshot(
        "snap-002",
        (
            _make_world(
                "w_meta",
                new_level_name,
                min_version=new_min_version,
                total_bytes=new_bytes,
                file_count=new_files,
                ldb_file_count=new_ldbs,
            ),
        ),
        files,
    )

    report = diff_snapshots(from_snap, to_snap)

    assert len(report.modified_worlds) == 1
    entry = report.modified_worlds[0]
    assert entry.world_id == "w_meta"
    assert entry.status == "modified"
    assert entry.changed_file_count == 0
    assert entry.old_level_name == "Original World"
    assert entry.new_level_name == new_level_name
    assert entry.old_min_version == BedrockVersion.parse("1.21.50")
    assert entry.new_min_version == BedrockVersion.parse(new_min_version)
    assert report.unchanged_world_ids == ()


def test_diff_handles_case_insensitive_prefix_and_ignores_non_world_paths() -> None:
    same_world = _make_world("w_same", "Same")
    changed_world = _make_world("w_changed", "Changed")

    from_snap = _make_snapshot(
        "snap-001",
        (same_world, changed_world),
        (
            _make_file("MinecraftWorlds/w_same/level.dat", _HASH_A),
            _make_file("MinecraftWorlds/w_changed/level.dat", _HASH_A),
            _make_file("minecraftWorlds/top_level.txt", _HASH_A),
            _make_file("Screenshots/w_same/shot1.jpeg", _HASH_A),
        ),
    )
    to_snap = _make_snapshot(
        "snap-002",
        (same_world, changed_world),
        (
            _make_file("minecraftWorlds/w_same/level.dat", _HASH_A),
            _make_file("MinecraftWorlds/w_changed/level.dat", _HASH_B),
            _make_file("MinecraftWorlds/w_changed/db/000001.ldb", _HASH_C, is_immutable_ldb=True),
            _make_file("Screenshots/w_same/shot1.jpeg", _HASH_D),
            _make_file("Screenshots/w_changed/shot2.jpeg", _HASH_D),
        ),
    )

    report = diff_snapshots(from_snap, to_snap)

    assert report.unchanged_world_ids == ("w_same",)
    assert len(report.modified_worlds) == 1
    assert report.modified_worlds[0].world_id == "w_changed"
    assert report.modified_worlds[0].changed_file_count == 2


def test_diff_report_to_dict_serializes_to_json() -> None:
    from_snap = _make_snapshot(
        "snap-001",
        (
            _make_world("w_removed", "Old", min_version="1.20.10", total_bytes=100),
            _make_world("w_mod", "Mod", min_version="1.21.10", total_bytes=200),
            _make_world("w_keep", "Keep", min_version="1.21.10", total_bytes=300),
        ),
        (
            _make_file("minecraftWorlds/w_removed/level.dat", _HASH_A),
            _make_file("minecraftWorlds/w_mod/level.dat", _HASH_A),
            _make_file("minecraftWorlds/w_keep/level.dat", _HASH_A),
        ),
    )
    to_snap = _make_snapshot(
        "snap-002",
        (
            _make_world("w_added", "New", min_version="1.21.70", total_bytes=400),
            _make_world("w_mod", "Mod 2", min_version="1.21.70", total_bytes=250),
            _make_world("w_keep", "Keep", min_version="1.21.10", total_bytes=300),
        ),
        (
            _make_file("minecraftWorlds/w_added/level.dat", _HASH_B),
            _make_file("minecraftWorlds/w_mod/level.dat", _HASH_C),
            _make_file("minecraftWorlds/w_keep/level.dat", _HASH_A),
        ),
    )

    payload = diff_snapshots(from_snap, to_snap).to_dict()
    encoded = json.dumps(payload, sort_keys=True)
    decoded = json.loads(encoded)

    assert decoded == {
        "from_snapshot_id": "snap-001",
        "to_snapshot_id": "snap-002",
        "added_worlds": [
            {
                "world_id": "w_added",
                "status": "added",
                "old_level_name": None,
                "new_level_name": "New",
                "old_min_version": None,
                "new_min_version": "1.21.70",
                "old_bytes": 0,
                "new_bytes": 400,
                "bytes_delta": 400,
                "file_count_delta": 2,
                "ldb_file_count_delta": 1,
                "changed_file_count": 1,
            }
        ],
        "removed_worlds": [
            {
                "world_id": "w_removed",
                "status": "removed",
                "old_level_name": "Old",
                "new_level_name": None,
                "old_min_version": "1.20.10",
                "new_min_version": None,
                "old_bytes": 100,
                "new_bytes": 0,
                "bytes_delta": -100,
                "file_count_delta": -2,
                "ldb_file_count_delta": -1,
                "changed_file_count": 1,
            }
        ],
        "modified_worlds": [
            {
                "world_id": "w_mod",
                "status": "modified",
                "old_level_name": "Mod",
                "new_level_name": "Mod 2",
                "old_min_version": "1.21.10",
                "new_min_version": "1.21.70",
                "old_bytes": 200,
                "new_bytes": 250,
                "bytes_delta": 50,
                "file_count_delta": 0,
                "ldb_file_count_delta": 0,
                "changed_file_count": 1,
            }
        ],
        "unchanged_world_ids": ["w_keep"],
        "total_bytes_delta": 350,
    }
