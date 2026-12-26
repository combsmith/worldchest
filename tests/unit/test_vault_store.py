"""Unit tests for content-addressed VaultStore snapshots, verification, and receipts."""

from __future__ import annotations

import hashlib
import json
import struct
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

import pytest

from worldchest.domain.models import (
    BedrockVersion,
    ConsentRequiredError,
    GameMode,
    IntegrityMismatchError,
    SnapshotManifest,
    SnapshotNotFoundError,
    UnsafeArchiveError,
    WorldChestError,
)
from worldchest.vault.store import VaultStore


def _encode_nbt_string(value: str) -> bytes:
    encoded = value.encode("utf-8")
    return struct.pack("<H", len(encoded)) + encoded


def _tag_string(name: str, value: str) -> bytes:
    return b"\x08" + _encode_nbt_string(name) + _encode_nbt_string(value)


def _tag_int(name: str, value: int) -> bytes:
    return b"\x03" + _encode_nbt_string(name) + struct.pack("<i", value)


def _tag_long(name: str, value: int) -> bytes:
    return b"\x04" + _encode_nbt_string(name) + struct.pack("<q", value)


def _tag_int_list(name: str, values: list[int]) -> bytes:
    header = b"\x09" + _encode_nbt_string(name) + b"\x03" + struct.pack("<i", len(values))
    return header + b"".join(struct.pack("<i", item) for item in values)


def _build_level_dat(
    level_name: str,
    *,
    min_version: list[int] | None = None,
    game_type: int = 0,
    last_played: int = 1700000000,
) -> bytes:
    version = min_version if min_version is not None else [1, 21, 70, 0, 0]
    body = b"".join(
        [
            _tag_string("LevelName", level_name),
            _tag_int_list("MinimumCompatibleClientVersion", version),
            _tag_int("GameType", game_type),
            _tag_long("LastPlayed", last_played),
            b"\x00",
        ]
    )
    compound = b"\x0a" + _encode_nbt_string("") + body
    return struct.pack("<II", 10, len(compound)) + compound


def _make_consented_store(tmp_path: Path) -> VaultStore:
    store = VaultStore(tmp_path / "vault")
    store.consent.record_consent(guardian_confirmed_adult=True, guardian_label="Parent")
    return store


def _sample_world_files(
    *,
    world_id: str = "world-alpha",
    level_name: str = "Family Survival",
    ldb_bytes: bytes = b"shared-immutable-ldb-chunk-data",
    current_bytes: bytes = b"MANIFEST-000001\n",
    game_type: int = 0,
) -> dict[str, bytes]:
    prefix = f"minecraftWorlds/{world_id}"
    return {
        f"{prefix}/level.dat": _build_level_dat(level_name, game_type=game_type),
        f"{prefix}/levelname.txt": level_name.encode("utf-8"),
        f"{prefix}/db/000001.ldb": ldb_bytes,
        f"{prefix}/db/CURRENT": current_bytes,
    }


def test_create_snapshot_requires_active_consent(tmp_path: Path) -> None:
    store = VaultStore(tmp_path / "vault")

    with pytest.raises(ConsentRequiredError):
        store.create_snapshot(
            _sample_world_files(),
            source_kind="adb",
            source_label="Galaxy S24",
        )


def test_blob_path_validates_sha256_and_shards_by_prefix(tmp_path: Path) -> None:
    store = VaultStore(tmp_path / "vault")
    digest = hashlib.sha256(b"world-data").hexdigest()

    assert store.blob_path(digest) == tmp_path / "vault" / "blobs" / digest[:2] / digest


@pytest.mark.parametrize(
    "bad_hash",
    [
        "",
        "abc",
        "A" * 64,
        "g" * 64,
        "../" + "a" * 61,
        "0" * 63,
        "0" * 65,
    ],
)
def test_blob_path_rejects_invalid_hash(tmp_path: Path, bad_hash: str) -> None:
    store = VaultStore(tmp_path / "vault")

    with pytest.raises(UnsafeArchiveError):
        store.blob_path(bad_hash)


def test_create_snapshot_filters_skips_and_deduplicates_ldb_blobs(tmp_path: Path) -> None:
    store = _make_consented_store(tmp_path)
    files_v1 = _sample_world_files()
    files_v1["minecraftpe/options.txt"] = b"skip-account-setting"
    files_v1["screenshots/shot1.png"] = b"png-bytes"

    snap1 = store.create_snapshot(
        files_v1,
        source_kind="adb",
        source_label="Galaxy S22",
        source_game_version=BedrockVersion.parse("1.21.70"),
        note="Initial backup",
        include_media=False,
    )

    assert snap1.snapshot_id.startswith("snap-")
    assert snap1.source_kind == "adb"
    assert snap1.source_label == "Galaxy S22"
    assert snap1.source_game_version == BedrockVersion.parse("1.21.70")
    assert snap1.note == "Initial backup"
    assert len(snap1.worlds) == 1
    assert snap1.worlds[0].world_id == "world-alpha"
    assert snap1.worlds[0].level_name == "Family Survival"
    assert snap1.worlds[0].game_mode == GameMode.SURVIVAL
    assert snap1.newly_stored_bytes == snap1.total_bytes
    assert snap1.deduplicated_bytes == 0

    paths1 = {entry.relative_path for entry in snap1.files}
    assert "minecraftpe/options.txt" not in paths1
    assert "screenshots/shot1.png" not in paths1
    ldb_entry = next(entry for entry in snap1.files if entry.relative_path.endswith(".ldb"))
    assert ldb_entry.is_immutable_ldb is True
    assert (
        ldb_entry.md5_digest
        == hashlib.md5(b"shared-immutable-ldb-chunk-data", usedforsecurity=False).hexdigest()
    )

    # Second snapshot shares the immutable .ldb blob and adds a screenshot with include_media=True.
    files_v2 = _sample_world_files(
        current_bytes=b"MANIFEST-000002\n",
        level_name="Family Survival",
    )
    files_v2["screenshots/shot1.png"] = b"png-bytes"
    files_v2["minecraftWorlds/world-alpha/db/000002.ldb"] = b"second-ldb"

    snap2 = store.create_snapshot(
        files_v2,
        source_kind="adb",
        source_label="Galaxy S22",
        include_media=True,
    )

    assert snap2.deduplicated_bytes > 0
    assert snap2.newly_stored_bytes + snap2.deduplicated_bytes == snap2.total_bytes
    assert "screenshots/shot1.png" in {entry.relative_path for entry in snap2.files}

    listed = store.list_snapshots()
    assert [s.snapshot_id for s in listed] == [snap2.snapshot_id, snap1.snapshot_id]
    assert store.get_snapshot(snap1.snapshot_id) == snap1


def test_create_snapshot_deduplicates_identical_files_in_one_snapshot(tmp_path: Path) -> None:
    store = _make_consented_store(tmp_path)
    shared = b"identical-ldb-across-two-worlds"
    files = _sample_world_files(world_id="w1", level_name="World 1", ldb_bytes=shared)
    files.update(_sample_world_files(world_id="w2", level_name="World 2", ldb_bytes=shared))

    snap = store.create_snapshot(files, source_kind="folder", source_label="Folder")

    assert len(snap.worlds) == 2
    assert snap.deduplicated_bytes >= len(shared)
    assert snap.newly_stored_bytes + snap.deduplicated_bytes == snap.total_bytes


def test_create_snapshot_rejects_empty_or_missing_level_dat(tmp_path: Path) -> None:
    store = _make_consented_store(tmp_path)

    with pytest.raises(WorldChestError, match="No valid Minecraft worlds"):
        store.create_snapshot(
            {"minecraftWorlds/broken/db/000001.ldb": b"orphan-ldb"},
            source_kind="folder",
            source_label="Broken",
        )


def test_create_snapshot_rejects_path_traversal(tmp_path: Path) -> None:
    store = _make_consented_store(tmp_path)
    files = _sample_world_files()
    files["minecraftWorlds/world-alpha/../../evil.txt"] = b"escape"

    with pytest.raises(UnsafeArchiveError):
        store.create_snapshot(files, source_kind="folder", source_label="Evil")


def test_create_snapshot_skips_orphan_world_without_level_dat_when_valid_exists(
    tmp_path: Path,
) -> None:
    store = _make_consented_store(tmp_path)
    files = _sample_world_files(world_id="good")
    files["minecraftWorlds/orphan/db/000001.ldb"] = b"orphan"

    snap = store.create_snapshot(files, source_kind="folder", source_label="Mixed")

    assert [w.world_id for w in snap.worlds] == ["good"]
    assert all("orphan" not in entry.relative_path for entry in snap.files)


def test_create_snapshot_resolves_id_collision(tmp_path: Path) -> None:
    store = _make_consented_store(tmp_path)
    with (
        patch(
            "worldchest.vault.store.secrets.token_hex",
            side_effect=["aaaaaaaa", "aaaaaaaa", "bbbbbbbb"],
        ),
        patch("worldchest.vault.store.datetime") as mock_dt,
    ):
        mock_dt.now.return_value = datetime(2026, 12, 26, 1, 2, 3, 4, tzinfo=UTC)
        snap1 = store.create_snapshot(
            _sample_world_files(world_id="w1"),
            source_kind="folder",
            source_label="One",
        )
        snap2 = store.create_snapshot(
            _sample_world_files(world_id="w2"),
            source_kind="folder",
            source_label="Two",
        )
    assert snap1.snapshot_id == "snap-20261226T010203000004Z-aaaaaaaa"
    assert snap2.snapshot_id == "snap-20261226T010203000004Z-bbbbbbbb"


def test_list_snapshots_and_receipts_return_empty_when_uninitialized(tmp_path: Path) -> None:
    store = VaultStore(tmp_path / "fresh")

    assert store.list_snapshots() == []
    assert store.list_restore_receipts() == []
    assert store.storage_summary() == {
        "snapshot_count": 0,
        "receipt_count": 0,
        "unique_blob_count": 0,
        "vault_blob_bytes": 0,
        "logical_total_bytes": 0,
        "total_deduplicated_bytes": 0,
    }


@pytest.mark.parametrize(
    "bad_id",
    ["", "ab", "a..b", "C:evil", "../escape", "a/b", "a\\b", ".hidden", "bad\x00id"],
)
def test_snapshot_and_receipt_identifiers_reject_traversal(tmp_path: Path, bad_id: str) -> None:
    store = _make_consented_store(tmp_path)

    with pytest.raises(UnsafeArchiveError):
        store.get_snapshot(bad_id)

    with pytest.raises(UnsafeArchiveError):
        store.get_restore_receipt(bad_id)


def test_get_snapshot_and_receipt_raise_not_found(tmp_path: Path) -> None:
    store = _make_consented_store(tmp_path)

    with pytest.raises(SnapshotNotFoundError):
        store.get_snapshot("snap-missing")

    with pytest.raises(SnapshotNotFoundError):
        store.get_restore_receipt("rcpt-missing")


def test_get_snapshot_raises_on_corrupt_manifest_json(tmp_path: Path) -> None:
    store = _make_consented_store(tmp_path)
    (store.vault_dir / "snapshots" / "snap-bad.json").write_text("{bad", encoding="utf-8")

    with pytest.raises(WorldChestError, match="Corrupt snapshot manifest"):
        store.get_snapshot("snap-bad")


def test_get_snapshot_raises_on_invalid_manifest_schema(tmp_path: Path) -> None:
    store = _make_consented_store(tmp_path)
    (store.vault_dir / "snapshots" / "snap-schema.json").write_text("{}", encoding="utf-8")

    with pytest.raises(WorldChestError, match="Corrupt snapshot manifest"):
        store.get_snapshot("snap-schema")


def test_get_restore_receipt_raises_on_corrupt_json(tmp_path: Path) -> None:
    store = _make_consented_store(tmp_path)
    (store.vault_dir / "receipts" / "rcpt-bad.json").write_text("[]", encoding="utf-8")

    with pytest.raises(WorldChestError, match="Corrupt restore receipt"):
        store.get_restore_receipt("rcpt-bad")


def test_get_restore_receipt_raises_on_invalid_schema(tmp_path: Path) -> None:
    store = _make_consented_store(tmp_path)
    (store.vault_dir / "receipts" / "rcpt-schema.json").write_text("{}", encoding="utf-8")

    with pytest.raises(WorldChestError, match="Corrupt restore receipt"):
        store.get_restore_receipt("rcpt-schema")


def test_verify_snapshot_integrity_detects_missing_and_corrupt_blobs(tmp_path: Path) -> None:
    store = _make_consented_store(tmp_path)
    snap = store.create_snapshot(
        _sample_world_files(),
        source_kind="adb",
        source_label="S24",
    )
    assert store.verify_snapshot_integrity(snap.snapshot_id) == []

    target_entry = snap.files[0]
    blob = store.blob_path(target_entry.content_hash)

    # Corrupt byte of same length (triggers SHA-256 and MD5 mismatch).
    original = blob.read_bytes()
    flipped = bytes([original[0] ^ 0xFF]) + original[1:]
    blob.write_bytes(flipped)
    errors = store.verify_snapshot_integrity(snap.snapshot_id)
    assert any("sha256" in err.lower() for err in errors)
    assert any("md5" in err.lower() for err in errors)

    # Truncate blob (triggers size mismatch too).
    blob.write_bytes(original[:-1])
    size_errors = store.verify_snapshot_integrity(snap.snapshot_id)
    assert any("size" in err.lower() for err in size_errors)

    # Delete blob (triggers missing blob error).
    blob.unlink()
    missing_errors = store.verify_snapshot_integrity(snap.snapshot_id)
    assert any("missing" in err.lower() for err in missing_errors)

    with pytest.raises(IntegrityMismatchError):
        store.materialize_snapshot_files(snap.snapshot_id)


def test_verify_snapshot_integrity_reports_invalid_hash_in_manifest(tmp_path: Path) -> None:
    store = _make_consented_store(tmp_path)
    snap = store.create_snapshot(_sample_world_files(), source_kind="folder", source_label="Local")
    manifest_path = store.vault_dir / "snapshots" / f"{snap.snapshot_id}.json"
    raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    raw["files"][0]["content_hash"] = "not-a-valid-sha256"
    manifest_path.write_text(json.dumps(raw), encoding="utf-8")

    errors = store.verify_snapshot_integrity(snap.snapshot_id)
    assert len(errors) == 1
    assert "invalid" in errors[0].lower()


def test_materialize_snapshot_files_enforces_consent_and_filters_worlds_and_media(
    tmp_path: Path,
) -> None:
    store = _make_consented_store(tmp_path)
    files = _sample_world_files(world_id="w1", level_name="One")
    files.update(_sample_world_files(world_id="w2", level_name="Two", game_type=1))
    files["screenshots/cap.png"] = b"img"

    snap = store.create_snapshot(
        files,
        source_kind="adb",
        source_label="Tablet",
        include_media=True,
    )

    all_with_media = store.materialize_snapshot_files(snap.snapshot_id, include_media=True)
    assert "screenshots/cap.png" in all_with_media
    assert any(p.startswith("minecraftWorlds/w1/") for p in all_with_media)
    assert any(p.startswith("minecraftWorlds/w2/") for p in all_with_media)

    all_no_media = store.materialize_snapshot_files(snap.snapshot_id, include_media=False)
    assert "screenshots/cap.png" not in all_no_media
    assert any(p.startswith("minecraftWorlds/w1/") for p in all_no_media)
    assert any(p.startswith("minecraftWorlds/w2/") for p in all_no_media)

    only_w2 = store.materialize_snapshot_files(snap.snapshot_id, world_ids=["w2"])
    assert "screenshots/cap.png" not in only_w2
    assert all(p.startswith("minecraftWorlds/w2/") for p in only_w2)

    with pytest.raises(WorldChestError, match="Unknown world ID"):
        store.materialize_snapshot_files(snap.snapshot_id, world_ids=["w2", "does-not-exist"])

    store.consent.revoke_consent()
    with pytest.raises(ConsentRequiredError):
        store.materialize_snapshot_files(snap.snapshot_id)


def test_restore_receipt_lifecycle_and_confirm_worlds_loaded(tmp_path: Path) -> None:
    store = VaultStore(tmp_path / "vault")

    with pytest.raises(ConsentRequiredError):
        store.record_restore_receipt(
            snapshot_id="snap-1",
            target_kind="adb",
            target_label="S24",
            target_game_version=None,
            world_ids=["w1"],
            staged_backup_path=None,
        )

    store.consent.record_consent(guardian_confirmed_adult=True, guardian_label="Parent")
    rcpt1 = store.record_restore_receipt(
        snapshot_id="snap-1",
        target_kind="adb",
        target_label="Galaxy S24",
        target_game_version=BedrockVersion.parse("1.21.80"),
        world_ids=["w2", "w1"],
        staged_backup_path="/tmp/staging",
    )
    rcpt2 = store.record_restore_receipt(
        snapshot_id="snap-2",
        target_kind="folder",
        target_label="Export folder",
        target_game_version=None,
        world_ids=["w1"],
        staged_backup_path=None,
    )

    assert rcpt1.receipt_id.startswith("rcpt-")
    assert rcpt1.verified_world_ids == ()
    assert [r.receipt_id for r in store.list_restore_receipts()] == [
        rcpt2.receipt_id,
        rcpt1.receipt_id,
    ]
    assert store.get_restore_receipt(rcpt1.receipt_id) == rcpt1

    updated = store.confirm_worlds_loaded_in_game(rcpt1.receipt_id, ["w2"])
    assert updated.verified_world_ids == ("w2",)
    updated2 = store.confirm_worlds_loaded_in_game(rcpt1.receipt_id, ["w1", "w2"])
    assert updated2.verified_world_ids == ("w1", "w2")
    assert store.get_restore_receipt(rcpt1.receipt_id).verified_world_ids == ("w1", "w2")

    with pytest.raises(WorldChestError, match="Unknown world ID"):
        store.confirm_worlds_loaded_in_game(rcpt1.receipt_id, ["w3"])

    store.consent.revoke_consent()
    with pytest.raises(ConsentRequiredError):
        store.confirm_worlds_loaded_in_game(rcpt1.receipt_id, ["w1"])


def test_storage_summary_counts_unique_blobs_and_dedup_savings(tmp_path: Path) -> None:
    store = _make_consented_store(tmp_path)
    snap1 = store.create_snapshot(
        _sample_world_files(world_id="w1"),
        source_kind="adb",
        source_label="S22",
    )
    snap2 = store.create_snapshot(
        _sample_world_files(world_id="w1", current_bytes=b"MANIFEST-000002\n"),
        source_kind="adb",
        source_label="S22",
    )
    store.record_restore_receipt(
        snapshot_id=snap2.snapshot_id,
        target_kind="adb",
        target_label="S24",
        target_game_version=None,
        world_ids=["w1"],
        staged_backup_path=None,
    )

    summary = store.storage_summary()
    assert summary["snapshot_count"] == 2
    assert summary["receipt_count"] == 1
    assert summary["unique_blob_count"] == 5
    assert summary["vault_blob_bytes"] == snap1.newly_stored_bytes + snap2.newly_stored_bytes
    assert summary["logical_total_bytes"] == snap1.total_bytes + snap2.total_bytes
    assert summary["total_deduplicated_bytes"] == (
        snap1.deduplicated_bytes + snap2.deduplicated_bytes
    )


def test_create_snapshot_repairs_corrupt_existing_blob(tmp_path: Path) -> None:
    store = _make_consented_store(tmp_path)
    files = _sample_world_files()
    first = store.create_snapshot(files, source_kind="folder", source_label="t")
    entry = next(e for e in first.files if e.relative_path.endswith(".ldb"))
    store.blob_path(entry.content_hash).write_bytes(b"trunc")
    second = store.create_snapshot(files, source_kind="folder", source_label="t")
    assert store.verify_snapshot_integrity(second.snapshot_id) == []
    assert second.newly_stored_bytes == len(files["minecraftWorlds/world-alpha/db/000001.ldb"])


def test_invalid_utf8_manifest_is_reported_as_integrity_error(tmp_path: Path) -> None:
    store = _make_consented_store(tmp_path)
    manifest = store.create_snapshot(_sample_world_files(), source_kind="folder", source_label="t")
    (store.vault_dir / "snapshots" / f"{manifest.snapshot_id}.json").write_bytes(b"\xff")
    errors = store.verify_snapshot_integrity(manifest.snapshot_id)
    assert errors and "Corrupt snapshot manifest" in errors[0]


def test_materialize_rejects_unsafe_persisted_path(tmp_path: Path) -> None:
    store = _make_consented_store(tmp_path)
    manifest = store.create_snapshot(_sample_world_files(), source_kind="folder", source_label="t")
    path = store.vault_dir / "snapshots" / f"{manifest.snapshot_id}.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["files"][0]["relative_path"] = "../../outside"
    path.write_text(json.dumps(data), encoding="utf-8")
    errors = store.verify_snapshot_integrity(manifest.snapshot_id)
    assert errors and "unsafe relative path" in errors[0].lower()
    with pytest.raises(IntegrityMismatchError, match="unsafe relative path"):
        store.materialize_snapshot_files(manifest.snapshot_id)
    with (
        patch.object(VaultStore, "verify_snapshot_integrity", return_value=[]),
        pytest.raises(UnsafeArchiveError),
    ):
        store.materialize_snapshot_files(manifest.snapshot_id)

    data["files"][0]["relative_path"] = "./" + manifest.files[0].relative_path
    path.write_text(json.dumps(data), encoding="utf-8")
    non_canonical = store.verify_snapshot_integrity(manifest.snapshot_id)
    assert non_canonical and "non-canonical" in non_canonical[0].lower()


def test_materialize_rejects_blob_swapped_after_verification(tmp_path: Path) -> None:
    store = _make_consented_store(tmp_path)
    manifest = store.create_snapshot(_sample_world_files(), source_kind="folder", source_label="t")
    entry = manifest.files[0]
    with (
        patch.object(VaultStore, "verify_snapshot_integrity", return_value=[]),
        pytest.raises(IntegrityMismatchError),
    ):
        store.blob_path(entry.content_hash).write_bytes(b"swapped")
        store.materialize_snapshot_files(manifest.snapshot_id)


def test_create_snapshot_rejects_normalized_path_collisions(tmp_path: Path) -> None:
    store = _make_consented_store(tmp_path)
    files = _sample_world_files()
    files["minecraftWorlds/world-alpha/db/./CURRENT"] = b"other"
    with pytest.raises(UnsafeArchiveError, match="Colliding"):
        store.create_snapshot(files, source_kind="folder", source_label="Dup")


def test_get_restore_receipt_rejects_mismatched_receipt_id(tmp_path: Path) -> None:
    store = _make_consented_store(tmp_path)
    receipt = store.record_restore_receipt(
        snapshot_id="snap-x",
        target_kind="adb",
        target_label="Phone",
        target_game_version=None,
        world_ids=["w1"],
        staged_backup_path=None,
    )
    src = store.vault_dir / "receipts" / f"{receipt.receipt_id}.json"
    (store.vault_dir / "receipts" / "rcpt-other.json").write_text(
        src.read_text(encoding="utf-8"), encoding="utf-8"
    )
    with pytest.raises(WorldChestError, match="does not match filename"):
        store.get_restore_receipt("rcpt-other")


def test_get_snapshot_rejects_mismatched_snapshot_id(tmp_path: Path) -> None:
    store = _make_consented_store(tmp_path)
    manifest = store.create_snapshot(_sample_world_files(), source_kind="folder", source_label="t")
    src = store.vault_dir / "snapshots" / f"{manifest.snapshot_id}.json"
    (store.vault_dir / "snapshots" / "snap-other.json").write_text(
        src.read_text(encoding="utf-8"), encoding="utf-8"
    )
    with pytest.raises(WorldChestError, match="does not match filename"):
        store.get_snapshot("snap-other")
    errors = store.verify_snapshot_integrity("snap-other")
    assert errors and "does not match filename" in errors[0]


def test_symlinks_inside_vault_are_rejected(tmp_path: Path) -> None:
    store = _make_consented_store(tmp_path)
    manifest = store.create_snapshot(_sample_world_files(), source_kind="folder", source_label="t")
    entry = manifest.files[0]
    blob = store.blob_path(entry.content_hash)
    outside = tmp_path / "outside.bin"
    outside.write_bytes(blob.read_bytes())
    blob.unlink()
    blob.symlink_to(outside)

    errors = store.verify_snapshot_integrity(manifest.snapshot_id)
    assert errors and "symlink" in errors[0].lower()
    with pytest.raises(IntegrityMismatchError, match="symlink"):
        store.materialize_snapshot_files(manifest.snapshot_id)

    snap_file = store.vault_dir / "snapshots" / f"{manifest.snapshot_id}.json"
    outside_snap = tmp_path / "outside.json"
    outside_snap.write_text(snap_file.read_text(encoding="utf-8"), encoding="utf-8")
    snap_file.unlink()
    snap_file.symlink_to(outside_snap)
    with pytest.raises(UnsafeArchiveError, match="symlink"):
        store.get_snapshot(manifest.snapshot_id)

    dangling_snap = store.vault_dir / "snapshots" / "snap-dangling.json"
    dangling_snap.symlink_to(tmp_path / "does-not-exist.json")
    with pytest.raises(UnsafeArchiveError, match="symlink"):
        store.get_snapshot("snap-dangling")
    with pytest.raises(UnsafeArchiveError, match="symlink"):
        store.verify_snapshot_integrity("snap-dangling")

    dangling_rcpt = store.vault_dir / "receipts" / "rcpt-dangling.json"
    dangling_rcpt.symlink_to(tmp_path / "does-not-exist-rcpt.json")
    with pytest.raises(UnsafeArchiveError, match="symlink"):
        store.get_restore_receipt("rcpt-dangling")

    resolved_escape = tmp_path / "other" / "file.json"
    with pytest.raises(UnsafeArchiveError, match="escapes vault root"):
        store._ensure_no_symlink_escape(resolved_escape)

    symlink_vault = tmp_path / "sym_vault"
    symlink_vault.symlink_to(store.vault_dir)
    sym_store = VaultStore(symlink_vault)
    with pytest.raises(UnsafeArchiveError, match="symlink"):
        sym_store.get_snapshot("snap-absent")
    with pytest.raises(UnsafeArchiveError, match="symlink"):
        sym_store.verify_snapshot_integrity("snap-absent")
    with pytest.raises(UnsafeArchiveError, match="symlink"):
        sym_store.get_restore_receipt("rcpt-absent")
    with pytest.raises(UnsafeArchiveError, match="symlink"):
        sym_store.list_snapshots()
    with pytest.raises(UnsafeArchiveError, match="symlink"):
        sym_store.list_restore_receipts()
    with pytest.raises(UnsafeArchiveError, match="symlink"):
        sym_store.storage_summary()
    with pytest.raises(UnsafeArchiveError, match="symlink"):
        sym_store._ensure_no_symlink_escape(symlink_vault / "blobs" / "aa" / ("a" * 64))

    blobs_link_store = VaultStore(tmp_path / "blobs_link_vault")
    blobs_link_store.consent.record_consent(guardian_confirmed_adult=True, guardian_label="Parent")
    outside_blobs = tmp_path / "outside_blobs"
    outside_blobs.mkdir()
    (blobs_link_store.vault_dir / "blobs").rmdir()
    (blobs_link_store.vault_dir / "blobs").symlink_to(outside_blobs)
    with pytest.raises(UnsafeArchiveError, match="symlink"):
        blobs_link_store._ensure_no_symlink_escape(
            blobs_link_store.vault_dir / "blobs" / "aa" / ("a" * 64)
        )


def test_hidden_dotfiles_and_stray_files_are_ignored(tmp_path: Path) -> None:
    store = _make_consented_store(tmp_path)
    snap = store.create_snapshot(_sample_world_files(), source_kind="folder", source_label="t")
    store.record_restore_receipt(
        snapshot_id=snap.snapshot_id,
        target_kind="folder",
        target_label="Folder",
        target_game_version=None,
        world_ids=["world-alpha"],
        staged_backup_path=None,
    )
    (store.vault_dir / "snapshots" / "._snap-appledouble.json").write_bytes(b"\x00\x05\x16\x07")
    (store.vault_dir / "receipts" / "._rcpt-appledouble.json").write_bytes(b"\x00\x05\x16\x07")
    (store.vault_dir / "blobs" / ".DS_Store").write_bytes(b"junk")
    (store.vault_dir / "blobs" / "not-a-shard").mkdir()
    (store.vault_dir / "blobs" / "not-a-shard" / ("a" * 64)).write_bytes(b"junk")
    shard = store.vault_dir / "blobs" / "ff"
    shard.mkdir(exist_ok=True)
    (shard / ".tmpfile.tmp").write_bytes(b"junk")
    (shard / ("00" + "f" * 62)).write_bytes(b"wrong-shard")

    assert [item.snapshot_id for item in store.list_snapshots()] == [snap.snapshot_id]
    assert len(store.list_restore_receipts()) == 1
    summary = store.storage_summary()
    assert summary["unique_blob_count"] == 4
    assert summary["vault_blob_bytes"] == snap.newly_stored_bytes


def test_verify_snapshot_integrity_rejects_duplicate_relative_paths(tmp_path: Path) -> None:
    store = _make_consented_store(tmp_path)
    manifest = store.create_snapshot(_sample_world_files(), source_kind="folder", source_label="t")
    path = store.vault_dir / "snapshots" / f"{manifest.snapshot_id}.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["files"].append(dict(data["files"][0]))
    path.write_text(json.dumps(data), encoding="utf-8")

    errors = store.verify_snapshot_integrity(manifest.snapshot_id)
    assert errors and "duplicate relative path" in errors[0].lower()
    with pytest.raises(IntegrityMismatchError, match="duplicate relative path"):
        store.materialize_snapshot_files(manifest.snapshot_id)


def test_find_blank_name_world_ids_distinguishes_blank_fallback_from_literal_id(
    tmp_path: Path,
) -> None:
    store = _make_consented_store(tmp_path)
    named_snap = store.create_snapshot(
        _sample_world_files(world_id="w_named", level_name="Castle Oak"),
        source_kind="folder",
        source_label="t",
    )
    # Normal named world takes the zero-blob-I/O fast path.
    with patch("worldchest.vault.store._read_bounded_blob_entry_at") as mocked_read:
        assert store.find_blank_name_world_ids(named_snap) == set()
        mocked_read.assert_not_called()

    # Blank LevelName (with no levelname.txt) falls back to world_id, while literal-ID stays named.
    files = {
        "minecraftWorlds/w_blank/level.dat": _build_level_dat("   "),
        "minecraftWorlds/w_literal/level.dat": _build_level_dat("w_literal"),
        "minecraftWorlds/w_named/level.dat": _build_level_dat("Oak Base"),
        "minecraftWorlds/w_txt_named/level.dat": _build_level_dat("   "),
        "minecraftWorlds/w_txt_named/levelname.txt": b"Saved Title",
    }
    snap = store.create_snapshot(files, source_kind="folder", source_label="t")
    assert store.find_blank_name_world_ids(snap) == {"w_blank"}

    # Missing/corrupt blob during non-verifying audit read is tolerated cleanly.
    blank_entry = next(
        e for e in snap.files if e.relative_path == "minecraftWorlds/w_blank/level.dat"
    )
    store.blob_path(blank_entry.content_hash).unlink()
    assert store.find_blank_name_world_ids(snap) == set()

    # Revoked consent blocks find_blank_name_world_ids.
    store.consent.revoke_consent()
    with pytest.raises(ConsentRequiredError):
        store.find_blank_name_world_ids(snap)


def test_find_corrupt_level_dat_world_ids_flags_unparseable_snapshot_worlds(
    tmp_path: Path,
) -> None:
    store = _make_consented_store(tmp_path)
    files = {
        "minecraftWorlds/w_bad/level.dat": b"corrupt",
        "minecraftWorlds/w_bad/levelname.txt": b"Broken Title",
    }
    snap = store.create_snapshot(files, source_kind="folder", source_label="t")
    assert store.find_corrupt_level_dat_world_ids(snap) == {"w_bad"}

    good = store.create_snapshot(
        {"minecraftWorlds/w_ok/level.dat": _build_level_dat("Fine")},
        source_kind="folder",
        source_label="t",
    )
    assert store.find_corrupt_level_dat_world_ids(good) == set()

    entry = next(e for e in snap.files if e.relative_path.endswith("w_bad/level.dat"))
    store.blob_path(entry.content_hash).unlink()
    with pytest.raises(IntegrityMismatchError, match="could not be read"):
        store.find_corrupt_level_dat_world_ids(snap)

    store.consent.revoke_consent()
    with pytest.raises(ConsentRequiredError):
        store.find_corrupt_level_dat_world_ids(snap)


def test_metadata_blob_scan_enforces_symlinks_non_regular_missing_dir_and_size_bounds(
    tmp_path: Path,
) -> None:
    store = _make_consented_store(tmp_path)
    files = {
        "minecraftWorlds/w_blank/level.dat": _build_level_dat("   "),
        "minecraftWorlds/w_blank/levelname.txt": b"   \n",
    }
    snap = store.create_snapshot(files, source_kind="folder", source_label="t")
    blank_dat_entry = next(e for e in snap.files if e.relative_path.endswith("level.dat"))
    blank_txt_entry = next(e for e in snap.files if e.relative_path.endswith("levelname.txt"))

    # Oversized levelname.txt returns None and must NOT falsely classify world as blank_name.
    with patch("worldchest.vault.store._MAX_LEVELNAME_BYTES", 2):
        assert store.find_blank_name_world_ids(snap) == set()

    # Oversized level.dat returns None without raising.
    with patch("worldchest.vault.store._MAX_LEVEL_DAT_BYTES", 4):
        assert store.find_blank_name_world_ids(snap) == set()

    # Non-regular blob (directory occupying blob path) raises UnsafeArchiveError.
    txt_blob = store.blob_path(blank_txt_entry.content_hash)
    txt_backup = txt_blob.read_bytes()
    txt_blob.unlink()
    txt_blob.mkdir()
    with pytest.raises(UnsafeArchiveError, match="non-regular"):
        store.find_blank_name_world_ids(snap)
    txt_blob.rmdir()

    # Symlinked metadata blob raises UnsafeArchiveError.
    outside_file = tmp_path / "outside.txt"
    outside_file.write_bytes(txt_backup)
    txt_blob.symlink_to(outside_file)
    with pytest.raises(UnsafeArchiveError, match="symlink"):
        store.find_blank_name_world_ids(snap)
    txt_blob.unlink()
    txt_blob.write_bytes(txt_backup)

    # Blob growing on disk past max_bytes after manifest creation is rejected via fstat.
    txt_blob.write_bytes(b" " * 1024)
    with patch("worldchest.vault.store._MAX_LEVELNAME_BYTES", 512):
        assert store.find_blank_name_world_ids(snap) == set()
    txt_blob.write_bytes(txt_backup)

    # Missing blobs directory short-circuits cleanly; symlinked blobs dir raises loudly.
    assert blank_dat_entry.content_hash in {e.content_hash for e in snap.files}

    no_blobs_store = _make_consented_store(tmp_path / "empty_vault")
    blobs_dir = no_blobs_store.vault_dir / "blobs"
    blobs_dir.rmdir()
    assert no_blobs_store.find_blank_name_world_ids(snap) == set()

    outside_blobs = tmp_path / "outside_blobs"
    outside_blobs.mkdir()
    blobs_dir.symlink_to(outside_blobs)
    with pytest.raises(UnsafeArchiveError, match="symlink"):
        no_blobs_store.find_blank_name_world_ids(snap)

    # World with literal ID and no level.dat entry in manifest returns empty set cleanly.
    no_level_dict = json.loads(
        (store.vault_dir / "snapshots" / f"{snap.snapshot_id}.json").read_text(encoding="utf-8")
    )
    no_level_dict["files"] = [
        item for item in no_level_dict["files"] if not item["relative_path"].endswith("level.dat")
    ]
    assert store.find_blank_name_world_ids(SnapshotManifest.from_dict(no_level_dict)) == set()


def test_find_corrupt_level_dat_world_ids_flags_oversized_level_dat(tmp_path: Path) -> None:
    store = _make_consented_store(tmp_path)
    oversized = b"\x00" * (16 * 1024 * 1024 + 9)
    snap = store.create_snapshot(
        {"minecraftWorlds/w_big/level.dat": oversized},
        source_kind="folder",
        source_label="t",
    )
    assert store.find_corrupt_level_dat_world_ids(snap) == {"w_big"}

    # Size mismatch, missing blob, and symlink on oversized blob must still fail loud.
    big_entry = next(e for e in snap.files if e.relative_path.endswith("w_big/level.dat"))
    big_blob = store.blob_path(big_entry.content_hash)
    big_blob.write_bytes(b"short")
    with pytest.raises(IntegrityMismatchError, match="size mismatch"):
        store.find_corrupt_level_dat_world_ids(snap)
    big_blob.unlink()
    with pytest.raises(IntegrityMismatchError, match="could not be read"):
        store.find_corrupt_level_dat_world_ids(snap)
    outside = tmp_path / "outside_big.dat"
    outside.write_bytes(oversized)
    big_blob.symlink_to(outside)
    with pytest.raises(UnsafeArchiveError, match="symlink"):
        store.find_corrupt_level_dat_world_ids(snap)
    big_blob.unlink()

    # Corrupt-candidate blob tampered (expanded/hash mismatch) fails loud.
    tamper_store = _make_consented_store(tmp_path / "tamper")
    tamper_snap = tamper_store.create_snapshot(
        {"minecraftWorlds/w_bad/level.dat": b"corrupt"},
        source_kind="folder",
        source_label="t",
    )
    bad_entry = next(e for e in tamper_snap.files if e.relative_path.endswith("w_bad/level.dat"))
    bad_blob = tamper_store.blob_path(bad_entry.content_hash)
    bad_blob.write_bytes(b"different-bytes")
    with pytest.raises(IntegrityMismatchError, match="size/hash verification"):
        tamper_store.find_corrupt_level_dat_world_ids(tamper_snap)

    # Missing vault/blobs directory itself fails loud for find_corrupt_level_dat_world_ids.
    bad_blob.unlink()
    bad_blob.parent.rmdir()
    (tamper_store.vault_dir / "blobs").rmdir()
    with pytest.raises(IntegrityMismatchError, match="blobs directory is missing"):
        tamper_store.find_corrupt_level_dat_world_ids(tamper_snap)
