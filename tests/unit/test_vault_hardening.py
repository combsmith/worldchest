"""Unit tests for vault security, locking, dirfd anchoring, streaming, and audits."""

from __future__ import annotations

import errno
import hashlib
import json
import os
import stat
import struct
import threading
import time
from pathlib import Path
from unittest.mock import patch

import pytest

from worldchest.domain.models import (
    ConsentRequiredError,
    IntegrityMismatchError,
    SnapshotNotFoundError,
    UnsafeArchiveError,
    WorldChestError,
)
from worldchest.vault import _dirfd
from worldchest.vault.consent import ParentConsentManager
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


def _build_level_dat(level_name: str, *, game_type: int = 0) -> bytes:
    body = b"".join(
        [
            _tag_string("LevelName", level_name),
            _tag_int_list("MinimumCompatibleClientVersion", [1, 21, 70, 0, 0]),
            _tag_int("GameType", game_type),
            _tag_long("LastPlayed", 1700000000),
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
) -> dict[str, bytes]:
    prefix = f"minecraftWorlds/{world_id}"
    return {
        f"{prefix}/level.dat": _build_level_dat(level_name),
        f"{prefix}/levelname.txt": level_name.encode("utf-8"),
        f"{prefix}/db/000001.ldb": ldb_bytes,
        f"{prefix}/db/CURRENT": current_bytes,
    }


def _write_world_tree(root: Path, files: dict[str, bytes]) -> dict[str, Path]:
    paths: dict[str, Path] = {}
    for rel, content in files.items():
        full = root / rel
        full.parent.mkdir(parents=True, exist_ok=True)
        full.write_bytes(content)
        paths[rel] = full
    return paths


def test_revoked_consent_gates_reads_and_verifiers_but_allows_storage_summary(
    tmp_path: Path,
) -> None:
    store = _make_consented_store(tmp_path)
    snap = store.create_snapshot(_sample_world_files(), source_kind="folder", source_label="Local")
    receipt = store.record_restore_receipt(
        snapshot_id=snap.snapshot_id,
        target_kind="folder",
        target_label="Local",
        target_game_version=None,
        world_ids=["world-alpha"],
        staged_backup_path=None,
    )

    store.consent.revoke_consent()

    with pytest.raises(ConsentRequiredError):
        store.list_snapshots()
    with pytest.raises(ConsentRequiredError):
        store.get_snapshot(snap.snapshot_id)
    with pytest.raises(ConsentRequiredError):
        store.verify_snapshot_integrity(snap.snapshot_id)
    with pytest.raises(ConsentRequiredError):
        store.verify_vault_integrity()
    with pytest.raises(ConsentRequiredError):
        store.list_restore_receipts()
    with pytest.raises(ConsentRequiredError):
        store.get_restore_receipt(receipt.receipt_id)

    summary = store.storage_summary()
    assert summary["snapshot_count"] == 1
    assert summary["receipt_count"] == 1
    assert summary["unique_blob_count"] == 4


def test_concurrent_initialize_and_record_consent_preserves_consent(tmp_path: Path) -> None:
    vault_dir = tmp_path / "vault"
    errors: list[BaseException] = []
    barrier = threading.Barrier(2)

    def run_initialize() -> None:
        try:
            manager = ParentConsentManager(vault_dir)
            barrier.wait(timeout=5)
            for _ in range(10):
                manager.initialize()
        except BaseException as exc:
            errors.append(exc)

    def run_record() -> None:
        try:
            manager = ParentConsentManager(vault_dir)
            barrier.wait(timeout=5)
            manager.record_consent(guardian_confirmed_adult=True, guardian_label="Guardian")
        except BaseException as exc:
            errors.append(exc)

    t1 = threading.Thread(target=run_initialize)
    t2 = threading.Thread(target=run_record)
    t1.start()
    t2.start()
    t1.join(timeout=10)
    t2.join(timeout=10)

    assert not errors
    record = ParentConsentManager(vault_dir).get_consent()
    assert record is not None
    assert record.guardian_confirmed_adult is True
    assert record.guardian_label == "Guardian"


def test_vault_lock_is_reentrant_and_rejects_symlink_lock_file(tmp_path: Path) -> None:
    vault_dir = tmp_path / "vault"
    manager = ParentConsentManager(vault_dir)
    with manager.vault_lock(), manager.vault_lock():
        assert vault_dir.is_dir()

    if os.name == "posix":
        lock_file = vault_dir / ".vault.lock"
        outside = tmp_path / "outside.lock"
        outside.write_text("x", encoding="utf-8")
        lock_file.unlink()
        lock_file.symlink_to(outside)
        with pytest.raises(UnsafeArchiveError, match="symlink"), manager.vault_lock():
            pass


def test_concurrent_confirm_worlds_loaded_merges_without_loss(tmp_path: Path) -> None:
    store = _make_consented_store(tmp_path)
    receipt = store.record_restore_receipt(
        snapshot_id="snap-1",
        target_kind="folder",
        target_label="Local",
        target_game_version=None,
        world_ids=["w1", "w2", "w3"],
        staged_backup_path=None,
    )
    errors: list[BaseException] = []
    barrier = threading.Barrier(2)

    def confirm_one(world_id: str) -> None:
        try:
            local_store = VaultStore(store.vault_dir)
            barrier.wait(timeout=5)
            local_store.confirm_worlds_loaded_in_game(receipt.receipt_id, [world_id])
        except BaseException as exc:
            errors.append(exc)

    t1 = threading.Thread(target=confirm_one, args=("w1",))
    t2 = threading.Thread(target=confirm_one, args=("w2",))
    t1.start()
    t2.start()
    t1.join(timeout=10)
    t2.join(timeout=10)

    assert not errors
    final = store.get_restore_receipt(receipt.receipt_id)
    assert final.verified_world_ids == ("w1", "w2")


def test_materialize_reads_manifest_once_and_rejects_mismatched_manifest(
    tmp_path: Path,
) -> None:
    store = _make_consented_store(tmp_path)
    snap1 = store.create_snapshot(
        _sample_world_files(world_id="w1", level_name="One"),
        source_kind="folder",
        source_label="Local",
    )
    snap2 = store.create_snapshot(
        _sample_world_files(world_id="w2", level_name="Two"),
        source_kind="folder",
        source_label="Local",
    )

    with patch.object(VaultStore, "_read_snapshot_at", wraps=store._read_snapshot_at) as spy:
        files = store.materialize_snapshot_files(snap1.snapshot_id)
    assert spy.call_count == 1
    assert any(p.startswith("minecraftWorlds/w1/") for p in files)

    with pytest.raises(WorldChestError, match="does not match"):
        store.materialize_snapshot_files(snap1.snapshot_id, manifest=snap2)

    with pytest.raises(WorldChestError, match="does not match"):
        store.verify_snapshot_integrity(snap1.snapshot_id, _manifest=snap2)


def test_record_restore_receipt_consent_verified_override(tmp_path: Path) -> None:
    store = _make_consented_store(tmp_path)
    store.consent.revoke_consent()

    with pytest.raises(ConsentRequiredError):
        store.record_restore_receipt(
            snapshot_id="snap-1",
            target_kind="folder",
            target_label="Local",
            target_game_version=None,
            world_ids=["w1"],
            staged_backup_path=None,
        )

    receipt = store.record_restore_receipt(
        snapshot_id="snap-1",
        target_kind="folder",
        target_label="Local",
        target_game_version=None,
        world_ids=["w1"],
        staged_backup_path=None,
        _consent_verified=True,
    )
    assert receipt.receipt_id.startswith("rcpt-")
    assert store.storage_summary()["receipt_count"] == 1


@pytest.mark.skipif(os.name != "posix", reason="POSIX dir_fd + O_NOFOLLOW test")
def test_dirfd_rejects_symlink_swaps_and_never_writes_outside_vault(tmp_path: Path) -> None:
    vault_dir = tmp_path / "vault"
    outside_dir = tmp_path / "outside"
    outside_dir.mkdir()
    outside_file = outside_dir / "victim.bin"
    outside_file.write_bytes(b"original")

    store = _make_consented_store(tmp_path)
    snap = store.create_snapshot(_sample_world_files(), source_kind="folder", source_label="Local")
    entry = snap.files[0]

    # Swap shard directory with symlink to outside_dir.
    shard_dir = store.vault_dir / "blobs" / entry.content_hash[:2]
    backup_shard = tmp_path / "backup_shard"
    shard_dir.rename(backup_shard)
    shard_dir.symlink_to(outside_dir)

    with pytest.raises(UnsafeArchiveError, match="symlink"):
        store.create_snapshot(_sample_world_files(), source_kind="folder", source_label="Local")
    assert outside_file.read_bytes() == b"original"

    errors = store.verify_snapshot_integrity(snap.snapshot_id)
    assert errors and "symlink" in errors[0].lower()

    # Restore real shard directory, then swap individual blob with symlink.
    shard_dir.unlink()
    backup_shard.rename(shard_dir)
    blob_path = store.blob_path(entry.content_hash)
    blob_path.unlink()
    blob_path.symlink_to(outside_file)

    with pytest.raises(UnsafeArchiveError, match="symlink"):
        store.create_snapshot(_sample_world_files(), source_kind="folder", source_label="Local")
    assert outside_file.read_bytes() == b"original"

    with pytest.raises(IntegrityMismatchError, match="symlink"):
        store.materialize_snapshot_files(snap.snapshot_id)

    # Swap blobs/ itself with a symlink.
    blobs_dir = vault_dir / "blobs"
    backup_blobs = tmp_path / "backup_blobs"
    blobs_dir.rename(backup_blobs)
    blobs_dir.symlink_to(outside_dir)

    with pytest.raises(UnsafeArchiveError, match="symlink"):
        store.verify_vault_integrity()
    with pytest.raises(UnsafeArchiveError, match="symlink"):
        store.create_snapshot(_sample_world_files(), source_kind="folder", source_label="Local")

    # Direct _dirfd checks: invalid entry name, non-regular file, atomic write symlink guard.
    vfd = _dirfd.open_vault_dir_fd(vault_dir)
    try:
        with pytest.raises(UnsafeArchiveError, match="Invalid"):
            _dirfd.open_subdir_fd(vfd, "../escape")
        with pytest.raises(UnsafeArchiveError, match="Invalid"):
            _dirfd.read_regular_file_at(vfd, "a/b")
        fifo_path = outside_dir / "pipe"
        os.mkfifo(fifo_path)
        ofd = _dirfd.open_dir_fd(outside_dir)
        try:
            with pytest.raises(UnsafeArchiveError, match="non-regular"):
                _dirfd.read_regular_file_at(ofd, "pipe")
            with pytest.raises(UnsafeArchiveError, match="non-regular"):
                _dirfd.store_blob_from_path_at(ofd, fifo_path)
            sym_target = outside_dir / "sym.json"
            sym_target.symlink_to(outside_file)
            with pytest.raises(UnsafeArchiveError, match="symlink"):
                _dirfd.atomic_write_bytes_at(ofd, "sym.json", b"evil")
            assert outside_file.read_bytes() == b"original"
        finally:
            os.close(ofd)
    finally:
        os.close(vfd)


def test_selective_world_backup_validation(tmp_path: Path) -> None:
    store = _make_consented_store(tmp_path)
    files = _sample_world_files(world_id="w1", level_name="One")
    files.update(_sample_world_files(world_id="w2", level_name="Two"))
    files["screenshots/cap.png"] = b"img"

    with pytest.raises(ValueError, match="must not be empty"):
        store.create_snapshot(files, source_kind="folder", source_label="Local", world_ids=[])

    with pytest.raises(WorldChestError, match="Unknown or invalid world ID"):
        store.create_snapshot(
            files, source_kind="folder", source_label="Local", world_ids=["w1", "missing"]
        )

    snap = store.create_snapshot(
        files,
        source_kind="folder",
        source_label="Local",
        include_media=True,
        world_ids=["w2", "w2"],
    )
    assert [w.world_id for w in snap.worlds] == ["w2"]
    rel_paths = {entry.relative_path for entry in snap.files}
    assert all(not p.startswith("minecraftWorlds/w1/") for p in rel_paths)
    assert any(p.startswith("minecraftWorlds/w2/") for p in rel_paths)
    assert "screenshots/cap.png" in rel_paths


def test_create_snapshot_from_paths_matches_bytes_snapshot_and_rejects_symlinks(
    tmp_path: Path,
) -> None:
    src_root = tmp_path / "src"
    large_ldb = os.urandom(140_000)
    raw_files = _sample_world_files(world_id="w1", level_name="Stream World", ldb_bytes=large_ldb)
    raw_files.update(_sample_world_files(world_id="w2", level_name="Skip Me"))
    raw_files["minecraftpe/options.txt"] = b"skip-me"
    path_files = _write_world_tree(src_root, raw_files)

    store_bytes = VaultStore(tmp_path / "vault_bytes")
    store_bytes.consent.record_consent(guardian_confirmed_adult=True, guardian_label="Parent")
    snap_bytes = store_bytes.create_snapshot(
        raw_files,
        source_kind="folder",
        source_label="Source",
        world_ids=["w1"],
    )

    store_paths = VaultStore(tmp_path / "vault_paths")
    store_paths.consent.record_consent(guardian_confirmed_adult=True, guardian_label="Parent")
    snap_paths = store_paths.create_snapshot_from_paths(
        path_files,
        source_kind="folder",
        source_label="Source",
        world_ids=["w1"],
    )

    assert snap_paths.worlds == snap_bytes.worlds
    assert snap_paths.files == snap_bytes.files
    assert snap_paths.total_bytes == snap_bytes.total_bytes
    assert snap_paths.newly_stored_bytes == snap_bytes.newly_stored_bytes
    assert snap_paths.deduplicated_bytes == snap_bytes.deduplicated_bytes

    # Second streaming snapshot deduplicates every blob.
    snap_paths_2 = store_paths.create_snapshot_from_paths(
        path_files,
        source_kind="folder",
        source_label="Source",
        world_ids=["w1"],
    )
    assert snap_paths_2.newly_stored_bytes == 0
    assert snap_paths_2.deduplicated_bytes == snap_paths.total_bytes

    # Symlinked source file is rejected.
    if os.name == "posix":
        secret = tmp_path / "secret.txt"
        secret.write_bytes(b"secret")
        ldb_path = path_files["minecraftWorlds/w1/db/000001.ldb"]
        ldb_path.unlink()
        ldb_path.symlink_to(secret)
        with pytest.raises(UnsafeArchiveError, match="symlink"):
            store_paths.create_snapshot_from_paths(
                path_files,
                source_kind="folder",
                source_label="Evil",
                world_ids=["w1"],
            )


def test_verify_vault_integrity_healthy_and_fault_detection(tmp_path: Path) -> None:
    store = _make_consented_store(tmp_path)
    snap = store.create_snapshot(_sample_world_files(), source_kind="folder", source_label="Local")
    store.record_restore_receipt(
        snapshot_id=snap.snapshot_id,
        target_kind="folder",
        target_label="Local",
        target_game_version=None,
        world_ids=["world-alpha"],
        staged_backup_path=None,
    )

    healthy = store.verify_vault_integrity()
    assert healthy == {
        "ok": True,
        "snapshot_count": 1,
        "verified_snapshots": 1,
        "snapshot_errors": {},
        "receipt_count": 1,
        "receipt_errors": {},
        "blob_count": 4,
        "orphaned_blobs": [],
        "corrupt_blobs": [],
        "misplaced_blobs": [],
    }

    # Add an orphaned valid blob (informational — does not fail ok by itself).
    orphan_data = b"unreferenced-valid-blob"
    orphan_hash = hashlib.sha256(orphan_data).hexdigest()
    orphan_path = store.blob_path(orphan_hash)
    orphan_path.parent.mkdir(parents=True, exist_ok=True)
    orphan_path.write_bytes(orphan_data)

    with_orphan = store.verify_vault_integrity()
    assert with_orphan["ok"] is True
    assert with_orphan["orphaned_blobs"] == [orphan_hash]
    assert with_orphan["blob_count"] == 5

    # Corrupt a referenced blob, add misplaced file, corrupt manifest, corrupt receipt.
    target_hash = snap.files[0].content_hash
    blob_path = store.blob_path(target_hash)
    blob_path.write_bytes(b"corrupted!")
    (store.vault_dir / "blobs" / "not-a-shard").mkdir()
    wrong_shard = store.vault_dir / "blobs" / "ff" / ("00" + "f" * 62)
    wrong_shard.parent.mkdir(parents=True, exist_ok=True)
    wrong_shard.write_bytes(b"wrong")
    (store.vault_dir / "snapshots" / "snap-corrupt.json").write_text("{bad", encoding="utf-8")
    (store.vault_dir / "receipts" / "rcpt-corrupt.json").write_text("[]", encoding="utf-8")
    if os.name == "posix":
        link_blob = store.vault_dir / "blobs" / "aa" / ("aa" + "b" * 62)
        link_blob.parent.mkdir(parents=True, exist_ok=True)
        link_blob.symlink_to(tmp_path / "nowhere")

    report = store.verify_vault_integrity()
    assert report["ok"] is False
    snapshot_errors = report["snapshot_errors"]
    assert isinstance(snapshot_errors, dict)
    assert "snap-corrupt" in snapshot_errors
    assert snap.snapshot_id in snapshot_errors
    receipt_errors = report["receipt_errors"]
    assert isinstance(receipt_errors, dict)
    assert "rcpt-corrupt" in receipt_errors
    corrupt_blobs = report["corrupt_blobs"]
    assert isinstance(corrupt_blobs, list)
    assert target_hash in corrupt_blobs
    misplaced_blobs = report["misplaced_blobs"]
    assert isinstance(misplaced_blobs, list)
    assert "not-a-shard" in misplaced_blobs
    assert f"ff/{'00' + 'f' * 62}" in misplaced_blobs
    if os.name == "posix":
        assert f"aa/{'aa' + 'b' * 62} (symlink)" in misplaced_blobs


def test_verify_vault_integrity_missing_blob_and_nonexistent_snapshot(tmp_path: Path) -> None:
    store = _make_consented_store(tmp_path)
    with pytest.raises(SnapshotNotFoundError):
        store.verify_snapshot_integrity("snap-missing")
    with pytest.raises(SnapshotNotFoundError):
        store.get_snapshot("snap-missing")

    snap = store.create_snapshot(_sample_world_files(), source_kind="folder", source_label="Local")
    store.blob_path(snap.files[0].content_hash).unlink()
    report = store.verify_vault_integrity()
    assert report["ok"] is False
    assert report["verified_snapshots"] == 0
    snapshot_errors = report["snapshot_errors"]
    assert isinstance(snapshot_errors, dict)
    assert snap.snapshot_id in snapshot_errors
    assert any("missing" in err.lower() for err in snapshot_errors[snap.snapshot_id])


def test_dirfd_atomic_write_cleans_temp_on_failure_and_preserves_file(tmp_path: Path) -> None:
    target_dir = tmp_path / "vault"
    fd = _dirfd.open_vault_dir_fd(target_dir, create=True)
    try:
        _dirfd.atomic_write_json_at(fd, "ok.json", {"hello": "world"})
        assert json.loads(_dirfd.read_regular_file_at(fd, "ok.json")) == {"hello": "world"}

        with (
            patch("worldchest.vault._dirfd.os.replace", side_effect=OSError("boom")),
            pytest.raises(OSError, match="boom"),
        ):
            _dirfd.atomic_write_bytes_at(fd, "fail.json", b"{}")
        assert not [name for name in _dirfd.listdir_names_at(fd) if name.endswith(".tmp")]
    finally:
        os.close(fd)


def test_vault_lock_serializes_two_threads_with_distinct_managers(tmp_path: Path) -> None:
    vault_dir = tmp_path / "vault"
    active = 0
    max_active = 0
    guard = threading.Lock()

    def worker() -> None:
        nonlocal active, max_active
        mgr = ParentConsentManager(vault_dir)
        with mgr.vault_lock():
            with guard:
                active += 1
                max_active = max(max_active, active)
            time.sleep(0.03)
            with guard:
                active -= 1

    threads = [threading.Thread(target=worker) for _ in range(3)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=5)
    assert max_active == 1


@pytest.mark.skipif(os.name != "posix", reason="POSIX dir_fd permission and error-path tests")
def test_dirfd_error_paths_and_private_permission_enforcement(tmp_path: Path) -> None:
    regular = tmp_path / "not_a_dir.txt"
    regular.write_text("x", encoding="utf-8")
    with pytest.raises(UnsafeArchiveError, match="non-directory"):
        _dirfd.open_dir_fd(regular)

    sym_dir = tmp_path / "sym_dir"
    sym_dir.symlink_to(tmp_path)
    with pytest.raises(UnsafeArchiveError, match="symlink"):
        _dirfd.open_dir_fd(sym_dir)

    non_private = tmp_path / "non_private"
    non_private_mode = stat.S_IRWXU | stat.S_IRGRP | stat.S_IXGRP
    non_private.mkdir(mode=non_private_mode)
    os.chmod(non_private, non_private_mode)
    with (
        patch("worldchest.vault._dirfd.os.fchmod", side_effect=OSError("EPERM")),
        pytest.raises(WorldChestError, match="Failed to set private permissions"),
    ):
        _dirfd.open_dir_fd(non_private)

    os.chmod(non_private, 0o700)
    with patch("worldchest.vault._dirfd.os.fchmod", side_effect=OSError("EPERM")):
        fd = _dirfd.open_dir_fd(non_private)
    try:
        (non_private / "child_file").write_text("hi", encoding="utf-8")
        with pytest.raises(UnsafeArchiveError, match="non-directory"):
            _dirfd.open_subdir_fd(fd, "child_file")
        with pytest.raises(FileNotFoundError):
            _dirfd.read_regular_file_at(fd, "does_not_exist")
        child_sym = non_private / "child_sym"
        child_sym.symlink_to(regular)
        with pytest.raises(UnsafeArchiveError, match="symlink"):
            _dirfd.read_regular_file_at(fd, "child_sym")
        with pytest.raises(UnsafeArchiveError, match="symlink"):
            _dirfd.store_blob_from_path_at(fd, child_sym)
    finally:
        os.close(fd)

    with (
        patch("worldchest.vault._dirfd.os.open", side_effect=OSError(errno.ELOOP, "ELOOP")),
        pytest.raises(UnsafeArchiveError, match="symlink"),
    ):
        _dirfd.open_dir_fd(non_private)
