"""Unit tests for the .mcworld archive import/export adapter."""

from __future__ import annotations

import io
import os
import stat
import struct
import warnings
import zipfile
from pathlib import Path
from unittest.mock import patch

import pytest

from worldchest.adapters.mcworld import (
    export_world_to_mcworld,
    import_mcworld_bytes,
    read_mcworld_archive,
)
from worldchest.domain.models import UnsafeArchiveError, WorldChestError


def _encode_nbt_string(value: str) -> bytes:
    encoded = value.encode("utf-8")
    return struct.pack("<H", len(encoded)) + encoded


def _encode_level_dat(
    level_name: str = "Castle Hill",
    *,
    game_type: int = 0,
    last_played: int = 1_700_000_000,
    min_version: tuple[int, int, int, int, int] = (1, 21, 50, 0, 0),
    last_opened: tuple[int, int, int, int, int] = (1, 21, 70, 2, 0),
) -> bytes:
    """Build a minimal valid Bedrock little-endian level.dat binary payload."""
    body = bytearray()
    # TAG_String LevelName
    body.append(8)
    body.extend(_encode_nbt_string("LevelName"))
    body.extend(_encode_nbt_string(level_name))
    # TAG_Int GameType
    body.append(3)
    body.extend(_encode_nbt_string("GameType"))
    body.extend(struct.pack("<i", game_type))
    # TAG_Long LastPlayed
    body.append(4)
    body.extend(_encode_nbt_string("LastPlayed"))
    body.extend(struct.pack("<q", last_played))
    # TAG_List<Int> MinimumCompatibleClientVersion
    body.append(9)
    body.extend(_encode_nbt_string("MinimumCompatibleClientVersion"))
    body.append(3)
    body.extend(struct.pack("<i", len(min_version)))
    for part in min_version:
        body.extend(struct.pack("<i", part))
    # TAG_List<Int> lastOpenedWithVersion
    body.append(9)
    body.extend(_encode_nbt_string("lastOpenedWithVersion"))
    body.append(3)
    body.extend(struct.pack("<i", len(last_opened)))
    for part in last_opened:
        body.extend(struct.pack("<i", part))
    # TAG_End
    body.append(0)

    nbt_root = b"\x0a\x00\x00" + bytes(body)
    return struct.pack("<II", 10, len(nbt_root)) + nbt_root


def _build_zip(
    entries: dict[str, bytes],
    *,
    directories: tuple[str, ...] = (),
    symlink_entry: str | None = None,
    compression: int = zipfile.ZIP_DEFLATED,
) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=compression) as zf:
        for dirname in directories:
            zf.writestr(dirname, b"")
        for name, data in entries.items():
            zf.writestr(name, data)
        if symlink_entry is not None:
            info = zipfile.ZipInfo(symlink_entry)
            info.external_attr = 0o120777 << 16
            zf.writestr(info, b"/etc/passwd")
    return buf.getvalue()


def test_import_mcworld_root_level_dat_drops_lock_and_ent() -> None:
    level_dat = _encode_level_dat("Meadow Base")
    archive = _build_zip(
        {
            "level.dat": level_dat,
            "levelname.txt": b"Meadow Base",
            "db/000001.ldb": b"ldb-bytes",
            "db/LOCK": b"",
            "db/000002.ent": b"ent-bytes",
        }
    )

    imported = import_mcworld_bytes(archive, world_id="WorldAlpha")

    assert sorted(imported) == [
        "minecraftWorlds/WorldAlpha/db/000001.ldb",
        "minecraftWorlds/WorldAlpha/level.dat",
        "minecraftWorlds/WorldAlpha/levelname.txt",
    ]
    assert imported["minecraftWorlds/WorldAlpha/level.dat"] == level_dat


def test_import_mcworld_single_top_level_dir_derives_world_id() -> None:
    level_dat = _encode_level_dat("Harbor Town")
    archive = _build_zip(
        {
            "HarborWorld/level.dat": level_dat,
            "HarborWorld/db/CURRENT": b"MANIFEST-000001\n",
        },
        directories=("HarborWorld/", "HarborWorld/db/"),
    )

    imported = import_mcworld_bytes(archive)

    assert sorted(imported) == [
        "minecraftWorlds/HarborWorld/db/CURRENT",
        "minecraftWorlds/HarborWorld/level.dat",
    ]


def test_import_mcworld_strips_leading_dot_slash_for_dash_world_id() -> None:
    level_dat = _encode_level_dat("Cliff Fort")
    archive = _build_zip({"level.dat": level_dat})

    imported = import_mcworld_bytes(archive, world_id="-3yMZcw6CwA=")

    assert list(imported) == ["minecraftWorlds/-3yMZcw6CwA=/level.dat"]


def test_import_mcworld_root_without_world_id_uses_deterministic_hash() -> None:
    archive = _build_zip({"level.dat": _encode_level_dat("Seeded")})

    first = import_mcworld_bytes(archive)
    second = import_mcworld_bytes(archive)

    assert list(first) == list(second)
    key = next(iter(first))
    world_id = key.split("/")[1]
    assert len(world_id) == 12
    assert all(ch in "0123456789abcdef" for ch in world_id)


def test_import_mcworld_sanitizes_unsafe_top_level_directory_name() -> None:
    archive = _build_zip({"My Cool World!/level.dat": _encode_level_dat("Cool")})

    imported = import_mcworld_bytes(archive)

    key = next(iter(imported))
    parts = key.split("/")
    assert parts[0] == "minecraftWorlds"
    assert parts[2] == "level.dat"
    assert " " not in parts[1]
    assert "!" not in parts[1]


def test_import_mcworld_rejects_invalid_zip() -> None:
    with pytest.raises(UnsafeArchiveError):
        import_mcworld_bytes(b"not a zip archive")


@pytest.mark.parametrize(
    "bad_name",
    [
        "../evil.txt",
        "sub/../../evil.txt",
        "/abs/level.dat",
        "C:/Windows/win.ini",
        "dir\\..\\evil.txt",
    ],
)
def test_import_mcworld_rejects_path_traversal(bad_name: str) -> None:
    archive = _build_zip(
        {
            "level.dat": _encode_level_dat(),
            bad_name: b"payload",
        }
    )

    with pytest.raises(UnsafeArchiveError):
        import_mcworld_bytes(archive)


def test_import_mcworld_rejects_raw_nul_byte_in_zip_filename() -> None:
    base = _build_zip({"level.dat": _encode_level_dat(), "badXname/file.txt": b"x"})
    crafted = base.replace(b"badXname/file.txt", b"bad\x00name/file.txt")

    with pytest.raises(UnsafeArchiveError, match="NUL"):
        import_mcworld_bytes(crafted)


def test_import_mcworld_rejects_non_positive_size_limit_and_empty_sanitized_dir() -> None:
    archive = _build_zip({"!!!/level.dat": _encode_level_dat("Bang")})
    with pytest.raises(UnsafeArchiveError, match="positive"):
        import_mcworld_bytes(archive, max_uncompressed_bytes=0)

    imported = import_mcworld_bytes(archive)
    world_id = next(iter(imported)).split("/")[1]
    assert len(world_id) == 12


def test_import_mcworld_rejects_unix_symlink() -> None:
    archive = _build_zip(
        {"level.dat": _encode_level_dat()},
        symlink_entry="evil_link",
    )

    with pytest.raises(UnsafeArchiveError, match="symlink"):
        import_mcworld_bytes(archive)


def test_import_mcworld_rejects_missing_level_dat() -> None:
    archive = _build_zip({"levelname.txt": b"Only name"})

    with pytest.raises(UnsafeArchiveError, match=r"level\.dat"):
        import_mcworld_bytes(archive)


def test_import_mcworld_rejects_multiple_level_dat_roots() -> None:
    level_dat = _encode_level_dat()
    archive = _build_zip(
        {
            "world_a/level.dat": level_dat,
            "world_b/level.dat": level_dat,
        }
    )

    with pytest.raises(UnsafeArchiveError, match="multiple"):
        import_mcworld_bytes(archive)


def test_import_mcworld_rejects_deeply_nested_level_dat() -> None:
    archive = _build_zip({"outer/inner/level.dat": _encode_level_dat()})

    with pytest.raises(UnsafeArchiveError, match="nested"):
        import_mcworld_bytes(archive)


def test_import_mcworld_rejects_stray_file_outside_single_root_dir() -> None:
    archive = _build_zip(
        {
            "WorldDir/level.dat": _encode_level_dat(),
            "stray.txt": b"outside",
        }
    )

    with pytest.raises(UnsafeArchiveError, match="outside"):
        import_mcworld_bytes(archive)


def test_import_mcworld_rejects_duplicate_entries() -> None:
    buf = io.BytesIO()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("level.dat", _encode_level_dat())
            zf.writestr("level.dat", _encode_level_dat("Duplicate"))

    with pytest.raises(UnsafeArchiveError, match="duplicate"):
        import_mcworld_bytes(buf.getvalue())


def test_import_mcworld_rejects_too_many_entries() -> None:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_STORED) as zf:
        zf.writestr("level.dat", _encode_level_dat())
        for idx in range(10_000):
            zf.writestr(f"db/{idx}.bin", b"x")

    with pytest.raises(UnsafeArchiveError, match="entry limit"):
        import_mcworld_bytes(buf.getvalue())


def test_import_mcworld_enforces_streamed_uncompressed_byte_cap() -> None:
    archive = _build_zip(
        {
            "level.dat": _encode_level_dat(),
            "db/big.bin": b"A" * 200_000,
        },
        compression=zipfile.ZIP_DEFLATED,
    )

    with pytest.raises(UnsafeArchiveError, match="size limit"):
        import_mcworld_bytes(archive, max_uncompressed_bytes=100_000)


def test_import_mcworld_rejects_corrupt_member_stream() -> None:
    raw = bytearray(_build_zip({"level.dat": _encode_level_dat("Broken")}))
    # Corrupt one byte inside the deflated payload region near the start of the stream
    raw[35] ^= 0xFF

    with pytest.raises(UnsafeArchiveError):
        import_mcworld_bytes(bytes(raw))


def test_read_mcworld_archive_reads_valid_file(tmp_path: Path) -> None:
    archive_path = tmp_path / "castle.mcworld"
    archive_path.write_bytes(_build_zip({"level.dat": _encode_level_dat("Castle")}))

    imported = read_mcworld_archive(archive_path, world_id="CastleID")

    assert list(imported) == ["minecraftWorlds/CastleID/level.dat"]


def test_read_mcworld_archive_rejects_missing_directory_and_symlink(tmp_path: Path) -> None:
    missing = tmp_path / "missing.mcworld"
    with pytest.raises(UnsafeArchiveError):
        read_mcworld_archive(missing)

    folder = tmp_path / "folder.mcworld"
    folder.mkdir()
    with pytest.raises(UnsafeArchiveError):
        read_mcworld_archive(folder)

    real = tmp_path / "real.mcworld"
    real.write_bytes(_build_zip({"level.dat": _encode_level_dat()}))
    link = tmp_path / "link.mcworld"
    link.symlink_to(real)
    with pytest.raises(UnsafeArchiveError, match="symlink"):
        read_mcworld_archive(link)

    if hasattr(os, "mkfifo"):
        fifo = tmp_path / "pipe.mcworld"
        os.mkfifo(fifo)
        with pytest.raises(UnsafeArchiveError, match="regular file"):
            read_mcworld_archive(fifo)


def test_export_world_to_mcworld_round_trips_and_writes_atomically(tmp_path: Path) -> None:
    level_dat = _encode_level_dat("Exported Village")
    snapshot_files = {
        "minecraftWorlds/-3yMZcw6CwA=/level.dat": level_dat,
        "minecraftWorlds/-3yMZcw6CwA=/db/000001.ldb": b"chunk-data",
        "minecraftWorlds/OtherWorld/level.dat": _encode_level_dat("Other"),
        "Screenshots/shot1.png": b"png",
    }
    output = tmp_path / "nested" / "village.mcworld"

    written = export_world_to_mcworld(snapshot_files, "-3yMZcw6CwA=", output)

    assert written == output
    assert output.is_file()
    assert list(output.parent.glob(".worldchest-*.tmp")) == []

    reimported = read_mcworld_archive(output, world_id="-3yMZcw6CwA=")
    assert sorted(reimported) == [
        "minecraftWorlds/-3yMZcw6CwA=/db/000001.ldb",
        "minecraftWorlds/-3yMZcw6CwA=/level.dat",
    ]
    assert reimported["minecraftWorlds/-3yMZcw6CwA=/level.dat"] == level_dat


def test_export_world_to_mcworld_rejects_missing_world_or_level_dat(tmp_path: Path) -> None:
    output = tmp_path / "out.mcworld"

    with pytest.raises(WorldChestError, match="No files"):
        export_world_to_mcworld({}, "WorldA", output)

    with pytest.raises(WorldChestError, match=r"level\.dat"):
        export_world_to_mcworld(
            {"minecraftWorlds/WorldA/levelname.txt": b"No level dat"},
            "WorldA",
            output,
        )


def test_export_world_to_mcworld_rejects_directory_target(tmp_path: Path) -> None:
    target = tmp_path / "is_a_dir.mcworld"
    target.mkdir()

    with pytest.raises(UnsafeArchiveError):
        export_world_to_mcworld(
            {"minecraftWorlds/WorldA/level.dat": _encode_level_dat()},
            "WorldA",
            target,
        )


def test_read_mcworld_archive_translates_oserror(tmp_path: Path) -> None:
    archive_path = tmp_path / "unreadable.mcworld"
    archive_path.write_bytes(_build_zip({"level.dat": _encode_level_dat()}))

    with (
        patch("worldchest.adapters.mcworld.os.open", side_effect=OSError("disk error")),
        pytest.raises(UnsafeArchiveError, match="Failed to read"),
    ):
        read_mcworld_archive(archive_path)


def test_export_world_to_mcworld_cleans_up_temp_file_on_replace_error(tmp_path: Path) -> None:
    output = tmp_path / "fail.mcworld"
    with (
        patch("worldchest.adapters.mcworld.os.replace", side_effect=OSError("no space")),
        pytest.raises(OSError, match="no space"),
    ):
        export_world_to_mcworld(
            {"minecraftWorlds/WorldA/level.dat": _encode_level_dat()},
            "WorldA",
            output,
        )
    assert list(tmp_path.glob(".worldchest-*.tmp")) == []


def test_import_mcworld_ignores_bare_slash_directory_entry() -> None:
    archive = _build_zip({"level.dat": _encode_level_dat("Root")}, directories=("/",))
    imported = import_mcworld_bytes(archive, world_id="RootW")
    assert list(imported) == ["minecraftWorlds/RootW/level.dat"]


def test_export_world_to_mcworld_rejects_symlinks_and_duplicates(tmp_path: Path) -> None:
    real = tmp_path / "real.mcworld"
    real.write_bytes(b"orig")
    link = tmp_path / "link.mcworld"
    link.symlink_to(real)
    with pytest.raises(UnsafeArchiveError, match="symlink"):
        export_world_to_mcworld(
            {"minecraftWorlds/WorldA/level.dat": _encode_level_dat()},
            "WorldA",
            link,
        )
    with pytest.raises(UnsafeArchiveError, match="Duplicate"):
        export_world_to_mcworld(
            {
                "minecraftWorlds/WorldA/level.dat": _encode_level_dat("One"),
                "./minecraftWorlds/WorldA/level.dat": _encode_level_dat("Two"),
            },
            "WorldA",
            tmp_path / "dup.mcworld",
        )
    swapped = tmp_path / "swapped.mcworld"
    orig_is_symlink = Path.is_symlink

    def _swap_on_output(self: Path) -> bool:
        if self == swapped and list(tmp_path.glob(".worldchest-*.tmp")):
            return True
        return orig_is_symlink(self)

    with (
        patch.object(Path, "is_symlink", autospec=True, side_effect=_swap_on_output),
        pytest.raises(UnsafeArchiveError, match="replace symlink"),
    ):
        export_world_to_mcworld(
            {"minecraftWorlds/WorldA/level.dat": _encode_level_dat()},
            "WorldA",
            swapped,
        )
    assert list(tmp_path.glob(".worldchest-*.tmp")) == []


def test_import_mcworld_rejects_extra_unicode_nul_special_mode_ratio_and_collision() -> None:
    # 0x7075 Unicode Path Extra Field containing NUL byte
    extra_payload = struct.pack("<BI", 1, 0) + b"level.dat\x00../../evil"
    extra_block = struct.pack("<HH", 0x7075, len(extra_payload)) + extra_payload
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        info = zipfile.ZipInfo("level.dat")
        info.extra = extra_block
        zf.writestr(info, _encode_level_dat())
    with pytest.raises(UnsafeArchiveError, match="NUL"):
        import_mcworld_bytes(buf.getvalue())

    # Unix FIFO special mode and slash-less S_IFDIR
    for mode, match in ((0o010644 << 16, "special"), (0o040755 << 16, "slash-less")):
        special_buf = io.BytesIO()
        with zipfile.ZipFile(special_buf, mode="w") as zf:
            info = zipfile.ZipInfo("level.dat")
            info.external_attr = mode
            zf.writestr(info, _encode_level_dat())
        with pytest.raises(UnsafeArchiveError, match=match):
            import_mcworld_bytes(special_buf.getvalue())

    # Compression ratio guard (>100:1 on >=1 MiB file)
    bomb = _build_zip(
        {"level.dat": _encode_level_dat(), "db/zeros.bin": b"\x00" * (2 * 1024 * 1024)}
    )
    with pytest.raises(UnsafeArchiveError, match="compression ratio"):
        import_mcworld_bytes(bomb)

    # File-vs-directory prefix collision
    collision = _build_zip(
        {"level.dat": _encode_level_dat(), "db": b"file", "db/000001.ldb": b"nested"}
    )
    with pytest.raises(UnsafeArchiveError, match="collision"):
        import_mcworld_bytes(collision)

    # Single-file byte cap
    single_big = _build_zip({"level.dat": _encode_level_dat(), "db/chunk.bin": b"x" * 100})
    with pytest.raises(UnsafeArchiveError, match="size limit"):
        import_mcworld_bytes(single_big, max_single_file_bytes=50)


def test_export_mcworld_filters_excluded_ancestor_symlinks_and_is_deterministic(
    tmp_path: Path,
) -> None:
    snapshot_files = {
        "minecraftWorlds/W1/level.dat": _encode_level_dat("Det"),
        "minecraftWorlds/W1/db/000001.ldb": b"chunk",
        "minecraftWorlds/W1/db/LOCK": b"",
        "minecraftWorlds/W1/item.ent": b"ent",
        "minecraftWorlds/W1/resource_packs/rp1/manifest.json": b"{}",
    }
    out1 = tmp_path / "sub1" / "w1.mcworld"
    out2 = tmp_path / "sub2" / "w1.mcworld"
    export_world_to_mcworld(snapshot_files, "W1", out1)
    export_world_to_mcworld(snapshot_files, "W1", out2)
    assert out1.read_bytes() == out2.read_bytes()
    if os.name == "posix":
        assert (out1.parent.stat().st_mode & 0o777) == 0o700
    reimported = read_mcworld_archive(out1, world_id="W1")
    assert sorted(reimported) == [
        "minecraftWorlds/W1/db/000001.ldb",
        "minecraftWorlds/W1/level.dat",
    ]

    # Ancestor symlink bypass check
    real_parent = tmp_path / "real_parent"
    real_parent.mkdir()
    sym_parent = tmp_path / "sym_parent"
    sym_parent.symlink_to(real_parent)
    with pytest.raises(UnsafeArchiveError, match="symlink"):
        export_world_to_mcworld(snapshot_files, "W1", sym_parent / "nonexistent" / "out.mcworld")

    # Local/central filename mismatch and archive size cap on read
    base = bytearray(_build_zip({"level.dat": _encode_level_dat(), "aaaa.txt": b"123"}))
    idx = base.index(b"aaaa.txt")
    base[idx : idx + 8] = b"bbbb.txt"
    with pytest.raises(UnsafeArchiveError, match="mismatch"):
        import_mcworld_bytes(bytes(base))

    with pytest.raises(UnsafeArchiveError, match="maximum file size"):
        read_mcworld_archive(out1, max_archive_bytes=10)
    with pytest.raises(UnsafeArchiveError, match="positive"):
        read_mcworld_archive(out1, max_archive_bytes=0)

    # chmod failure on non-private newly created dir fails loud on POSIX
    if os.name == "posix":
        orig_mkdir = Path.mkdir
        orig_chmod = os.chmod

        def _non_private_mkdir(
            self: Path, mode: int = 0o777, parents: bool = False, exist_ok: bool = False
        ) -> None:
            _ = mode
            non_priv_mode = stat.S_IRWXU | stat.S_IRGRP | stat.S_IXGRP
            orig_mkdir(self, mode=non_priv_mode, parents=parents, exist_ok=exist_ok)
            orig_chmod(self, non_priv_mode)

        with (
            patch.object(Path, "mkdir", autospec=True, side_effect=_non_private_mkdir),
            patch("worldchest.adapters.mcworld.os.chmod", side_effect=OSError("EPERM")),
            pytest.raises(WorldChestError, match="Failed to set private permissions"),
        ):
            export_world_to_mcworld(snapshot_files, "W1", tmp_path / "bad_perm" / "w1.mcworld")
