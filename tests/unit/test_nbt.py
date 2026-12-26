"""Unit tests for the pure-Python Bedrock little-endian level.dat NBT parser."""

from __future__ import annotations

import struct

import pytest

from worldchest.domain.models import BedrockVersion, GameMode, UnsafeArchiveError
from worldchest.domain.nbt import (
    build_bedrock_level_dat,
    extract_world_metadata,
    parse_bedrock_level_dat,
)


def _pack_name(name: str) -> bytes:
    encoded = name.encode("utf-8")
    return struct.pack("<H", len(encoded)) + encoded


def _wrap_level_dat(compound_body: bytes, storage_version: int = 10) -> bytes:
    payload = b"\x0a" + _pack_name("") + compound_body + b"\x00"
    return struct.pack("<II", storage_version, len(payload)) + payload


def test_build_and_parse_round_trip_with_experiments() -> None:
    raw = build_bedrock_level_dat(
        level_name="Castle Oak",
        min_compatible_version=(26, 70, 0, 0, 0),
        last_opened_version=(26, 71, 2, 0, 0),
        last_played=1_766_700_123,
        game_type=1,
        random_seed=-9876543210,
        experiments={"next_major_update": True, "old_toggle": False},
        storage_version=10,
    )
    storage_version, payload_length = struct.unpack_from("<II", raw, 0)
    assert storage_version == 10
    assert payload_length == len(raw) - 8

    parsed = parse_bedrock_level_dat(raw)
    assert parsed["LevelName"] == "Castle Oak"
    assert parsed["MinimumCompatibleClientVersion"] == [26, 70, 0, 0, 0]
    assert parsed["lastOpenedWithVersion"] == [26, 71, 2, 0, 0]
    assert parsed["LastPlayed"] == 1_766_700_123
    assert parsed["GameType"] == 1
    assert parsed["RandomSeed"] == -9876543210
    assert parsed["experiments"] == {"next_major_update": 1, "old_toggle": 0}


def test_parse_all_bedrock_nbt_tag_types() -> None:
    body = b"".join(
        [
            b"\x01" + _pack_name("byte_val") + struct.pack("<b", -5),
            b"\x02" + _pack_name("short_val") + struct.pack("<h", -1234),
            b"\x03" + _pack_name("int_val") + struct.pack("<i", 123456),
            b"\x04" + _pack_name("long_val") + struct.pack("<q", -9_000_000_000),
            b"\x05" + _pack_name("float_val") + struct.pack("<f", 1.5),
            b"\x06" + _pack_name("double_val") + struct.pack("<d", 3.25),
            b"\x07" + _pack_name("bytes_val") + struct.pack("<i", 3) + b"\x01\x02\xff",
            b"\x08" + _pack_name("str_val") + _pack_name("Redstone Lab"),
            b"\x09" + _pack_name("empty_list") + b"\x00" + struct.pack("<i", 0),
            (
                b"\x09"
                + _pack_name("int_list")
                + b"\x03"
                + struct.pack("<i", 2)
                + struct.pack("<ii", 10, 20)
            ),
            (
                b"\x09"
                + _pack_name("compound_list")
                + b"\x0a"
                + struct.pack("<i", 1)
                + b"\x08"
                + _pack_name("k")
                + _pack_name("v")
                + b"\x00"
            ),
            b"\x0a" + _pack_name("nested") + b"\x01" + _pack_name("flag") + b"\x01" + b"\x00",
            b"\x0b" + _pack_name("empty_ints") + struct.pack("<i", 0),
            (b"\x0b" + _pack_name("int_arr") + struct.pack("<i", 2) + struct.pack("<ii", -7, 42)),
            b"\x0c" + _pack_name("empty_longs") + struct.pack("<i", 0),
            (
                b"\x0c"
                + _pack_name("long_arr")
                + struct.pack("<i", 2)
                + struct.pack("<qq", -1_000_000_000_000, 2_000_000_000_000)
            ),
        ]
    )
    parsed = parse_bedrock_level_dat(_wrap_level_dat(body))
    assert parsed["byte_val"] == -5
    assert parsed["short_val"] == -1234
    assert parsed["int_val"] == 123456
    assert parsed["long_val"] == -9_000_000_000
    assert parsed["float_val"] == pytest.approx(1.5)
    assert parsed["double_val"] == pytest.approx(3.25)
    assert parsed["bytes_val"] == b"\x01\x02\xff"
    assert parsed["str_val"] == "Redstone Lab"
    assert parsed["empty_list"] == []
    assert parsed["int_list"] == [10, 20]
    assert parsed["compound_list"] == [{"k": "v"}]
    assert parsed["nested"] == {"flag": 1}
    assert parsed["empty_ints"] == []
    assert parsed["int_arr"] == [-7, 42]
    assert parsed["empty_longs"] == []
    assert parsed["long_arr"] == [-1_000_000_000_000, 2_000_000_000_000]


def test_parse_rejects_short_header_and_length_mismatches() -> None:
    with pytest.raises(UnsafeArchiveError, match="header"):
        parse_bedrock_level_dat(b"\x0a\x00\x00")

    valid = build_bedrock_level_dat(level_name="Castle Oak")
    with pytest.raises(UnsafeArchiveError, match="truncated"):
        parse_bedrock_level_dat(valid[:-1])

    with pytest.raises(UnsafeArchiveError, match="trailing"):
        parse_bedrock_level_dat(valid + b"\x00")


def test_parse_rejects_oversized_payload_header() -> None:
    oversized_header = struct.pack("<II", 10, 16 * 1024 * 1024 + 1)
    with pytest.raises(UnsafeArchiveError, match="maximum"):
        parse_bedrock_level_dat(oversized_header)


def test_parse_rejects_non_compound_root_and_unconsumed_payload() -> None:
    bad_root = b"\x03" + _pack_name("") + struct.pack("<i", 1)
    with pytest.raises(UnsafeArchiveError, match="TAG_Compound"):
        parse_bedrock_level_dat(struct.pack("<II", 10, len(bad_root)) + bad_root)

    with_extra_inside_declared = b"\x0a" + _pack_name("") + b"\x00" + b"\x99"
    with pytest.raises(UnsafeArchiveError, match="trailing"):
        parse_bedrock_level_dat(
            struct.pack("<II", 10, len(with_extra_inside_declared)) + with_extra_inside_declared
        )


def test_parse_rejects_unknown_tag_and_missing_end() -> None:
    unknown_tag = _wrap_level_dat(b"\x55" + _pack_name("bad"))
    with pytest.raises(UnsafeArchiveError, match="Unknown NBT tag"):
        parse_bedrock_level_dat(unknown_tag)

    missing_end_payload = b"\x0a" + _pack_name("") + b"\x01" + _pack_name("a") + b"\x01"
    with pytest.raises(UnsafeArchiveError, match="unterminated"):
        parse_bedrock_level_dat(
            struct.pack("<II", 10, len(missing_end_payload)) + missing_end_payload
        )


@pytest.mark.parametrize(
    "bad_body",
    [
        b"\x07" + _pack_name("ba") + struct.pack("<i", -1),
        b"\x0b" + _pack_name("ia") + struct.pack("<i", -2),
        b"\x0c" + _pack_name("la") + struct.pack("<i", -3),
        b"\x09" + _pack_name("lst") + b"\x03" + struct.pack("<i", -1),
        b"\x09" + _pack_name("bad_elem") + b"\x7f" + struct.pack("<i", 0),
        b"\x09" + _pack_name("end_elem") + b"\x00" + struct.pack("<i", 1),
        b"\x09" + _pack_name("huge_lst") + b"\x01" + struct.pack("<i", 10_000),
        b"\x08" + _pack_name("trunc_str") + struct.pack("<H", 10) + b"abc",
        b"\x07" + _pack_name("trunc_ba") + struct.pack("<i", 10) + b"ab",
        b"\x0b" + _pack_name("trunc_ia") + struct.pack("<i", 3) + b"\x00\x00",
        b"\x0c" + _pack_name("trunc_la") + struct.pack("<i", 2) + b"\x00\x00",
    ],
)
def test_parse_rejects_negative_and_truncated_lengths(bad_body: bytes) -> None:
    with pytest.raises(UnsafeArchiveError):
        parse_bedrock_level_dat(_wrap_level_dat(bad_body))


def test_parse_rejects_excessive_nesting_depth_for_compounds_and_lists() -> None:
    compound_body = b""
    for idx in range(66):
        compound_body = b"\x0a" + _pack_name(f"c{idx}") + compound_body + b"\x00"
    with pytest.raises(UnsafeArchiveError, match="depth"):
        parse_bedrock_level_dat(_wrap_level_dat(compound_body))

    list_body = b"\x00" + struct.pack("<i", 0)
    for _ in range(66):
        list_body = b"\x09" + struct.pack("<i", 1) + list_body
    wrapped_list = b"\x09" + _pack_name("deep") + list_body
    with pytest.raises(UnsafeArchiveError, match="depth"):
        parse_bedrock_level_dat(_wrap_level_dat(wrapped_list))


def test_build_rejects_overlong_string() -> None:
    with pytest.raises(ValueError, match="65535"):
        build_bedrock_level_dat(level_name="x" * 70_000)


def test_extract_world_metadata_happy_path() -> None:
    level_dat = build_bedrock_level_dat(
        level_name="Castle Oak",
        min_compatible_version=(26, 70, 0, 0, 0),
        last_opened_version=(26, 71, 0, 0, 0),
        last_played=1_766_700_000,
        game_type=2,
        experiments={"beta_api": True},
    )
    world_files = {
        "level.dat": level_dat,
        "levelname.txt": b"Castle Oak",
        "db/000005.ldb": b"a" * 128,
        "db/000006.LDB": b"b" * 64,
        "db/MANIFEST-000001": b"c" * 32,
    }
    meta = extract_world_metadata("-3yMZcw6CwA=", world_files)
    assert meta.world_id == "-3yMZcw6CwA="
    assert meta.level_name == "Castle Oak"
    assert meta.min_compatible_version == BedrockVersion((26, 70, 0, 0, 0))
    assert meta.last_opened_version == BedrockVersion((26, 71, 0, 0, 0))
    assert meta.last_played_epoch == 1_766_700_000
    assert meta.game_mode is GameMode.ADVENTURE
    assert meta.total_bytes == sum(len(data) for data in world_files.values())
    assert meta.file_count == 5
    assert meta.ldb_file_count == 2
    assert meta.is_default_my_world is False
    assert meta.has_experimental_flags is True


def test_extract_world_metadata_fallbacks_and_default_my_world() -> None:
    empty_level_dat = _wrap_level_dat(b"\x08" + _pack_name("LevelName") + _pack_name("   "))
    meta_txt = extract_world_metadata(
        "world-a",
        {"level.dat": empty_level_dat, "levelname.txt": b"  My World \n"},
    )
    assert meta_txt.level_name == "My World"
    assert meta_txt.is_default_my_world is True
    assert meta_txt.min_compatible_version is None
    assert meta_txt.last_opened_version is None
    assert meta_txt.last_played_epoch is None
    assert meta_txt.game_mode is GameMode.UNKNOWN
    assert meta_txt.has_experimental_flags is False

    meta_id = extract_world_metadata("world-b", {"level.dat": _wrap_level_dat(b"")})
    assert meta_id.level_name == "world-b"
    assert meta_id.is_default_my_world is False

    meta_blank_txt = extract_world_metadata(
        "world-c", {"level.dat": _wrap_level_dat(b""), "levelname.txt": b"   \n"}
    )
    assert meta_blank_txt.level_name == "world-c"


def test_extract_world_metadata_missing_level_dat_raises() -> None:
    with pytest.raises(UnsafeArchiveError, match="level.dat"):
        extract_world_metadata("world-missing", {"levelname.txt": b"Orphan"})


def test_extract_version_rejects_oversized_sequence() -> None:
    from worldchest.domain.nbt import _extract_version

    assert _extract_version([1, 2, 3, 4, 5, 6]) is None
    assert _extract_version([1, 2, 3, 4, 5]) is not None


def test_invalid_utf8_nbt_string_is_rejected() -> None:
    body = b"\x08" + _pack_name("LevelName") + struct.pack("<H", 2) + b"\xff\xfe"
    with pytest.raises(UnsafeArchiveError, match="UTF-8"):
        parse_bedrock_level_dat(_wrap_level_dat(body))


def test_oversized_collection_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    body = b"\x09" + _pack_name("L") + b"\x0a" + struct.pack("<i", 1_000_001) + b"\x00" * 1_100_000
    with pytest.raises(UnsafeArchiveError, match="exceeds maximum"):
        parse_bedrock_level_dat(_wrap_level_dat(body))
    byte_array = b"\x07" + _pack_name("B") + struct.pack("<i", 1_000_001)
    with pytest.raises(UnsafeArchiveError, match="exceeds maximum"):
        parse_bedrock_level_dat(_wrap_level_dat(byte_array))

    monkeypatch.setattr("worldchest.domain.nbt._MAX_COLLECTION_LEN", 3)
    four_entries = b"".join(b"\x01" + _pack_name(f"k{i}") + b"\x01" for i in range(4))
    with pytest.raises(UnsafeArchiveError, match="TAG_Compound length 4"):
        parse_bedrock_level_dat(_wrap_level_dat(four_entries))
    dup_entries = b"".join(b"\x01" + _pack_name("dup") + b"\x01" for _ in range(4))
    with pytest.raises(UnsafeArchiveError, match="TAG_Compound length 4"):
        parse_bedrock_level_dat(_wrap_level_dat(dup_entries))
    int_array = b"\x0b" + _pack_name("I") + struct.pack("<i", 4) + struct.pack("<4i", 1, 2, 3, 4)
    with pytest.raises(UnsafeArchiveError, match="TAG_Int_Array length 4"):
        parse_bedrock_level_dat(_wrap_level_dat(int_array))


def test_corrupt_level_dat_falls_back_to_levelname_txt(caplog: pytest.LogCaptureFixture) -> None:
    meta = extract_world_metadata("w1", {"level.dat": b"\x0a\x00\x00", "levelname.txt": b"Castle"})
    assert meta.level_name == "Castle"
    assert meta.min_compatible_version is None
    assert "could not be parsed" in caplog.text


def test_corrupt_level_dat_and_invalid_fallback_uses_world_id() -> None:
    meta = extract_world_metadata("w1", {"level.dat": b"bad", "levelname.txt": b"\xff\xfe"})
    assert meta.level_name == "w1"


def test_levelname_mismatch_is_logged(caplog: pytest.LogCaptureFixture) -> None:
    files = {
        "level.dat": build_bedrock_level_dat(level_name="Castle"),
        "levelname.txt": b"My World",
    }
    meta = extract_world_metadata("w1", files)
    assert meta.level_name == "Castle"
    assert "differs from levelname.txt" in caplog.text
