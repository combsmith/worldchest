"""Full-stack end-to-end tests for the WorldChest CLI and Android 15 workflows."""

from __future__ import annotations

import json
import subprocess
import sys
import types
import zipfile
from io import BytesIO
from pathlib import Path

import pytest

from worldchest.adapters.adb import FakeAdbDevice, FakeAdbRunner
from worldchest.brand import (
    BRAND_NAME,
    OFFICIAL_DISCLAIMER,
    PUBLISHER_NAME,
    SUPPORT_EMAIL,
    validate_brand_copy,
)
from worldchest.cli import main
from worldchest.domain.models import StorageLocation
from worldchest.domain.nbt import build_bedrock_level_dat, parse_bedrock_level_dat

pytestmark = pytest.mark.e2e


def _as_dict(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    return value


def _as_list(value: object) -> list[object]:
    assert isinstance(value, list)
    return value


def _run_cli_json(
    capsys: pytest.CaptureFixture[str],
    argv: list[str],
    *,
    adb_runner: FakeAdbRunner | None = None,
) -> tuple[int, dict[str, object]]:
    code = main(argv, adb_runner=adb_runner)
    captured = capsys.readouterr()
    assert captured.out.strip(), f"Expected JSON stdout for {argv!r}, stderr={captured.err!r}"
    payload = json.loads(captured.out)
    assert isinstance(payload, dict)
    assert payload["brand"] == BRAND_NAME
    assert payload["publisher"] == PUBLISHER_NAME
    assert payload["support_email"] == SUPPORT_EMAIL
    assert payload["disclaimer"] == OFFICIAL_DISCLAIMER
    return code, payload


def _build_android15_source_files(
    *,
    castle_name: str,
    ldb_bytes: bytes,
    castle_version: tuple[int, int, int, int, int] = (26, 70, 0, 0, 0),
) -> dict[str, bytes]:
    return {
        "minecraftWorlds/castle_oak/level.dat": build_bedrock_level_dat(
            level_name=castle_name,
            min_compatible_version=castle_version,
            last_opened_version=castle_version,
            last_played=1_766_700_000,
        ),
        "minecraftWorlds/castle_oak/db/000005.ldb": ldb_bytes,
        "minecraftWorlds/castle_oak/db/LOCK": b"",
        "minecraftWorlds/-3yMZcw6CwA=/level.dat": build_bedrock_level_dat(
            level_name="Dash World",
            min_compatible_version=(26, 70, 0, 0, 0),
            last_opened_version=(26, 70, 0, 0, 0),
            last_played=1_766_700_100,
        ),
        "minecraftWorlds/-3yMZcw6CwA=/db/000005.ldb": b"DASH-IMMUTABLE-LDB-" * 64,
        "minecraftWorlds/clutter_world/level.dat": build_bedrock_level_dat(
            level_name="My World",
            min_compatible_version=(26, 70, 0, 0, 0),
            last_opened_version=(26, 70, 0, 0, 0),
            last_played=1_766_700_050,
        ),
        "minecraftWorlds/clutter_world/db/000001.ldb": b"tiny",
        "ud0.dat": b"crash-account-metadata",
        "minecraftpe/options.txt": b"gfx_viewdistance:16",
        "resource_packs/paid_pack/manifest.json": b'{"header":{"name":"Paid"}}',
        "entitlement.ent": b"marketplace-license",
        "Screenshots/castle.png": b"png-bytes-sample",
    }


def _build_mcworld_bytes(level_name: str, *, include_excluded: bool = True) -> bytes:
    buf = BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "SampleWorld/level.dat",
            build_bedrock_level_dat(
                level_name=level_name,
                min_compatible_version=(26, 70, 0, 0, 0),
                last_opened_version=(26, 70, 0, 0, 0),
            ),
        )
        zf.writestr("SampleWorld/levelname.txt", level_name)
        zf.writestr("SampleWorld/db/000005.ldb", b"MCWORLD-LDB-CONTENT-" * 32)
        if include_excluded:
            zf.writestr("SampleWorld/db/LOCK", b"lock-bytes")
            zf.writestr("SampleWorld/entitlement.ent", b"entitlement-bytes")
    return buf.getvalue()


def _corrupt_first_ldb_blob(vault_dir: Path, snapshot_id: str) -> Path:
    manifest_path = vault_dir / "snapshots" / f"{snapshot_id}.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    ldb_entry = next(entry for entry in manifest["files"] if entry["is_immutable_ldb"])
    content_hash = str(ldb_entry["content_hash"])
    blob_path = vault_dir / "blobs" / content_hash[:2] / content_hash
    blob_path.write_bytes(b"CORRUPTED-BLOB-DATA")
    return blob_path


def test_full_android15_s22_to_s24_migration_and_rewind_cli(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Functional requirement: Full Android 15 S22 -> S24 migration, LevelDB dedup,
    # non-destructive staging restore, leading-'-' world handling, and confirm-load receipt.
    # Arrange
    vault_dir = tmp_path / "vault"
    shared_ldb = b"IMMUTABLE-LEVELDB-CHUNK-" * 128
    source_device = FakeAdbDevice(
        serial="S22-SRC",
        model="SM-S901U",
        android_release="15",
        minecraft_version="26.70.0",
        storage_location=StorageLocation.EXTERNAL,
        games_locked_owner_only=True,
        files=_build_android15_source_files(castle_name="Castle Oak v1", ldb_bytes=shared_ldb),
    )
    target_device = FakeAdbDevice(
        serial="S24-DST",
        model="SM-S921U",
        android_release="15",
        minecraft_version="26.70.0",
        storage_location=StorageLocation.EXTERNAL,
        games_locked_owner_only=True,
        files={
            "minecraftWorlds/old_placeholder/level.dat": build_bedrock_level_dat(
                level_name="Old Placeholder",
                min_compatible_version=(26, 70, 0, 0, 0),
            )
        },
    )
    runner = FakeAdbRunner([source_device, target_device])

    # Act
    init_code, init_json = _run_cli_json(capsys, ["--vault", str(vault_dir), "--json", "init"])
    consent_code, _ = _run_cli_json(
        capsys,
        [
            "--vault",
            str(vault_dir),
            "--json",
            "consent",
            "--adult",
            "--guardian",
            "Parent Guardian",
        ],
    )
    doctor_code, doctor_json = _run_cli_json(
        capsys,
        ["--vault", str(vault_dir), "--json", "doctor"],
        adb_runner=runner,
    )
    pair_code, pair_json = _run_cli_json(
        capsys,
        [
            "--vault",
            str(vault_dir),
            "pair",
            "--host",
            "192.0.2.10:37099",
            "--code",
            "123456",
            "--connect",
            "192.0.2.10:42011",
            "--json",
        ],
        adb_runner=runner,
    )
    scan_code, scan_json = _run_cli_json(
        capsys,
        ["--vault", str(vault_dir), "--json", "scan", "--adb", "S22-SRC"],
        adb_runner=runner,
    )
    b1_code, b1_json = _run_cli_json(
        capsys,
        [
            "--vault",
            str(vault_dir),
            "--json",
            "backup",
            "--adb",
            "S22-SRC",
            "--note",
            "v1 baseline",
        ],
        adb_runner=runner,
    )

    # Mutate world level.dat on source device while keeping db/000005.ldb identical
    source_device.files["minecraftWorlds/castle_oak/level.dat"] = build_bedrock_level_dat(
        level_name="Castle Oak v2",
        min_compatible_version=(26, 70, 0, 0, 0),
        last_opened_version=(26, 70, 0, 0, 0),
        last_played=1_766_701_000,
    )
    b2_code, b2_json = _run_cli_json(
        capsys,
        ["--vault", str(vault_dir), "--json", "backup", "--adb", "S22-SRC", "--note", "v2 updated"],
        adb_runner=runner,
    )
    snap1_id = str(_as_dict(b1_json["data"])["snapshot_id"])
    snap2_id = str(_as_dict(b2_json["data"])["snapshot_id"])
    verify_code, verify_json = _run_cli_json(
        capsys,
        ["--vault", str(vault_dir), "--json", "verify", "--snapshot", snap1_id],
    )
    restore_code, restore_json = _run_cli_json(
        capsys,
        [
            "--vault",
            str(vault_dir),
            "--json",
            "restore",
            "--snapshot",
            snap1_id,
            "--adb",
            "S24-DST",
        ],
        adb_runner=runner,
    )
    receipt_id = str(_as_dict(restore_json["data"])["receipt_id"])
    confirm_code, confirm_json = _run_cli_json(
        capsys,
        [
            "--vault",
            str(vault_dir),
            "--json",
            "confirm-load",
            "--receipt",
            receipt_id,
            "--world-id",
            "castle_oak",
            "--world-id=-3yMZcw6CwA=",
        ],
    )
    snaps_code, snaps_json = _run_cli_json(
        capsys,
        ["--vault", str(vault_dir), "--json", "snapshots"],
    )
    receipts_code, receipts_json = _run_cli_json(
        capsys,
        ["--vault", str(vault_dir), "--json", "receipts"],
    )

    # Assert
    assert all(
        code == 0
        for code in (
            init_code,
            consent_code,
            doctor_code,
            pair_code,
            scan_code,
            b1_code,
            b2_code,
            verify_code,
            restore_code,
            confirm_code,
            snaps_code,
            receipts_code,
        )
    )
    assert init_json["ok"] is True
    assert len(_as_list(_as_dict(doctor_json["data"])["devices"])) == 2
    assert "connect_output" in _as_dict(pair_json["data"])
    scan_data = _as_dict(scan_json["data"])
    assert scan_data["world_count"] == 3
    assert "clutter_world" in _as_list(scan_data["prunable_world_ids"])
    assert _as_dict(verify_json["data"])["valid"] is True
    assert _as_dict(confirm_json["data"])["verified_world_ids"] == ["-3yMZcw6CwA=", "castle_oak"]
    assert [
        _as_dict(s)["snapshot_id"] for s in _as_list(_as_dict(snaps_json["data"])["snapshots"])
    ] == [
        snap2_id,
        snap1_id,
    ]
    assert [
        _as_dict(r)["receipt_id"] for r in _as_list(_as_dict(receipts_json["data"])["receipts"])
    ] == [receipt_id]

    # Verify (actual vault JSON/blobs on disk + restored device state/level.dat)
    snap2_disk = json.loads((vault_dir / "snapshots" / f"{snap2_id}.json").read_text("utf-8"))
    assert snap2_disk["deduplicated_bytes"] >= len(shared_ldb)
    assert snap2_disk["newly_stored_bytes"] < snap2_disk["total_bytes"]
    kept_paths = {entry["relative_path"] for entry in snap2_disk["files"]}
    assert "ud0.dat" not in kept_paths
    assert "minecraftpe/options.txt" not in kept_paths
    assert "resource_packs/paid_pack/manifest.json" not in kept_paths
    assert "entitlement.ent" not in kept_paths
    assert "minecraftWorlds/castle_oak/db/LOCK" not in kept_paths
    assert "Screenshots/castle.png" not in kept_paths

    assert target_device.force_stopped is True
    staged_keys = list(target_device.staged_games_dirs)
    assert len(staged_keys) == 1
    assert "/files/games_pre_worldchest_" in staged_keys[0]
    assert (
        "minecraftWorlds/old_placeholder/level.dat"
        in target_device.staged_games_dirs[staged_keys[0]]
    )

    assert "minecraftWorlds/-3yMZcw6CwA=/level.dat" in target_device.files
    assert "ud0.dat" not in target_device.files
    assert "minecraftpe/options.txt" not in target_device.files
    assert "resource_packs/paid_pack/manifest.json" not in target_device.files
    assert "entitlement.ent" not in target_device.files
    restored_nbt = parse_bedrock_level_dat(
        target_device.files["minecraftWorlds/castle_oak/level.dat"]
    )
    assert restored_nbt["LevelName"] == "Castle Oak v1"

    receipt_disk = json.loads((vault_dir / "receipts" / f"{receipt_id}.json").read_text("utf-8"))
    assert receipt_disk["verified_world_ids"] == ["-3yMZcw6CwA=", "castle_oak"]
    assert receipt_disk["staged_backup_path"] == staged_keys[0]

    # Cleanup handled automatically by pytest tmp_path


def test_mcworld_roundtrip_and_local_folder_backup_rewind(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Functional requirement: .mcworld import/export round-trip strips crash/lock/entitlement
    # files and preserves valid binary level.dat; local folder backup & rewind alias work cleanly.
    # Arrange
    vault_dir = tmp_path / "vault"
    monkeypatch.setenv("WORLDCHEST_VAULT", str(vault_dir))
    archive_path = tmp_path / "island.mcworld"
    archive_path.write_bytes(_build_mcworld_bytes("Sky Island", include_excluded=True))
    exported_path = tmp_path / "exported" / "sky_island.mcworld"

    source_folder = tmp_path / "source_mojang"
    castle_dir = source_folder / "minecraftWorlds" / "folder_world"
    (castle_dir / "db").mkdir(parents=True)
    (castle_dir / "level.dat").write_bytes(
        build_bedrock_level_dat(
            level_name="Meadow Base",
            min_compatible_version=(26, 70, 0, 0, 0),
        )
    )
    (castle_dir / "db" / "000002.ldb").write_bytes(b"FOLDER-LDB-DATA")
    (source_folder / "Screenshots").mkdir(parents=True)
    (source_folder / "Screenshots" / "base.png").write_bytes(b"shot-bytes")
    restore_folder = tmp_path / "target_mojang"

    # Act
    assert main(["init"]) == 0
    assert main(["consent", "--adult", "--guardian", "Folder Guardian"]) == 0
    capsys.readouterr()

    import_code = main(
        ["import-mcworld", str(archive_path), "--world-id", "sky_island", "--note", "imp"]
    )
    import_out = capsys.readouterr().out
    assert import_code == 0
    assert "Imported .mcworld snapshot" in import_out

    snaps_code, snaps_json = _run_cli_json(capsys, ["--json", "snapshots"])
    assert snaps_code == 0
    snapshots = _as_list(_as_dict(snaps_json["data"])["snapshots"])
    imported_snap_id = str(_as_dict(snapshots[0])["snapshot_id"])

    export_code = main(
        [
            "export-mcworld",
            "--snapshot",
            imported_snap_id,
            "--world-id",
            "sky_island",
            "--output",
            str(exported_path),
        ]
    )
    export_out = capsys.readouterr().out
    assert export_code == 0
    assert str(exported_path) in export_out

    scan_code = main(["scan", "--folder", str(source_folder)])
    scan_out = capsys.readouterr().out
    assert scan_code == 0
    assert "Meadow Base" in scan_out

    backup_code, backup_json = _run_cli_json(
        capsys,
        [
            "--json",
            "backup",
            "--folder",
            str(source_folder),
            "--include-media",
            "--source-version",
            "26.70.0",
            "--note",
            "with screenshots",
        ],
    )
    assert backup_code == 0
    folder_snap_id = str(_as_dict(backup_json["data"])["snapshot_id"])

    rewind_code = main(
        [
            "rewind",
            "--snapshot",
            folder_snap_id,
            "--folder",
            str(restore_folder),
            "--target-version",
            "26.70.0",
        ]
    )
    rewind_out = capsys.readouterr().out
    assert rewind_code == 0
    assert "Restore complete:" in rewind_out

    # Verify (actual exported ZIP and restored folder on disk)
    assert exported_path.is_file()
    with zipfile.ZipFile(exported_path, mode="r") as zf:
        names = set(zf.namelist())
        assert "level.dat" in names
        assert "db/000005.ldb" in names
        assert "db/LOCK" not in names
        assert "entitlement.ent" not in names
        parsed_exported = parse_bedrock_level_dat(zf.read("level.dat"))
        assert parsed_exported["LevelName"] == "Sky Island"

    restored_level = restore_folder / "minecraftWorlds" / "folder_world" / "level.dat"
    assert restored_level.is_file()
    assert parse_bedrock_level_dat(restored_level.read_bytes())["LevelName"] == "Meadow Base"
    assert (restore_folder / "Screenshots" / "base.png").read_bytes() == b"shot-bytes"

    # Also verify human-readable snapshots/receipts/verify outputs
    assert main(["snapshots"]) == 0
    assert main(["receipts"]) == 0
    assert main(["verify", "--snapshot", folder_snap_id]) == 0
    text_out = capsys.readouterr().out
    assert imported_snap_id in text_out
    assert f"Snapshot {folder_snap_id} verified OK." in text_out

    # Cleanup handled automatically by pytest tmp_path


def test_error_exit_codes_and_authorization_boundaries(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Functional requirement: Consent gate (exit 2), downgrade gate (exit 3),
    # blob corruption gate (exit 4), ADB unauthorized/Auto Blocker gate (exit 5),
    # and mandatory brand disclosures on status, --help, and error JSON envelopes.
    # Arrange
    vault_dir = tmp_path / "vault"
    folder = tmp_path / "mojang"
    wdir = folder / "minecraftWorlds" / "future_world"
    (wdir / "db").mkdir(parents=True)
    (wdir / "level.dat").write_bytes(
        build_bedrock_level_dat(
            level_name="Future Build",
            min_compatible_version=(27, 0, 0, 0, 0),
            last_opened_version=(27, 0, 0, 0, 0),
        )
    )
    (wdir / "db" / "000005.ldb").write_bytes(b"FUTURE-LDB-BYTES-" * 32)

    older_target = FakeAdbDevice(
        serial="S24-OLD",
        model="SM-S921U",
        android_release="15",
        minecraft_version="26.70.0",
        storage_location=StorageLocation.EXTERNAL,
        games_locked_owner_only=True,
        files={
            "minecraftWorlds/keep_me/level.dat": build_bedrock_level_dat(
                level_name="Keep Me",
                min_compatible_version=(26, 70, 0, 0, 0),
            )
        },
    )
    unauth_device = FakeAdbDevice(serial="S22-LOCKED", state="unauthorized", model="SM-S901U")
    runner = FakeAdbRunner([older_target, unauth_device])

    # Act & Assert: --help and status carry mandatory disclosures and pass brand compliance
    help_code = main(["--help"])
    help_out = capsys.readouterr().out
    assert help_code == 0
    assert validate_brand_copy(help_out, require_publisher_contact=True) == []

    status_code = main(["--vault", str(vault_dir), "status"])
    status_out = capsys.readouterr().out
    assert status_code == 0
    assert validate_brand_copy(status_out, require_publisher_contact=True) == []
    assert "Not granted" in status_out

    # Empty snapshots / receipts and missing ADB devices return 0 cleanly
    assert main(["--vault", str(vault_dir), "snapshots"]) == 0
    assert main(["--vault", str(vault_dir), "receipts"]) == 0
    assert main(["--vault", str(vault_dir), "doctor"], adb_runner=FakeAdbRunner([])) == 0
    empty_out = capsys.readouterr().out
    assert "No snapshots found" in empty_out
    assert "No restore receipts found" in empty_out
    assert "No Android devices detected" in empty_out

    # Exit 2: backup before adult consent creates zero snapshots on disk
    unconsented_code, unconsented_json = _run_cli_json(
        capsys,
        ["--vault", str(vault_dir), "--json", "backup", "--folder", str(folder)],
    )
    assert unconsented_code == 2
    assert unconsented_json["ok"] is False
    assert _as_dict(unconsented_json["error"])["type"] == "ConsentRequiredError"
    assert (
        not (vault_dir / "snapshots").exists()
        or list((vault_dir / "snapshots").glob("*.json")) == []
    )

    # Grant consent, check text status, then revoke -> Exit 2 again
    assert main(["--vault", str(vault_dir), "consent", "--adult", "--guardian", "Alex Parent"]) == 0
    assert main(["--vault", str(vault_dir), "status"]) == 0
    assert "Alex Parent" in capsys.readouterr().out
    assert main(["--vault", str(vault_dir), "consent", "--revoke"]) == 0
    capsys.readouterr()
    revoked_code = main(["--vault", str(vault_dir), "backup", "--folder", str(folder)])
    revoked_err = capsys.readouterr().err
    assert revoked_code == 2
    assert "Error:" in revoked_err

    # Re-grant consent and create snapshot of Bedrock 27.0.0 world
    assert main(["--vault", str(vault_dir), "consent", "--adult", "--guardian", "Alex Parent"]) == 0
    capsys.readouterr()
    b_code, b_json = _run_cli_json(
        capsys,
        ["--vault", str(vault_dir), "--json", "backup", "--folder", str(folder)],
    )
    assert b_code == 0
    snap_id = str(_as_dict(b_json["data"])["snapshot_id"])

    # Exit 5: unauthorized (Auto Blocker) device fails backup and warns in doctor
    assert (
        main(["--vault", str(vault_dir), "doctor", "--serial", "S22-LOCKED"], adb_runner=runner)
        == 0
    )
    doc_out = capsys.readouterr().out
    assert "Auto Blocker" in doc_out
    unauth_code = main(
        ["--vault", str(vault_dir), "backup", "--adb", "S22-LOCKED"],
        adb_runner=runner,
    )
    assert unauth_code == 5
    capsys.readouterr()

    # Exit 3: restoring 27.0.0 world onto 26.70.0 target fails and leaves target untouched
    incompat_code, incompat_json = _run_cli_json(
        capsys,
        ["--vault", str(vault_dir), "--json", "restore", "--snapshot", snap_id, "--adb", "S24-OLD"],
        adb_runner=runner,
    )
    assert incompat_code == 3
    assert _as_dict(incompat_json["error"])["type"] == "VersionIncompatibleError"
    assert "minecraftWorlds/keep_me/level.dat" in older_target.files
    assert older_target.staged_games_dirs == {}

    # Override intentionally with --allow-downgrade
    override_code = main(
        [
            "--vault",
            str(vault_dir),
            "restore",
            "--snapshot",
            snap_id,
            "--adb",
            "S24-OLD",
            "--allow-downgrade",
        ],
        adb_runner=runner,
    )
    assert override_code == 0
    capsys.readouterr()
    assert "minecraftWorlds/future_world/level.dat" in older_target.files

    # Exit 4: corrupting a stored blob causes verify AND restore to fail before touching target
    clean_target = FakeAdbDevice(
        serial="S24-CLEAN",
        minecraft_version="27.0.0",
        files={
            "minecraftWorlds/untouched/level.dat": build_bedrock_level_dat(
                level_name="Untouched",
                min_compatible_version=(27, 0, 0, 0, 0),
            )
        },
    )
    corrupt_runner = FakeAdbRunner([clean_target])
    corrupted_blob = _corrupt_first_ldb_blob(vault_dir, snap_id)
    assert corrupted_blob.read_bytes() == b"CORRUPTED-BLOB-DATA"

    verify_json_code, verify_json = _run_cli_json(
        capsys,
        ["--vault", str(vault_dir), "--json", "verify", "--snapshot", snap_id],
    )
    assert verify_json_code == 4
    assert verify_json["ok"] is False
    verify_data = _as_dict(verify_json["data"])
    assert verify_data["valid"] is False
    assert len(_as_list(verify_data["errors"])) >= 1

    verify_text_code = main(["--vault", str(vault_dir), "verify", "--snapshot", snap_id])
    verify_err = capsys.readouterr().err
    assert verify_text_code == 4
    assert "failed integrity check" in verify_err

    restore_corrupt_code = main(
        ["--vault", str(vault_dir), "restore", "--snapshot", snap_id, "--adb", "S24-CLEAN"],
        adb_runner=corrupt_runner,
    )
    assert restore_corrupt_code == 4
    capsys.readouterr()
    assert "minecraftWorlds/untouched/level.dat" in clean_target.files
    assert clean_target.staged_games_dirs == {}

    # Exit 1: validation and missing-snapshot errors
    assert main(["--vault", str(vault_dir), "consent", "--adult"]) == 1
    assert main(["--vault", str(vault_dir), "consent", "--revoke", "--guardian", "Nope"]) == 1
    assert (
        main(
            [
                "--vault",
                str(vault_dir),
                "backup",
                "--adb",
                "S24-CLEAN",
                "--source-version",
                "26.70.0",
            ],
            adb_runner=corrupt_runner,
        )
        == 1
    )
    assert main(["--vault", str(vault_dir), "verify", "--snapshot", "snap-does-not-exist"]) == 1
    capsys.readouterr()


def test_module_entrypoint_and_adb_path_env(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Functional requirement: `python -m worldchest` entry point works and ADB_PATH is respected.
    # Arrange
    vault_dir = tmp_path / "env_vault"
    missing_adb = tmp_path / "nonexistent-adb"
    monkeypatch.setenv("ADB_PATH", str(missing_adb))

    # Act
    doctor_code = main(["--vault", str(vault_dir), "doctor"])
    doctor_err = capsys.readouterr().err
    proc = subprocess.run(
        [sys.executable, "-m", "worldchest", "--vault", str(vault_dir), "--json", "status"],
        capture_output=True,
        text=True,
        check=False,
    )

    # Assert
    assert doctor_code == 5
    assert "ADB binary not found" in doctor_err
    assert proc.returncode == 0
    payload = json.loads(proc.stdout)
    assert payload["ok"] is True
    assert payload["disclaimer"] == OFFICIAL_DISCLAIMER
    assert _as_dict(payload["data"])["vault_dir"] == str(vault_dir)
    assert not (vault_dir / "vault.json").exists()


def test_serve_command_starts_and_stops_cleanly(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Functional requirement: `serve` launches the localhost companion server, prints
    # mandatory disclosures and URL, and closes cleanly on KeyboardInterrupt.
    # Arrange
    vault_dir = tmp_path / "serve_vault"
    events: list[str] = []

    class _FakeServer:
        def __init__(self, host: str, port: int) -> None:
            self.server_address = (host, port)

        def serve_forever(self) -> None:
            events.append("serve")
            raise KeyboardInterrupt

        def server_close(self) -> None:
            events.append("close")

    def _fake_create_server(
        service: object, *, host: str = "127.0.0.1", port: int = 8765
    ) -> tuple[_FakeServer, str]:
        _ = service
        events.append(f"create:{host}:{port}")
        return _FakeServer(host, port), "secret-csrf-token-must-not-print"

    class _FakeWebServerModule(types.ModuleType):
        create_server: object

    fake_module = _FakeWebServerModule("worldchest.web.server")
    fake_module.create_server = _fake_create_server
    monkeypatch.setitem(sys.modules, "worldchest.web.server", fake_module)

    # Act
    text_code = main(["--vault", str(vault_dir), "serve", "--port", "8799"])
    text_out = capsys.readouterr().out
    json_code, json_payload = _run_cli_json(
        capsys,
        ["--vault", str(vault_dir), "--json", "serve", "--port", "8799"],
    )

    # Assert
    assert text_code == 0
    assert json_code == 0
    assert validate_brand_copy(text_out, require_publisher_contact=True) == []
    assert "http://127.0.0.1:8799/" in text_out
    assert "secret-csrf-token-must-not-print" not in text_out
    assert "secret-csrf-token-must-not-print" not in json.dumps(json_payload)
    assert json_payload["ok"] is True
    assert _as_dict(json_payload["data"])["url"] == "http://127.0.0.1:8799/"
    assert events == [
        "create:127.0.0.1:8799",
        "serve",
        "close",
        "create:127.0.0.1:8799",
        "serve",
        "close",
    ]
    # Also verify invalid CLI flags return exit code 2 cleanly without escaping SystemExit
    assert main(["--unknown-flag"]) == 2
    capsys.readouterr()


def test_selective_rewind_preserves_unselected_sibling_worlds_cli(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Functional requirement: Selective rewind with --world-id restores only the chosen world
    # while leaving untouched sibling worlds intact and visible in minecraftWorlds/.
    vault_dir = tmp_path / "vault"
    folder = tmp_path / "com.mojang"
    w1_dir = folder / "minecraftWorlds" / "w1"
    w2_dir = folder / "minecraftWorlds" / "w2"
    w1_dir.mkdir(parents=True)
    w2_dir.mkdir(parents=True)
    w1_v1 = build_bedrock_level_dat(level_name="W1 v1", min_compatible_version=(26, 70, 0, 0, 0))
    w1_v2 = build_bedrock_level_dat(level_name="W1 v2", min_compatible_version=(26, 70, 0, 0, 0))
    w2_v1 = build_bedrock_level_dat(level_name="W2 v1", min_compatible_version=(26, 70, 0, 0, 0))
    w2_v2 = build_bedrock_level_dat(level_name="W2 v2", min_compatible_version=(26, 70, 0, 0, 0))
    (w1_dir / "level.dat").write_bytes(w1_v1)
    (w2_dir / "level.dat").write_bytes(w2_v1)

    assert main(["--vault", str(vault_dir), "consent", "--adult", "--guardian", "Parent"]) == 0
    capsys.readouterr()
    b_code, b_json = _run_cli_json(
        capsys, ["--vault", str(vault_dir), "--json", "backup", "--folder", str(folder)]
    )
    assert b_code == 0
    snap_id = str(_as_dict(b_json["data"])["snapshot_id"])

    (w1_dir / "level.dat").write_bytes(w1_v2)
    (w2_dir / "level.dat").write_bytes(w2_v2)

    r_code, r_json = _run_cli_json(
        capsys,
        [
            "--vault",
            str(vault_dir),
            "--json",
            "rewind",
            "--snapshot",
            snap_id,
            "--folder",
            str(folder),
            "--world-id",
            "w1",
        ],
    )
    assert r_code == 0
    assert _as_dict(r_json["data"])["world_ids"] == ["w1"]
    assert (w1_dir / "level.dat").read_bytes() == w1_v1
    assert (w2_dir / "level.dat").read_bytes() == w2_v2
