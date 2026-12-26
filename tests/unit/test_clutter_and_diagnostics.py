"""Unit tests for dataExtractionRules, clutter analysis, skip telemetry, and inspection."""

from __future__ import annotations

import os
import stat
from pathlib import Path
from unittest.mock import patch

import pytest

from worldchest.adapters.adb import (
    AdbDeviceAdapter,
    FakeAdbDevice,
    FakeAdbRunner,
    _parse_data_extraction_rules,
    _parse_dumpsys,
)
from worldchest.adapters.filesystem import (
    _MAX_LEVEL_DAT_BYTES,
    _MAX_LEVELNAME_BYTES,
    FilesystemWorldAdapter,
    _read_regular_file_nofollow,
)
from worldchest.app.service import WorldChestService
from worldchest.domain.compatibility import (
    UnreadableWorldDir,
    WorldClutterFinding,
    analyze_clutter,
    find_prunable_worlds,
)
from worldchest.domain.filter import summarize_skipped_paths
from worldchest.domain.models import (
    BedrockVersion,
    DeviceAccessError,
    DeviceDiagnosis,
    GameMode,
    StorageLocation,
    UnsafeArchiveError,
    WorldMetadata,
)
from worldchest.domain.nbt import build_bedrock_level_dat


def _make_world(
    world_id: str,
    level_name: str,
    *,
    total_bytes: int = 1_000_000,
    is_default_my_world: bool = False,
    last_played_epoch: int | None = 1_766_700_000,
) -> WorldMetadata:
    return WorldMetadata(
        world_id=world_id,
        level_name=level_name,
        min_compatible_version=BedrockVersion((26, 70, 0, 0, 0)),
        last_opened_version=BedrockVersion((26, 70, 0, 0, 0)),
        last_played_epoch=last_played_epoch,
        game_mode=GameMode.SURVIVAL,
        total_bytes=total_bytes,
        file_count=3,
        ldb_file_count=1,
        is_default_my_world=is_default_my_world,
        has_experimental_flags=False,
    )


def _write_file(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


@pytest.mark.parametrize(
    ("dumpsys_text", "expected"),
    [
        ("    dataExtractionRules=@xml/data_extraction_rules\n", "@xml/data_extraction_rules"),
        ("    dataExtractionRules = 0x7f130001, flags=[ ]\n", "0x7f130001"),
        ("    [dataExtractionRules=@xml/rules]\n", "@xml/rules"),
        ("    dataExtractionRules=null\n", None),
        ("    dataExtractionRules=NULL\n", None),
        ("    flags=[ HAS_CODE ALLOW_CLEAR_USER_DATA ]\n", None),
        ("Unable to find package: com.mojang.minecraftpe\n", None),
    ],
)
def test_parse_data_extraction_rules(dumpsys_text: str, expected: str | None) -> None:
    assert _parse_data_extraction_rules(dumpsys_text) == expected


def test_device_diagnosis_data_extraction_rules_and_dumpsys_tuple() -> None:
    device = FakeAdbDevice(
        serial="SM-S921U-01",
        data_extraction_rules="@xml/data_extraction_rules",
    )
    missing_pkg = FakeAdbDevice(
        serial="SM-S921U-02",
        minecraft_installed=False,
        data_extraction_rules="@xml/ignored_when_uninstalled",
    )
    unauth = FakeAdbDevice(
        serial="SM-S921U-03",
        state="unauthorized",
        data_extraction_rules="@xml/ignored_when_unauth",
    )
    null_rules = FakeAdbDevice(
        serial="SM-S921U-04",
        data_extraction_rules="null",
    )
    runner = FakeAdbRunner([device, missing_pkg, unauth, null_rules])
    adapter = AdbDeviceAdapter(runner)

    diag = adapter.diagnose_device("SM-S921U-01")
    assert diag.data_extraction_rules == "@xml/data_extraction_rules"
    assert diag.to_dict()["data_extraction_rules"] == "@xml/data_extraction_rules"

    diag_missing = adapter.diagnose_device("SM-S921U-02")
    assert diag_missing.data_extraction_rules is None
    assert diag_missing.to_dict()["data_extraction_rules"] is None

    diag_unauth = adapter.diagnose_device("SM-S921U-03")
    assert diag_unauth.data_extraction_rules is None

    diag_null = adapter.diagnose_device("SM-S921U-04")
    assert diag_null.data_extraction_rules is None

    dumpsys_res = runner.run(
        ["-s", "SM-S921U-01", "shell", "dumpsys package com.mojang.minecraftpe"]
    )
    parsed = _parse_dumpsys(dumpsys_res.stdout.decode("utf-8"))
    assert len(parsed) == 3
    assert parsed[0] is True
    assert parsed[2] is False

    default_diag = DeviceDiagnosis(
        serial="POS-1",
        state="device",
        model="Tab",
        android_release="15",
        minecraft_installed=True,
        minecraft_version=BedrockVersion((26, 70, 0, 0, 0)),
        allow_backup_flag=False,
        storage_location=StorageLocation.EXTERNAL,
        external_worlds_readable=True,
        world_count=1,
    )
    assert default_diag.data_extraction_rules is None
    assert default_diag.to_dict()["data_extraction_rules"] is None


def test_analyze_clutter_covers_all_six_flags_and_preserves_prunable() -> None:
    worlds = [
        _make_world("w_clean", "Unique Castle", total_bytes=900_000),
        _make_world(
            "w_default_dup_tiny",
            "My World",
            total_bytes=128_000,
            is_default_my_world=True,
            last_played_epoch=10,
        ),
        _make_world(
            "w_default_dup_big",
            "  my world  ",
            total_bytes=800_000,
            is_default_my_world=True,
        ),
        _make_world("w_blank_a", "   ", total_bytes=700_000),
        _make_world("w_blank_b", "", total_bytes=524_288),
        _make_world("w_dup_1", "Sky Base", total_bytes=600_000),
        _make_world("w_dup_2", "sky base", total_bytes=524_289),
    ]
    unreadable = [
        UnreadableWorldDir(
            world_id="w_missing",
            reason="missing_level_dat",
            detail="Missing level.dat",
            total_bytes=1024,
        ),
        UnreadableWorldDir(
            world_id="w_corrupt",
            reason="corrupt_level_dat",
            detail="header is truncated",
            total_bytes=2048,
        ),
    ]

    findings = analyze_clutter(worlds, unreadable_worlds=unreadable)
    by_id = {finding.world_id: finding for finding in findings}

    assert [f.world_id for f in findings] == sorted(by_id)
    assert "w_clean" not in by_id
    assert by_id["w_default_dup_tiny"].flags == ("default_name", "duplicate_name", "tiny_save")
    assert by_id["w_default_dup_big"].flags == ("default_name", "duplicate_name")
    assert by_id["w_blank_a"].flags == ("blank_name",)
    assert by_id["w_blank_b"].flags == ("blank_name", "tiny_save")
    assert by_id["w_dup_1"].flags == ("duplicate_name",)
    assert by_id["w_dup_2"].flags == ("duplicate_name",)
    assert by_id["w_missing"].flags == ("missing_level_dat",)
    assert by_id["w_missing"].level_name == ""
    assert by_id["w_missing"].to_dict() == {
        "world_id": "w_missing",
        "level_name": "",
        "total_bytes": 1024,
        "flags": ["missing_level_dat"],
        "detail": "Missing level.dat",
    }
    assert by_id["w_corrupt"].flags == ("corrupt_level_dat",)
    assert by_id["w_corrupt"].detail == "header is truncated"

    prunable = find_prunable_worlds(worlds)
    assert [w.world_id for w in prunable] == ["w_default_dup_tiny"]


def test_clutter_dataclasses_and_threshold_validation() -> None:
    entry = UnreadableWorldDir("bad1", "missing_level_dat", "nope", 50)
    assert entry.to_dict() == {
        "world_id": "bad1",
        "reason": "missing_level_dat",
        "detail": "nope",
        "total_bytes": 50,
    }
    with pytest.raises(ValueError, match="world_id"):
        UnreadableWorldDir("   ", "missing_level_dat")
    with pytest.raises(ValueError, match="reason"):
        UnreadableWorldDir("w1", "other_reason")
    with pytest.raises(ValueError, match="total_bytes"):
        UnreadableWorldDir("w1", "corrupt_level_dat", total_bytes=-1)
    with pytest.raises(ValueError, match="total_bytes"):
        UnreadableWorldDir("w1", "corrupt_level_dat", total_bytes=True)

    with pytest.raises(ValueError, match="world_id"):
        WorldClutterFinding("", "Name", 10, ("tiny_save",))
    with pytest.raises(ValueError, match="total_bytes"):
        WorldClutterFinding("w1", "Name", -5, ("tiny_save",))
    with pytest.raises(ValueError, match="flag"):
        WorldClutterFinding("w1", "Name", 10, ("not_a_real_flag",))

    with pytest.raises(ValueError, match="tiny_save_max_bytes"):
        analyze_clutter([], tiny_save_max_bytes=-1)
    with pytest.raises(ValueError, match="tiny_save_max_bytes"):
        analyze_clutter([], tiny_save_max_bytes=False)


def test_summarize_skipped_paths_groups_categories_and_respects_include_media() -> None:
    entries = [
        ("minecraftWorlds/W1/level.dat", 100),
        ("minecraftWorlds/W1/ud123.dat", 20),
        ("minecraftpe/options.txt", 30),
        ("minecraftWorlds/W1/archive.zip", 40),
        ("minecraftWorlds/W1/db/000002.ent", 50),
        ("resource_packs/rp1/manifest.json", 60),
        ("minecraftWorlds/W1/db/LOCK", 5),
        ("Screenshots/shot1.png", 200),
        ("Screenshots/shot2.png", 300),
        ("custom_skins/alex.png", 70),
        ("misc/notes.txt", 15),
    ]

    skipped_default = summarize_skipped_paths(entries, include_media=False)
    assert list(skipped_default) == sorted(skipped_default)
    assert skipped_default["crash_account_file"]["count"] == 1
    assert skipped_default["crash_account_file"]["bytes"] == 20
    assert skipped_default["crash_settings_dir"]["bytes"] == 30
    assert skipped_default["excluded_archive"]["bytes"] == 40
    assert skipped_default["excluded_entitlement"]["bytes"] == 50
    assert skipped_default["excluded_mojang_asset"]["bytes"] == 60
    assert skipped_default["excluded_lock_file"]["bytes"] == 5
    assert skipped_default["screenshot"]["count"] == 2
    assert skipped_default["screenshot"]["bytes"] == 500
    assert skipped_default["custom_skin"]["bytes"] == 70
    assert skipped_default["unrecognized_path"]["bytes"] == 15

    skipped_with_media = summarize_skipped_paths(entries, include_media=True)
    assert "screenshot" not in skipped_with_media
    assert "custom_skin" not in skipped_with_media
    assert skipped_with_media["excluded_lock_file"]["bytes"] == 5

    assert summarize_skipped_paths([("minecraftWorlds/W1/level.dat", 10)]) == {}

    with pytest.raises(ValueError, match="size_bytes"):
        summarize_skipped_paths([("misc/a.txt", -1)])
    with pytest.raises(ValueError, match="size_bytes"):
        summarize_skipped_paths([("misc/a.txt", True)])


def test_filesystem_inspect_com_mojang_dir_streams_and_detects_missing_level_dat(
    tmp_path: Path,
) -> None:
    root = tmp_path / "com.mojang"
    valid_level = build_bedrock_level_dat(level_name="Valid World")
    _write_file(root / "minecraftWorlds" / "W_OK" / "level.dat", valid_level)
    _write_file(root / "minecraftWorlds" / "W_OK" / "db" / "000001.ldb", b"x" * 25)
    _write_file(root / "minecraftWorlds" / "W_OK" / "db" / "LOCK", b"lock")
    _write_file(root / "minecraftWorlds" / "W_NO_LVL" / "db" / "000009.ldb", b"y" * 17)
    (root / "minecraftWorlds" / "W_EMPTY").mkdir(parents=True)
    _write_file(root / "minecraftpe" / "options.txt", b"opt")
    _write_file(root / "Screenshots" / "cap.png", b"png-data")
    (root / "minecraftWorlds" / "W_OK" / "internal_link.dat").symlink_to(
        root / "minecraftWorlds" / "W_OK" / "level.dat"
    )

    kept, unreadable, skipped = FilesystemWorldAdapter.inspect_com_mojang_dir(
        root, include_media=False
    )
    assert sorted(kept) == [
        "minecraftWorlds/W_NO_LVL/db/000009.ldb",
        "minecraftWorlds/W_OK/db/000001.ldb",
        "minecraftWorlds/W_OK/level.dat",
    ]
    assert all(isinstance(path, Path) for path in kept.values())
    assert unreadable == [
        UnreadableWorldDir("W_EMPTY", "missing_level_dat", "Missing level.dat", 0),
        UnreadableWorldDir("W_NO_LVL", "missing_level_dat", "Missing level.dat", 17),
    ]
    assert skipped["excluded_lock_file"]["bytes"] == 4
    assert skipped["crash_settings_dir"]["bytes"] == 3
    assert skipped["screenshot"]["bytes"] == 8

    kept_media, _, skipped_media = FilesystemWorldAdapter.inspect_com_mojang_dir(
        root, include_media=True
    )
    assert "Screenshots/cap.png" in kept_media
    assert "screenshot" not in skipped_media

    outside = tmp_path / "outside.txt"
    outside.write_bytes(b"secret")
    (root / "minecraftWorlds" / "W_OK" / "escape.txt").symlink_to(outside)
    with pytest.raises(UnsafeArchiveError, match="symlink"):
        FilesystemWorldAdapter.inspect_com_mojang_dir(root)


def test_filesystem_inspect_worlds_never_reads_ldb_and_flags_corrupt_and_missing(
    tmp_path: Path,
) -> None:
    root = tmp_path / "com.mojang"
    ldb_payload = b"L" * 2048
    valid_level = build_bedrock_level_dat(
        level_name="My World",
        min_compatible_version=(26, 70, 0, 0, 0),
        last_opened_version=(26, 71, 2, 0, 0),
        last_played=1_766_701_234,
        game_type=1,
        experiments={"beta_apis": True},
    )
    _write_file(root / "minecraftWorlds" / "W_VALID" / "level.dat", valid_level)
    _write_file(root / "minecraftWorlds" / "W_VALID" / "levelname.txt", b"Fallback Name")
    _write_file(root / "minecraftWorlds" / "W_VALID" / "db" / "000001.ldb", ldb_payload)
    _write_file(root / "minecraftWorlds" / "W_CORRUPT" / "level.dat", b"bad")
    _write_file(root / "minecraftWorlds" / "W_CORRUPT" / "db" / "000002.ldb", b"c" * 50)
    _write_file(root / "minecraftWorlds" / "W_MISSING" / "db" / "000003.ldb", b"m" * 30)
    _write_file(root / "minecraftWorlds" / "W_SYMLINK_LVL" / "db" / "000004.ldb", b"s" * 10)
    (root / "minecraftWorlds" / "W_SYMLINK_LVL" / "level.dat").symlink_to(
        root / "minecraftWorlds" / "W_VALID" / "level.dat"
    )
    _write_file(root / "minecraftWorlds" / "stray_file.txt", b"ignore")
    _write_file(root / "resource_packs" / "pack" / "manifest.json", b"{}")

    opened_paths: list[str] = []
    real_os_open = os.open

    def _tracking_os_open(
        path: str | bytes | os.PathLike[str] | os.PathLike[bytes],
        flags: int,
        mode: int = 0o600,
    ) -> int:
        raw_path = os.fspath(path)
        opened_paths.append(raw_path.decode() if isinstance(raw_path, bytes) else raw_path)
        return real_os_open(path, flags, mode)

    def _forbid_read_bytes(self: Path) -> bytes:
        raise AssertionError(f"Path.read_bytes should not be called: {self}")

    with (
        patch("worldchest.adapters.filesystem.os.open", side_effect=_tracking_os_open),
        patch.object(Path, "read_bytes", autospec=True, side_effect=_forbid_read_bytes),
    ):
        worlds, unreadable, skipped = FilesystemWorldAdapter.inspect_worlds_in_dir(root)

    assert not any(path.endswith(".ldb") for path in opened_paths)
    assert len(worlds) == 1
    world = worlds[0]
    assert world.world_id == "W_VALID"
    assert world.level_name == "My World"
    assert world.min_compatible_version == BedrockVersion((26, 70, 0, 0, 0))
    assert world.last_opened_version == BedrockVersion((26, 71, 2, 0, 0))
    assert world.last_played_epoch == 1_766_701_234
    assert world.game_mode is GameMode.CREATIVE
    assert world.is_default_my_world is True
    assert world.has_experimental_flags is True
    assert world.file_count == 3
    assert world.ldb_file_count == 1
    assert world.total_bytes == len(valid_level) + len(b"Fallback Name") + len(ldb_payload)

    unreadable_by_id = {entry.world_id: entry for entry in unreadable}
    assert sorted(unreadable_by_id) == ["W_CORRUPT", "W_MISSING", "W_SYMLINK_LVL"]
    assert unreadable_by_id["W_CORRUPT"].reason == "corrupt_level_dat"
    assert unreadable_by_id["W_CORRUPT"].total_bytes == 53
    assert unreadable_by_id["W_MISSING"].reason == "missing_level_dat"
    assert unreadable_by_id["W_MISSING"].total_bytes == 30
    assert unreadable_by_id["W_SYMLINK_LVL"].reason == "missing_level_dat"
    assert unreadable_by_id["W_SYMLINK_LVL"].total_bytes == 10
    assert skipped["excluded_mojang_asset"]["bytes"] == 2
    assert skipped["unrecognized_path"]["bytes"] == 6


def test_filesystem_inspect_rejects_fifo_and_surfaces_lstat_errors(tmp_path: Path) -> None:
    if hasattr(os, "mkfifo"):
        fifo_root = tmp_path / "fifo_com"
        _write_file(
            fifo_root / "minecraftWorlds" / "W1" / "level.dat",
            build_bedrock_level_dat(level_name="Pipe"),
        )
        os.mkfifo(fifo_root / "minecraftWorlds" / "W1" / "pipe.ldb")
        with pytest.raises(UnsafeArchiveError, match="non-regular"):
            FilesystemWorldAdapter.inspect_com_mojang_dir(fifo_root)

    err_root = tmp_path / "err_com"
    _write_file(
        err_root / "minecraftWorlds" / "W1" / "level.dat",
        build_bedrock_level_dat(level_name="Err"),
    )
    with (
        patch("worldchest.adapters.filesystem.os.lstat", side_effect=OSError("stat boom")),
        pytest.raises(DeviceAccessError, match="Failed to inspect"),
    ):
        FilesystemWorldAdapter.inspect_com_mojang_dir(err_root)

    # Verify _lstat_regular_size rejects symlink directly when called on a symlink path
    from worldchest.adapters.filesystem import _lstat_regular_size

    link = err_root / "link.dat"
    link.symlink_to(err_root / "minecraftWorlds" / "W1" / "level.dat")
    with pytest.raises(UnsafeArchiveError, match="symlink"):
        _lstat_regular_size(link)


def test_adb_pull_com_mojang_with_telemetry_reports_skipped_counts_and_bytes() -> None:
    level_dat = build_bedrock_level_dat(level_name="Phone World")
    device = FakeAdbDevice(
        serial="TAB-01",
        files={
            "minecraftWorlds/W1/level.dat": level_dat,
            "minecraftWorlds/W1/db/000001.ldb": b"ldbdata",
            "minecraftWorlds/W1/db/LOCK": b"lk",
            "minecraftWorlds/W1/ud99.dat": b"acct",
            "minecraftpe/options.txt": b"options",
            "resource_packs/rp/manifest.json": b"packdata!",
            "Screenshots/shot.png": b"png12345",
        },
    )
    adapter = AdbDeviceAdapter(FakeAdbRunner([device]))

    kept, skipped = adapter.pull_com_mojang_with_telemetry("TAB-01", include_media=False)
    assert kept == adapter.pull_com_mojang_files("TAB-01", include_media=False)
    assert sorted(kept) == [
        "minecraftWorlds/W1/db/000001.ldb",
        "minecraftWorlds/W1/level.dat",
    ]
    assert skipped["excluded_lock_file"]["count"] == 1
    assert skipped["excluded_lock_file"]["bytes"] == 2
    assert skipped["crash_account_file"]["bytes"] == 4
    assert skipped["crash_settings_dir"]["bytes"] == 7
    assert skipped["excluded_mojang_asset"]["bytes"] == 9
    assert skipped["screenshot"]["bytes"] == 8

    kept_media, skipped_media = adapter.pull_com_mojang_with_telemetry("TAB-01", include_media=True)
    assert "Screenshots/shot.png" in kept_media
    assert "screenshot" not in skipped_media


def test_inspect_worlds_with_blanks_in_dir_and_single_pass_scan(tmp_path: Path) -> None:
    root = tmp_path / "com.mojang"
    _write_file(
        root / "minecraftWorlds" / "W_BLANK" / "level.dat",
        build_bedrock_level_dat(level_name=""),
    )
    _write_file(
        root / "minecraftWorlds" / "W_WHITESPACE" / "level.dat",
        build_bedrock_level_dat(level_name="   "),
    )
    _write_file(
        root / "minecraftWorlds" / "W_SAME_AS_ID" / "level.dat",
        build_bedrock_level_dat(level_name="W_SAME_AS_ID"),
    )
    _write_file(
        root / "minecraftWorlds" / "W_FALLBACK_NAME" / "level.dat",
        build_bedrock_level_dat(level_name=""),
    )
    _write_file(
        root / "minecraftWorlds" / "W_FALLBACK_NAME" / "levelname.txt",
        b"Recovered Title",
    )
    _write_file(
        root / "minecraftWorlds" / "W_FALLBACK_BLANK" / "level.dat",
        build_bedrock_level_dat(level_name=""),
    )
    _write_file(
        root / "minecraftWorlds" / "W_FALLBACK_BLANK" / "levelname.txt",
        b"  \n",
    )

    worlds, unreadable, skipped, blank_ids = (
        FilesystemWorldAdapter.inspect_worlds_with_blanks_in_dir(root)
    )
    assert unreadable == []
    assert [world.world_id for world in worlds] == [
        "W_BLANK",
        "W_FALLBACK_BLANK",
        "W_FALLBACK_NAME",
        "W_SAME_AS_ID",
        "W_WHITESPACE",
    ]
    assert blank_ids == {"W_BLANK", "W_FALLBACK_BLANK", "W_WHITESPACE"}
    assert FilesystemWorldAdapter.inspect_worlds_in_dir(root) == (worlds, unreadable, skipped)

    service = WorldChestService(tmp_path / "vault")
    service.init_vault()
    service.grant_consent(guardian_confirmed_adult=True, guardian_label="Parent")

    opened_paths: list[str] = []
    real_os_open = os.open

    def _tracking_os_open(
        path: str | bytes | os.PathLike[str] | os.PathLike[bytes],
        flags: int,
        mode: int = 0o600,
    ) -> int:
        raw_path = os.fspath(path)
        opened_paths.append(raw_path.decode() if isinstance(raw_path, bytes) else raw_path)
        return real_os_open(path, flags, mode)

    with patch("worldchest.adapters.filesystem.os.open", side_effect=_tracking_os_open):
        scan = service.scan_source(source_kind="folder", source_path_or_serial=str(root))

    level_opens = [path for path in opened_paths if path.endswith("level.dat")]
    assert len(level_opens) == len(worlds)
    clutter_raw = scan["clutter"]
    assert isinstance(clutter_raw, list)
    flags_by_id = {entry["world_id"]: entry["flags"] for entry in clutter_raw}
    assert "blank_name" in flags_by_id["W_BLANK"]
    assert "blank_name" in flags_by_id["W_WHITESPACE"]
    assert "blank_name" in flags_by_id["W_FALLBACK_BLANK"]
    assert "blank_name" not in flags_by_id["W_SAME_AS_ID"]
    assert "blank_name" not in flags_by_id["W_FALLBACK_NAME"]


def test_inspect_worlds_rejects_oversized_metadata_without_unbounded_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert _MAX_LEVEL_DAT_BYTES == 16 * 1024 * 1024 + 8
    assert _MAX_LEVELNAME_BYTES == 64 * 1024

    valid_level = build_bedrock_level_dat(level_name="Valid")
    small_limit = len(valid_level) + 16
    monkeypatch.setattr("worldchest.adapters.filesystem._MAX_LEVEL_DAT_BYTES", small_limit)

    root = tmp_path / "com.mojang"
    _write_file(root / "minecraftWorlds" / "W_OK" / "level.dat", valid_level)
    _write_file(root / "minecraftWorlds" / "W_BIG_LVL" / "level.dat", b"x" * (small_limit + 1))
    _write_file(root / "minecraftWorlds" / "W_BIG_NAME" / "level.dat", valid_level)
    _write_file(
        root / "minecraftWorlds" / "W_BIG_NAME" / "levelname.txt",
        b"n" * (_MAX_LEVELNAME_BYTES + 1),
    )

    worlds, unreadable, _skipped, blank_ids = (
        FilesystemWorldAdapter.inspect_worlds_with_blanks_in_dir(root)
    )
    assert [world.world_id for world in worlds] == ["W_OK"]
    assert blank_ids == set()
    by_id = {entry.world_id: entry for entry in unreadable}
    assert sorted(by_id) == ["W_BIG_LVL", "W_BIG_NAME"]
    assert by_id["W_BIG_LVL"].reason == "corrupt_level_dat"
    assert "exceeds maximum allowed size" in by_id["W_BIG_LVL"].detail
    assert by_id["W_BIG_NAME"].reason == "corrupt_level_dat"
    assert "exceeds maximum allowed size" in by_id["W_BIG_NAME"].detail

    exact_file = tmp_path / "exact.bin"
    exact_file.write_bytes(b"a" * 16)
    assert _read_regular_file_nofollow(exact_file, max_bytes=16) == b"a" * 16

    oversized_file = tmp_path / "oversized.bin"
    oversized_file.write_bytes(b"a" * 20)
    with (
        patch("worldchest.adapters.filesystem.os.fdopen", side_effect=AssertionError("read")),
        pytest.raises(UnsafeArchiveError, match="exceeds maximum allowed size"),
    ):
        _read_regular_file_nofollow(oversized_file, max_bytes=16)

    real_fstat = os.fstat

    def _underreporting_fstat(fd: int) -> os.stat_result:
        st = real_fstat(fd)
        return os.stat_result((stat.S_IFREG | 0o600, st.st_ino, st.st_dev, 1, 0, 0, 4, 0, 0, 0))

    with (
        patch("worldchest.adapters.filesystem.os.fstat", side_effect=_underreporting_fstat),
        pytest.raises(UnsafeArchiveError, match="exceeds maximum allowed size"),
    ):
        _read_regular_file_nofollow(oversized_file, max_bytes=16)
