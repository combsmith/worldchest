"""Unit tests for the local filesystem com.mojang adapter."""

from __future__ import annotations

import os
import stat
import struct
from pathlib import Path
from unittest.mock import patch

import pytest

from worldchest.adapters.filesystem import FilesystemWorldAdapter
from worldchest.domain.models import DeviceAccessError, UnsafeArchiveError, WorldChestError


def _encode_nbt_string(value: str) -> bytes:
    encoded = value.encode("utf-8")
    return struct.pack("<H", len(encoded)) + encoded


def _encode_level_dat(level_name: str = "Treehouse") -> bytes:
    body = bytearray()
    body.append(8)
    body.extend(_encode_nbt_string("LevelName"))
    body.extend(_encode_nbt_string(level_name))
    body.append(3)
    body.extend(_encode_nbt_string("GameType"))
    body.extend(struct.pack("<i", 1))
    body.append(4)
    body.extend(_encode_nbt_string("LastPlayed"))
    body.extend(struct.pack("<q", 1_700_000_123))
    body.append(9)
    body.extend(_encode_nbt_string("MinimumCompatibleClientVersion"))
    body.append(3)
    body.extend(struct.pack("<i", 5))
    for part in (1, 21, 50, 0, 0):
        body.extend(struct.pack("<i", part))
    body.append(9)
    body.extend(_encode_nbt_string("lastOpenedWithVersion"))
    body.append(3)
    body.extend(struct.pack("<i", 5))
    for part in (1, 21, 70, 2, 0):
        body.extend(struct.pack("<i", part))
    body.append(0)
    nbt_root = b"\x0a\x00\x00" + bytes(body)
    return struct.pack("<II", 10, len(nbt_root)) + nbt_root


def _write_file(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def test_resolve_com_mojang_root_accepts_com_mojang_and_direct_worlds(tmp_path: Path) -> None:
    com_mojang = tmp_path / "com.mojang"
    worlds = com_mojang / "minecraftWorlds"
    worlds.mkdir(parents=True)

    resolved_root, is_direct = FilesystemWorldAdapter.resolve_com_mojang_root(com_mojang)
    assert resolved_root == com_mojang
    assert is_direct is False

    resolved_worlds, is_direct_worlds = FilesystemWorldAdapter.resolve_com_mojang_root(worlds)
    assert resolved_worlds == worlds
    assert is_direct_worlds is True


def test_resolve_com_mojang_root_rejects_missing_and_file(tmp_path: Path) -> None:
    with pytest.raises(DeviceAccessError):
        FilesystemWorldAdapter.resolve_com_mojang_root(tmp_path / "does_not_exist")

    plain_file = tmp_path / "file.txt"
    plain_file.write_text("hi", encoding="utf-8")
    with pytest.raises(DeviceAccessError):
        FilesystemWorldAdapter.resolve_com_mojang_root(plain_file)


def test_scan_com_mojang_dir_applies_include_skip_and_media_flag(tmp_path: Path) -> None:
    root = tmp_path / "com.mojang"
    _write_file(root / "minecraftWorlds" / "W1" / "level.dat", _encode_level_dat("One"))
    _write_file(root / "minecraftWorlds" / "W1" / "db" / "000001.ldb", b"ldb")
    _write_file(root / "minecraftWorlds" / "W1" / "db" / "LOCK", b"")
    _write_file(root / "minecraftWorlds" / "W1" / "db" / "000002.ent", b"ent")
    _write_file(root / "minecraftpe" / "options.txt", b"gfx_gamma:1")
    _write_file(root / "Screenshots" / "cap.png", b"png")

    without_media = FilesystemWorldAdapter.scan_com_mojang_dir(root, include_media=False)
    assert sorted(without_media) == [
        "minecraftWorlds/W1/db/000001.ldb",
        "minecraftWorlds/W1/level.dat",
    ]

    with_media = FilesystemWorldAdapter.scan_com_mojang_dir(root, include_media=True)
    assert sorted(with_media) == [
        "Screenshots/cap.png",
        "minecraftWorlds/W1/db/000001.ldb",
        "minecraftWorlds/W1/level.dat",
    ]


def test_scan_direct_minecraft_worlds_dir_prefixes_paths(tmp_path: Path) -> None:
    worlds_dir = tmp_path / "minecraftWorlds"
    _write_file(worlds_dir / "-3yMZcw6CwA=" / "level.dat", _encode_level_dat("Dash World"))

    scanned = FilesystemWorldAdapter.scan_com_mojang_dir(worlds_dir)

    assert list(scanned) == ["minecraftWorlds/-3yMZcw6CwA=/level.dat"]


def test_scan_com_mojang_dir_rejects_escaping_symlink(tmp_path: Path) -> None:
    outside = tmp_path / "secret.txt"
    outside.write_bytes(b"outside")
    root = tmp_path / "com.mojang"
    _write_file(root / "minecraftWorlds" / "W1" / "level.dat", _encode_level_dat())
    (root / "minecraftWorlds" / "W1" / "escape.txt").symlink_to(outside)

    with pytest.raises(UnsafeArchiveError, match="symlink"):
        FilesystemWorldAdapter.scan_com_mojang_dir(root)


def test_scan_com_mojang_dir_skips_in_root_symlink(tmp_path: Path) -> None:
    root = tmp_path / "com.mojang"
    level_path = root / "minecraftWorlds" / "W1" / "level.dat"
    _write_file(level_path, _encode_level_dat())
    (root / "minecraftWorlds" / "W1" / "internal_link.dat").symlink_to(level_path)

    scanned = FilesystemWorldAdapter.scan_com_mojang_dir(root)

    assert list(scanned) == ["minecraftWorlds/W1/level.dat"]


def test_list_worlds_in_dir_returns_metadata_sorted_by_world_id(tmp_path: Path) -> None:
    root = tmp_path / "com.mojang"
    _write_file(root / "minecraftWorlds" / "B_world" / "level.dat", _encode_level_dat("Beta"))
    _write_file(root / "minecraftWorlds" / "A_world" / "level.dat", _encode_level_dat("Alpha"))

    worlds = FilesystemWorldAdapter.list_worlds_in_dir(root)

    assert [w.world_id for w in worlds] == ["A_world", "B_world"]
    assert [w.level_name for w in worlds] == ["Alpha", "Beta"]


def test_restore_to_com_mojang_dir_stages_existing_worlds_non_destructively(
    tmp_path: Path,
) -> None:
    root = tmp_path / "com.mojang"
    old_level = _encode_level_dat("Old World")
    new_level = _encode_level_dat("Restored World")
    _write_file(root / "minecraftWorlds" / "OLD1" / "level.dat", old_level)

    staged = FilesystemWorldAdapter.restore_to_com_mojang_dir(
        root,
        {
            "minecraftWorlds/NEW1/level.dat": new_level,
            "minecraftWorlds/NEW1/db/000001.ldb": b"data",
        },
        timestamp_tag="20261226_120000",
    )

    expected_staged = tmp_path / "com.mojang_pre_worldchest_20261226_120000"
    assert staged == str(expected_staged)
    assert (expected_staged / "OLD1" / "level.dat").read_bytes() == old_level
    assert (root / "minecraftWorlds" / "NEW1" / "level.dat").read_bytes() == new_level
    assert not (root / "minecraftWorlds" / "OLD1").exists()


def test_restore_to_empty_com_mojang_dir_returns_none(tmp_path: Path) -> None:
    root = tmp_path / "com.mojang"
    root.mkdir()
    new_level = _encode_level_dat("Fresh")

    staged = FilesystemWorldAdapter.restore_to_com_mojang_dir(
        root,
        {"minecraftWorlds/W1/level.dat": new_level},
        timestamp_tag="tag-01",
    )

    assert staged is None
    assert (root / "minecraftWorlds" / "W1" / "level.dat").read_bytes() == new_level


def test_restore_to_direct_minecraft_worlds_dir_stages_and_restores(tmp_path: Path) -> None:
    worlds_dir = tmp_path / "minecraftWorlds"
    old_data = _encode_level_dat("Before")
    new_data = _encode_level_dat("After")
    _write_file(worlds_dir / "W_OLD" / "level.dat", old_data)

    staged = FilesystemWorldAdapter.restore_to_com_mojang_dir(
        worlds_dir,
        {"minecraftWorlds/W_NEW/level.dat": new_data},
        timestamp_tag="20261226_120500",
    )

    expected_staged = tmp_path / "minecraftWorlds_pre_worldchest_20261226_120500"
    assert staged == str(expected_staged)
    assert (expected_staged / "W_OLD" / "level.dat").read_bytes() == old_data
    assert (worlds_dir / "W_NEW" / "level.dat").read_bytes() == new_data


def test_restore_to_direct_worlds_dir_rejects_non_world_paths(tmp_path: Path) -> None:
    worlds_dir = tmp_path / "minecraftWorlds"
    worlds_dir.mkdir()

    with pytest.raises(UnsafeArchiveError, match="minecraftWorlds"):
        FilesystemWorldAdapter.restore_to_com_mojang_dir(
            worlds_dir,
            {
                "minecraftWorlds/W1/level.dat": _encode_level_dat(),
                "Screenshots/shot.png": b"png",
            },
            timestamp_tag="t1",
        )


@pytest.mark.parametrize("bad_tag", ["", "../oops", "has space", "a;rm -rf /", "a" * 65])
def test_restore_rejects_invalid_timestamp_tag(tmp_path: Path, bad_tag: str) -> None:
    root = tmp_path / "com.mojang"
    root.mkdir()

    with pytest.raises(UnsafeArchiveError, match="timestamp"):
        FilesystemWorldAdapter.restore_to_com_mojang_dir(
            root,
            {"minecraftWorlds/W1/level.dat": _encode_level_dat()},
            timestamp_tag=bad_tag,
        )


def test_restore_rejects_missing_level_dat_and_existing_stage_dir(tmp_path: Path) -> None:
    root = tmp_path / "com.mojang"
    _write_file(root / "minecraftWorlds" / "OLD" / "level.dat", _encode_level_dat())

    with pytest.raises(WorldChestError, match=r"level\.dat"):
        FilesystemWorldAdapter.restore_to_com_mojang_dir(
            root,
            {"minecraftWorlds/W1/levelname.txt": b"missing"},
            timestamp_tag="t1",
        )

    existing_stage = tmp_path / "com.mojang_pre_worldchest_dup"
    existing_stage.mkdir()
    with pytest.raises(DeviceAccessError, match="already exists"):
        FilesystemWorldAdapter.restore_to_com_mojang_dir(
            root,
            {"minecraftWorlds/W1/level.dat": _encode_level_dat()},
            timestamp_tag="dup",
        )


def test_restore_edge_cases_and_atomic_write_cleanup(tmp_path: Path) -> None:
    file_target = tmp_path / "plain_file"
    file_target.write_text("x", encoding="utf-8")
    with pytest.raises(DeviceAccessError, match="not a directory"):
        FilesystemWorldAdapter.restore_to_com_mojang_dir(
            file_target,
            {"minecraftWorlds/W1/level.dat": _encode_level_dat()},
            timestamp_tag="t1",
        )

    root = tmp_path / "com.mojang"
    root.mkdir()
    with pytest.raises(WorldChestError, match="no minecraftWorlds"):
        FilesystemWorldAdapter.restore_to_com_mojang_dir(
            root,
            {"Screenshots/only.png": b"png"},
            timestamp_tag="t1",
        )
    with pytest.raises(UnsafeArchiveError, match="Invalid world"):
        FilesystemWorldAdapter.restore_to_com_mojang_dir(
            root,
            {"minecraftWorlds/just_dir": b"bad"},
            timestamp_tag="t1",
        )
    with pytest.raises(UnsafeArchiveError, match="Duplicate"):
        FilesystemWorldAdapter.restore_to_com_mojang_dir(
            root,
            {
                "minecraftWorlds/W1/level.dat": _encode_level_dat(),
                "./minecraftWorlds/W1/level.dat": _encode_level_dat(),
            },
            timestamp_tag="t1",
        )
    with (
        patch("worldchest.adapters.filesystem.os.replace", side_effect=OSError("io fail")),
        pytest.raises(OSError, match="io fail"),
    ):
        FilesystemWorldAdapter.restore_to_com_mojang_dir(
            root,
            {"minecraftWorlds/W1/level.dat": _encode_level_dat()},
            timestamp_tag="t_fail",
        )
    assert list((root / "minecraftWorlds" / "W1").glob(".worldchest-*.tmp")) == []


def test_scan_in_root_dir_symlink_read_error_and_list_skips_media(tmp_path: Path) -> None:
    root = tmp_path / "com.mojang"
    world_dir = root / "minecraftWorlds" / "W1"
    _write_file(world_dir / "level.dat", _encode_level_dat("One"))
    _write_file(root / "Screenshots" / "s.png", b"png")
    (root / "dir_link").symlink_to(world_dir)

    worlds = FilesystemWorldAdapter.list_worlds_in_dir(root)
    assert [w.world_id for w in worlds] == ["W1"]

    with (
        patch("worldchest.adapters.filesystem.os.open", side_effect=OSError("perm")),
        pytest.raises(DeviceAccessError, match="Failed to read"),
    ):
        FilesystemWorldAdapter.scan_com_mojang_dir(root)


def test_restore_verification_fails_when_level_dat_missing_after_write(tmp_path: Path) -> None:
    root = tmp_path / "com.mojang"
    root.mkdir()
    with (
        patch("worldchest.adapters.filesystem._write_file_atomic"),
        pytest.raises(DeviceAccessError, match="verification failed"),
    ):
        FilesystemWorldAdapter.restore_to_com_mojang_dir(
            root,
            {"minecraftWorlds/W1/level.dat": _encode_level_dat()},
            timestamp_tag="t_miss",
        )


def test_restore_preserve_unselected_keeps_sibling_worlds_and_rejects_symlinks(
    tmp_path: Path,
) -> None:
    root = tmp_path / "com.mojang"
    w1_old = _encode_level_dat("W1 Snapshot")
    w1_new = _encode_level_dat("W1 Modified")
    w2_current = _encode_level_dat("W2 Untouched")
    _write_file(root / "minecraftWorlds" / "W1" / "level.dat", w1_new)
    _write_file(root / "minecraftWorlds" / "W2" / "level.dat", w2_current)
    _write_file(root / "minecraftWorlds" / "W2" / "db" / "000001.ldb", b"keep-me")
    (root / "minecraftWorlds" / "note.txt").write_text("ignore-non-dir", encoding="utf-8")

    staged = FilesystemWorldAdapter.restore_to_com_mojang_dir(
        root,
        {"minecraftWorlds/W1/level.dat": w1_old},
        timestamp_tag="sel_01",
        preserve_unselected=True,
    )
    assert staged is not None
    assert (root / "minecraftWorlds" / "W1" / "level.dat").read_bytes() == w1_old
    assert (root / "minecraftWorlds" / "W2" / "level.dat").read_bytes() == w2_current
    assert (root / "minecraftWorlds" / "W2" / "db" / "000001.ldb").read_bytes() == b"keep-me"

    outside = tmp_path / "outside_dir"
    outside.mkdir()
    (root / "minecraftWorlds" / "SYM_WORLD").symlink_to(outside)
    with pytest.raises(UnsafeArchiveError, match="symlink"):
        FilesystemWorldAdapter.restore_to_com_mojang_dir(
            root,
            {"minecraftWorlds/W1/level.dat": w1_old},
            timestamp_tag="sel_sym",
            preserve_unselected=True,
        )

    sym_root = tmp_path / "sym_root"
    sym_root.symlink_to(root)
    with pytest.raises(UnsafeArchiveError, match="symlink"):
        FilesystemWorldAdapter.resolve_com_mojang_root(sym_root)
    with pytest.raises(UnsafeArchiveError, match="symlink"):
        FilesystemWorldAdapter.restore_to_com_mojang_dir(
            sym_root,
            {"minecraftWorlds/W1/level.dat": w1_old},
            timestamp_tag="sym_t",
        )


def test_restore_preserve_unselected_rejects_nested_symlink_and_swapped_file(
    tmp_path: Path,
) -> None:
    root = tmp_path / "com.mojang"
    outside = tmp_path / "outside.txt"
    outside.write_text("secret", encoding="utf-8")
    _write_file(root / "minecraftWorlds" / "W1" / "level.dat", _encode_level_dat("W1"))
    _write_file(root / "minecraftWorlds" / "W2" / "level.dat", _encode_level_dat("W2"))
    (root / "minecraftWorlds" / "W2" / "link.txt").symlink_to(outside)
    with pytest.raises(UnsafeArchiveError, match="symlink"):
        FilesystemWorldAdapter.restore_to_com_mojang_dir(
            root,
            {"minecraftWorlds/W1/level.dat": _encode_level_dat("W1")},
            timestamp_tag="nest_file_sym",
            preserve_unselected=True,
        )

    root2 = tmp_path / "com2"
    outside_dir = tmp_path / "outside_sub"
    outside_dir.mkdir()
    _write_file(root2 / "minecraftWorlds" / "W1" / "level.dat", _encode_level_dat("W1"))
    _write_file(root2 / "minecraftWorlds" / "W2" / "level.dat", _encode_level_dat("W2"))
    (root2 / "minecraftWorlds" / "W2" / "sub_link").symlink_to(outside_dir)
    with pytest.raises(UnsafeArchiveError, match="symlink"):
        FilesystemWorldAdapter.restore_to_com_mojang_dir(
            root2,
            {"minecraftWorlds/W1/level.dat": _encode_level_dat("W1")},
            timestamp_tag="nest_dir_sym",
            preserve_unselected=True,
        )

    root3 = tmp_path / "com3"
    root3.mkdir()
    orig_is_symlink = Path.is_symlink

    def _swap_target(self: Path) -> bool:
        if self.name == "level.dat" and list(self.parent.glob(".worldchest-*.tmp")):
            return True
        return orig_is_symlink(self)

    with (
        patch.object(Path, "is_symlink", autospec=True, side_effect=_swap_target),
        pytest.raises(UnsafeArchiveError, match="replace symlink"),
    ):
        FilesystemWorldAdapter.restore_to_com_mojang_dir(
            root3,
            {"minecraftWorlds/W1/level.dat": _encode_level_dat("W1")},
            timestamp_tag="swap_t",
        )


def test_restore_atomic_rollback_empty_unselected_world_adr003_and_fifo(tmp_path: Path) -> None:
    # Empty unselected world directory is preserved without crashing
    root = tmp_path / "com.mojang"
    _write_file(root / "minecraftWorlds" / "W1" / "level.dat", _encode_level_dat("W1"))
    (root / "minecraftWorlds" / "EMPTY_W").mkdir(parents=True)
    FilesystemWorldAdapter.restore_to_com_mojang_dir(
        root,
        {"minecraftWorlds/W1/level.dat": _encode_level_dat("W1 Restored")},
        timestamp_tag="empty_keep",
        preserve_unselected=True,
    )
    assert (root / "minecraftWorlds" / "EMPTY_W").is_dir()
    assert not list(tmp_path.glob(".worldchest-stage-*"))

    # Disallowed ADR-003 paths and file/dir collisions rejected before touching live data
    for bad_files in (
        {"minecraftWorlds/W1/level.dat": _encode_level_dat(), "minecraftpe/options.txt": b"x"},
        {"minecraftWorlds/W1/level.dat": _encode_level_dat(), "minecraftWorlds/W1/db/LOCK": b""},
        {
            "minecraftWorlds/W1/level.dat": _encode_level_dat(),
            "minecraftWorlds/W1/db": b"file",
            "minecraftWorlds/W1/db/000001.ldb": b"nested",
        },
    ):
        with pytest.raises(UnsafeArchiveError):
            FilesystemWorldAdapter.restore_to_com_mojang_dir(
                root, bad_files, timestamp_tag="bad_adr003"
            )

    # Mid-restore failure leaves live minecraftWorlds intact
    sym_root = tmp_path / "com_rollback"
    orig_w1 = _encode_level_dat("Keep Live")
    _write_file(sym_root / "minecraftWorlds" / "W1" / "level.dat", orig_w1)
    outside = tmp_path / "outside_rb"
    outside.mkdir()
    (sym_root / "minecraftWorlds" / "BAD_W").symlink_to(outside)
    with pytest.raises(UnsafeArchiveError, match="symlink"):
        FilesystemWorldAdapter.restore_to_com_mojang_dir(
            sym_root,
            {"minecraftWorlds/W1/level.dat": _encode_level_dat("Should Not Land")},
            timestamp_tag="rb_test",
            preserve_unselected=True,
        )
    assert (sym_root / "minecraftWorlds" / "W1" / "level.dat").read_bytes() == orig_w1
    assert not (tmp_path / "com_rollback_pre_worldchest_rb_test").exists()

    # Ancestor symlink escape before mkdir/chmod
    from worldchest.adapters.filesystem import _write_file_atomic

    base_dir = tmp_path / "base_dir"
    base_dir.mkdir()
    outside_esc = tmp_path / "outside_esc"
    outside_esc.mkdir()
    (base_dir / "Screenshots").symlink_to(outside_esc)
    with pytest.raises(UnsafeArchiveError, match="symlink"):
        _write_file_atomic(
            base_dir / "Screenshots" / "2026" / "shot.png",
            b"png",
            base_dir.resolve(),
            base_dir=base_dir,
        )
    assert not (outside_esc / "2026").exists()

    # FIFO rejected without hanging (POSIX)
    if hasattr(os, "mkfifo"):
        fifo_root = tmp_path / "fifo_mojang"
        _write_file(fifo_root / "minecraftWorlds" / "W1" / "level.dat", _encode_level_dat())
        os.mkfifo(fifo_root / "minecraftWorlds" / "W1" / "pipe.ldb")
        with pytest.raises(UnsafeArchiveError, match="non-regular"):
            FilesystemWorldAdapter.scan_com_mojang_dir(fifo_root)

    # chmod failure on non-private directory fails loud on POSIX
    if os.name == "posix":
        non_priv = tmp_path / "non_priv"
        non_priv_mode = stat.S_IRWXU | stat.S_IRGRP | stat.S_IXGRP
        non_priv.mkdir(mode=non_priv_mode)
        os.chmod(non_priv, non_priv_mode)
        with (
            patch("worldchest.adapters.filesystem.os.chmod", side_effect=OSError("EPERM")),
            pytest.raises(WorldChestError, match="Failed to set private permissions"),
        ):
            FilesystemWorldAdapter.restore_to_com_mojang_dir(
                non_priv,
                {"minecraftWorlds/W1/level.dat": _encode_level_dat()},
                timestamp_tag="chmod_fail",
            )


def test_relative_dot_root_works_cleanly(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = tmp_path / "minecraftWorlds"
    _write_file(target / "W1" / "level.dat", _encode_level_dat("Rel"))
    monkeypatch.chdir(target)
    resolved, is_direct = FilesystemWorldAdapter.resolve_com_mojang_root(Path("."))
    assert resolved == target
    assert is_direct is True


def test_promote_staged_restore_validates_subdirs_and_rotates_media(tmp_path: Path) -> None:
    # 1. Media folder backup rotation + empty dir rmdir
    root = tmp_path / "com.mojang"
    _write_file(root / "Screenshots" / "old.png", b"old-png")
    (root / "minecraftWorlds").mkdir(parents=True)
    FilesystemWorldAdapter.restore_to_com_mojang_dir(
        root,
        {
            "minecraftWorlds/W1/level.dat": _encode_level_dat("W1"),
            "Screenshots/new.png": b"new-png",
        },
        timestamp_tag="media_rot_1",
    )
    media_bak = tmp_path / "com.mojang_Screenshots_pre_worldchest_media_rot_1"
    assert (media_bak / "old.png").read_bytes() == b"old-png"
    assert (root / "Screenshots" / "new.png").read_bytes() == b"new-png"

    # 2. Media backup collision fails BEFORE touching live minecraftWorlds or Screenshots
    live_w1 = _encode_level_dat("Live W1")
    _write_file(root / "minecraftWorlds" / "W1" / "level.dat", live_w1)
    (tmp_path / "com.mojang_Screenshots_pre_worldchest_media_col").mkdir()
    with pytest.raises(DeviceAccessError, match="already exists"):
        FilesystemWorldAdapter.restore_to_com_mojang_dir(
            root,
            {
                "minecraftWorlds/W1/level.dat": _encode_level_dat("New W1"),
                "Screenshots/next.png": b"next",
            },
            timestamp_tag="media_col",
        )
    assert (root / "minecraftWorlds" / "W1" / "level.dat").read_bytes() == live_w1
    assert (root / "Screenshots" / "new.png").read_bytes() == b"new-png"

    # 3. Symlinked minecraftWorlds rejected even with preserve_unselected=False
    sym_root = tmp_path / "sym_worlds_root"
    sym_root.mkdir()
    empty_ext = tmp_path / "empty_ext"
    empty_ext.mkdir()
    (sym_root / "minecraftWorlds").symlink_to(empty_ext)
    with pytest.raises(UnsafeArchiveError, match="symlink"):
        FilesystemWorldAdapter.restore_to_com_mojang_dir(
            sym_root,
            {"minecraftWorlds/W1/level.dat": _encode_level_dat("W1")},
            timestamp_tag="sym_false",
            preserve_unselected=False,
        )

    # 4. Symlinked or file-typed Screenshots subdirectory rejected before mutation
    file_sub_root = tmp_path / "file_sub_root"
    _write_file(file_sub_root / "minecraftWorlds" / "W1" / "level.dat", live_w1)
    (file_sub_root / "Screenshots").write_bytes(b"not-a-dir")
    with pytest.raises(DeviceAccessError, match="not a directory"):
        FilesystemWorldAdapter.restore_to_com_mojang_dir(
            file_sub_root,
            {
                "minecraftWorlds/W1/level.dat": _encode_level_dat("New"),
                "Screenshots/x.png": b"x",
            },
            timestamp_tag="file_sub",
        )
    assert (file_sub_root / "minecraftWorlds" / "W1" / "level.dat").read_bytes() == live_w1

    sym_sub_root = tmp_path / "sym_sub_root"
    _write_file(sym_sub_root / "minecraftWorlds" / "W1" / "level.dat", live_w1)
    (sym_sub_root / "Screenshots").symlink_to(empty_ext)
    with pytest.raises(UnsafeArchiveError, match="symlink"):
        FilesystemWorldAdapter.restore_to_com_mojang_dir(
            sym_sub_root,
            {
                "minecraftWorlds/W1/level.dat": _encode_level_dat("New"),
                "Screenshots/x.png": b"x",
            },
            timestamp_tag="sym_sub",
        )
    assert (sym_sub_root / "minecraftWorlds" / "W1" / "level.dat").read_bytes() == live_w1
