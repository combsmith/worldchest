"""Regression tests for PR #71 review findings (concurrency, labels, replace, disclaimer)."""

from __future__ import annotations

import threading
from pathlib import Path

import pytest

from worldchest.app.service import WorldChestService, _destination_lock
from worldchest.brand import OFFICIAL_DISCLAIMER
from worldchest.cli import main
from worldchest.domain.models import WorldChestError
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
    assert main(["--vault", vault, "backup", "--folder", str(tmp_path / "missing")]) != 0
    assert OFFICIAL_DISCLAIMER in capsys.readouterr().err
