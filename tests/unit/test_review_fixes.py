"""Regression tests for PR #71 review findings (concurrency, labels, replace, disclaimer)."""

from __future__ import annotations

import re
import threading
from pathlib import Path
from unittest.mock import patch

import pytest

from worldchest.adapters.adb import FakeAdbDevice, FakeAdbRunner, SubprocessAdbRunner
from worldchest.app.service import WorldChestService, _destination_lock, _timestamp_tag
from worldchest.brand import OFFICIAL_DISCLAIMER
from worldchest.cli import DEFAULT_VAULT_DIR, _format_server_endpoint, main
from worldchest.domain.models import (
    BedrockVersion,
    DeviceAccessError,
    SnapshotNotFoundError,
    WorldChestError,
)
from worldchest.domain.nbt import build_bedrock_level_dat


def _source_dir(tmp_path: Path) -> Path:
    src = tmp_path / "src"
    for wid in ("a", "b"):
        world = src / "minecraftWorlds" / wid
        (world / "db").mkdir(parents=True)
        (world / "level.dat").write_bytes(
            build_bedrock_level_dat(
                level_name=wid,
                min_compatible_version=(1, 21, 0, 0, 0),
                last_opened_version=(1, 21, 0, 0, 0),
                last_played=1_766_700_000,
            )
        )
        (world / "db" / "000005.ldb").write_bytes(wid.encode() * 100)
    return src


def _service(tmp_path: Path) -> WorldChestService:
    service = WorldChestService(tmp_path / "vault")
    service.init_vault()
    service.grant_consent(guardian_confirmed_adult=True, guardian_label="Parent")
    return service


def test_destination_lock_is_shared_per_destination(tmp_path: Path) -> None:
    first = _destination_lock("folder", str(tmp_path / "dest"))
    again = _destination_lock("folder", str(tmp_path / "dest" / ".." / "dest"))
    other = _destination_lock("folder", str(tmp_path / "other"))
    assert first is again
    assert first is not other


def test_concurrent_selective_restores_keep_both_worlds(tmp_path: Path) -> None:
    service = _service(tmp_path)
    snap = service.backup_from_folder(_source_dir(tmp_path))
    dest = tmp_path / "dest"
    errors: list[BaseException] = []

    def restore(world_id: str) -> None:
        try:
            service.restore_snapshot(
                snap.snapshot_id,
                target_kind="folder",
                target_path_or_serial=str(dest),
                world_ids=[world_id],
            )
        except BaseException as exc:
            errors.append(exc)

    threads = [threading.Thread(target=restore, args=(wid,)) for wid in ("a", "b")]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    assert (dest / "minecraftWorlds" / "a" / "level.dat").is_file()
    assert (dest / "minecraftWorlds" / "b" / "level.dat").is_file()


def test_restore_rejects_overlong_target_before_touching_destination(tmp_path: Path) -> None:
    service = _service(tmp_path)
    snap = service.backup_from_folder(_source_dir(tmp_path))
    dest = tmp_path / ("d" * 210)
    with pytest.raises(WorldChestError, match="too long"):
        service.restore_snapshot(
            snap.snapshot_id, target_kind="folder", target_path_or_serial=str(dest)
        )
    assert not dest.exists()


def test_confirm_in_game_load_replace_withdraws_confirmation(tmp_path: Path) -> None:
    service = _service(tmp_path)
    snap = service.backup_from_folder(_source_dir(tmp_path))
    receipt = service.restore_snapshot(
        snap.snapshot_id, target_kind="folder", target_path_or_serial=str(tmp_path / "dest")
    )
    service.confirm_in_game_load(receipt.receipt_id, ["a", "b"])
    merged = service.confirm_in_game_load(receipt.receipt_id, ["a"])
    assert merged.verified_world_ids == ("a", "b")
    replaced = service.confirm_in_game_load(receipt.receipt_id, ["a"], replace=True)
    assert replaced.verified_world_ids == ("a",)


def test_cli_plain_text_output_carries_disclaimer(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    vault = str(tmp_path / "vault")
    assert main(["--vault", vault, "init"]) == 0
    assert OFFICIAL_DISCLAIMER in capsys.readouterr().out
    assert main(["--vault", vault, "status"]) == 0
    status_out = capsys.readouterr().out
    assert status_out.count(OFFICIAL_DISCLAIMER) == 1
    assert main(["--vault", vault, "backup", "--folder", str(tmp_path / "missing")]) != 0
    assert OFFICIAL_DISCLAIMER in capsys.readouterr().err


def test_timestamp_tag_has_microsecond_and_random_hex_uniqueness() -> None:
    first = _timestamp_tag()
    second = _timestamp_tag()
    assert re.fullmatch(r"\d{8}T\d{12}Z-[0-9a-f]{6}", first)
    assert re.fullmatch(r"\d{8}T\d{12}Z-[0-9a-f]{6}", second)
    assert first != second


def test_destination_lock_uses_lexical_normalization_without_resolve(tmp_path: Path) -> None:
    with patch.object(Path, "resolve", side_effect=AssertionError("must not call resolve")):
        first = _destination_lock("folder", str(tmp_path / "dir"))
        second = _destination_lock("folder", f"{tmp_path / 'dir' / 'sub' / '..'}")
    assert first is second


def test_confirm_in_game_load_rejects_empty_additive_and_allows_empty_replace(
    tmp_path: Path,
) -> None:
    service = _service(tmp_path)
    snap = service.backup_from_folder(_source_dir(tmp_path))
    receipt = service.restore_snapshot(
        snap.snapshot_id, target_kind="folder", target_path_or_serial=str(tmp_path / "dest")
    )
    with pytest.raises(ValueError, match="At least one world_id"):
        service.confirm_in_game_load(receipt.receipt_id, [])
    service.confirm_in_game_load(receipt.receipt_id, ["a"])
    cleared = service.confirm_in_game_load(receipt.receipt_id, [], replace=True)
    assert cleared.verified_world_ids == ()


def test_restore_deduplicates_world_ids_rejects_empty_and_reports_unknown_compat(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    service = _service(tmp_path)
    snap = service.backup_from_folder(_source_dir(tmp_path))
    dest = tmp_path / "dest"
    with pytest.raises(ValueError, match="world_ids"):
        service.restore_snapshot(
            snap.snapshot_id,
            target_kind="folder",
            target_path_or_serial=str(dest),
            world_ids=[],
        )
    with patch.object(
        service.vault, "verify_snapshot_integrity", wraps=service.vault.verify_snapshot_integrity
    ) as spy_verify:
        receipt, report = service.restore_snapshot_with_report(
            snap.snapshot_id,
            target_kind="folder",
            target_path_or_serial=str(dest),
            world_ids=["a", "a"],
            verify_integrity=False,
        )
    assert spy_verify.call_count == 0
    assert receipt.world_ids == ("a",)
    assert not report.fully_verified
    assert report.target_version is None

    assert (
        main(
            [
                "--vault",
                str(tmp_path / "vault"),
                "rewind",
                "--snapshot",
                snap.snapshot_id,
                "--folder",
                str(dest),
            ]
        )
        == 0
    )
    rewind_out = capsys.readouterr().out
    assert "Warning:" in rewind_out


def test_export_mcworld_raises_not_found_for_missing_world_id(tmp_path: Path) -> None:
    service = _service(tmp_path)
    snap = service.backup_from_folder(_source_dir(tmp_path))
    with pytest.raises(SnapshotNotFoundError, match="missing-world"):
        service.export_mcworld(snap.snapshot_id, "missing-world", tmp_path / "out.mcworld")


def test_adb_scan_and_restore_check_readiness_case_and_partial_worlds(tmp_path: Path) -> None:
    unauth = FakeAdbDevice(serial="UNAUTH-1", state="unauthorized", files={})
    mixed = FakeAdbDevice(
        serial="OK-1",
        state="device",
        android_release="15",
        minecraft_version="26.70.0",
        files={
            "MinecraftWorlds/w1/level.dat": build_bedrock_level_dat(
                level_name="Valid", min_compatible_version=(26, 70, 0, 0, 0)
            ),
            "minecraftWorlds/partial/levelname.txt": b"no-level-dat",
        },
    )
    runner = FakeAdbRunner([unauth, mixed])
    service = WorldChestService(tmp_path / "vault", adb_runner=runner)
    service.init_vault()
    service.grant_consent(guardian_confirmed_adult=True, guardian_label="Parent")

    with pytest.raises(DeviceAccessError, match="not ready"):
        service.scan_source(source_kind="adb", source_path_or_serial="UNAUTH-1")

    scan = service.scan_source(source_kind="adb", source_path_or_serial="OK-1")
    assert scan["world_count"] == 1

    snap = service.backup_from_folder(_source_dir(tmp_path))
    with pytest.raises(DeviceAccessError, match="not ready"):
        service.restore_snapshot(
            snap.snapshot_id,
            target_kind="adb",
            target_path_or_serial="UNAUTH-1",
            target_version=BedrockVersion.parse("26.70"),
        )


def test_service_uses_adb_path_env_and_cli_handles_blank_vault(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("ADB_PATH", "/custom/bin/adb")
    service = WorldChestService(tmp_path / "vault")
    assert isinstance(service.adb_runner, SubprocessAdbRunner)
    assert service.adb_runner.adb_binary == "/custom/bin/adb"

    monkeypatch.setenv("WORLDCHEST_VAULT", "   ")
    assert main(["status"]) == 0
    assert str(Path(DEFAULT_VAULT_DIR)) in capsys.readouterr().out

    assert main(["--vault", "   ", "init"]) == 1
    assert "must not be empty" in capsys.readouterr().err

    assert _format_server_endpoint(("127.0.0.1", 8765)) == ("http://127.0.0.1:8765/", 8765)
    assert _format_server_endpoint(("localhost", 8765)) == ("http://localhost:8765/", 8765)
    assert _format_server_endpoint(("::1", 8765)) == ("http://[::1]:8765/", 8765)
    all_interfaces = ".".join(("0", "0", "0", "0"))
    with pytest.raises(WorldChestError, match="non-loopback"):
        _format_server_endpoint((all_interfaces, 8765))


def test_destination_lock_unifies_com_mojang_and_minecraft_worlds(tmp_path: Path) -> None:
    parent_lock = _destination_lock("folder", str(tmp_path / "com.mojang"))
    child_lock = _destination_lock("folder", str(tmp_path / "com.mojang" / "minecraftWorlds"))
    lower_lock = _destination_lock("folder", str(tmp_path / "com.mojang" / "minecraftworlds"))
    assert parent_lock is child_lock
    assert parent_lock is lower_lock


def test_cli_downgrade_override_and_argparse_disclaimer(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    vault = tmp_path / "vault"
    src = tmp_path / "src"
    world = src / "minecraftWorlds" / "future"
    world.mkdir(parents=True)
    (world / "level.dat").write_bytes(
        build_bedrock_level_dat(
            level_name="Future",
            min_compatible_version=(27, 0, 0, 0, 0),
        )
    )
    dest = tmp_path / "dest"

    assert main(["--vault", str(vault), "consent", "--adult", "--guardian", "Parent"]) == 0
    capsys.readouterr()
    assert main(["--vault", str(vault), "--json", "backup", "--folder", str(src)]) == 0
    import json

    snap_id = json.loads(capsys.readouterr().out)["data"]["snapshot_id"]

    # Normal compatible restore sets downgrade_override_used=False
    assert (
        main(
            [
                "--vault",
                str(vault),
                "--json",
                "restore",
                "--snapshot",
                snap_id,
                "--folder",
                str(dest),
                "--target-version",
                "27.0",
            ]
        )
        == 0
    )
    normal_data = json.loads(capsys.readouterr().out)["data"]
    assert normal_data["downgrade_override_used"] is False

    # Override restore sets downgrade_override_used=True in JSON and prints Override line in text
    assert (
        main(
            [
                "--vault",
                str(vault),
                "--json",
                "restore",
                "--snapshot",
                snap_id,
                "--folder",
                str(dest),
                "--target-version",
                "26.70",
                "--allow-downgrade",
            ]
        )
        == 0
    )
    override_data = json.loads(capsys.readouterr().out)["data"]
    assert override_data["downgrade_override_used"] is True

    assert (
        main(
            [
                "--vault",
                str(vault),
                "restore",
                "--snapshot",
                snap_id,
                "--folder",
                str(dest),
                "--target-version",
                "26.70",
                "--allow-downgrade",
            ]
        )
        == 0
    )
    override_text = capsys.readouterr().out
    assert "Override:" in override_text
    assert "--allow-downgrade" in override_text

    # Argparse usage errors carry OFFICIAL_DISCLAIMER on stderr and exit 2
    assert main(["--unknown-flag"]) == 2
    err = capsys.readouterr().err
    assert OFFICIAL_DISCLAIMER in err

    assert main(["restore"]) == 2
    sub_err = capsys.readouterr().err
    assert OFFICIAL_DISCLAIMER in sub_err


def test_restore_verifies_snapshot_integrity_only_once(tmp_path: Path) -> None:
    service = _service(tmp_path)
    snap = service.backup_from_folder(_source_dir(tmp_path))
    dest = tmp_path / "dest"
    with patch.object(
        service.vault, "verify_snapshot_integrity", wraps=service.vault.verify_snapshot_integrity
    ) as spy_verify:
        receipt = service.restore_snapshot(
            snap.snapshot_id,
            target_kind="folder",
            target_path_or_serial=str(dest),
            world_ids=["a"],
            verify_integrity=True,
        )
    assert receipt.world_ids == ("a",)
    assert spy_verify.call_count == 1
