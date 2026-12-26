"""Pure-Python reader, writer, and metadata extractor for Bedrock level.dat files."""

from __future__ import annotations

import logging
import struct
from collections.abc import Mapping, Sequence

from worldchest.domain.models import BedrockVersion, GameMode, UnsafeArchiveError, WorldMetadata

_HEADER_SIZE = 8
_MAX_PAYLOAD_BYTES = 16 * 1024 * 1024
_MAX_DEPTH = 64
_MAX_STRING_BYTES = 65_535
_MAX_COLLECTION_LEN = 1_000_000

_LOGGER = logging.getLogger(__name__)

_TAG_END = 0
_TAG_BYTE = 1
_TAG_SHORT = 2
_TAG_INT = 3
_TAG_LONG = 4
_TAG_FLOAT = 5
_TAG_DOUBLE = 6
_TAG_BYTE_ARRAY = 7
_TAG_STRING = 8
_TAG_LIST = 9
_TAG_COMPOUND = 10
_TAG_INT_ARRAY = 11
_TAG_LONG_ARRAY = 12

_VALID_LIST_ELEMENT_TAGS = frozenset(range(_TAG_END, _TAG_LONG_ARRAY + 1))

_SCALAR_SPECS: dict[int, tuple[str, int, bool]] = {
    _TAG_BYTE: ("<b", 1, False),
    _TAG_SHORT: ("<h", 2, False),
    _TAG_INT: ("<i", 4, False),
    _TAG_LONG: ("<q", 8, False),
    _TAG_FLOAT: ("<f", 4, True),
    _TAG_DOUBLE: ("<d", 8, True),
}


class _BufferReader:
    """Bounds-checked little-endian NBT binary reader."""

    def __init__(self, data: bytes, start: int = 0) -> None:
        self._data = data
        self._offset = start

    @property
    def offset(self) -> int:
        return self._offset

    def _read_bytes(self, count: int) -> bytes:
        end = self._offset + count
        if count < 0 or end > len(self._data):
            raise UnsafeArchiveError(
                f"Unexpected end of level.dat payload at offset {self._offset} "
                f"(needed {count} bytes)"
            )
        chunk = self._data[self._offset : end]
        self._offset = end
        return chunk

    def _read_u8(self) -> int:
        return int(struct.unpack("<B", self._read_bytes(1))[0])

    def _read_u16(self) -> int:
        return int(struct.unpack("<H", self._read_bytes(2))[0])

    def _read_i32(self) -> int:
        return int(struct.unpack("<i", self._read_bytes(4))[0])

    def _read_scalar(self, fmt: str, size: int, is_float: bool) -> int | float:
        value = struct.unpack(fmt, self._read_bytes(size))[0]
        return float(value) if is_float else int(value)

    def _read_string(self) -> str:
        length = self._read_u16()
        raw = self._read_bytes(length)
        try:
            return raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise UnsafeArchiveError(
                f"Invalid UTF-8 in NBT string at offset {self._offset - length}: {exc}"
            ) from exc

    @staticmethod
    def _check_collection_len(count: int, label: str) -> None:
        if count > _MAX_COLLECTION_LEN:
            raise UnsafeArchiveError(
                f"{label} length {count} exceeds maximum of {_MAX_COLLECTION_LEN}"
            )

    def _read_byte_array(self) -> bytes:
        count = self._read_i32()
        if count < 0:
            raise UnsafeArchiveError(f"Negative TAG_Byte_Array length: {count}")
        self._check_collection_len(count, "TAG_Byte_Array")
        return self._read_bytes(count)

    def _read_typed_array(self, *, elem_size: int, code: str, label: str) -> list[int]:
        count = self._read_i32()
        if count < 0:
            raise UnsafeArchiveError(f"Negative {label} length: {count}")
        self._check_collection_len(count, label)
        raw = self._read_bytes(count * elem_size)
        if count == 0:
            return []
        return [int(value) for value in struct.unpack(f"<{count}{code}", raw)]

    def _read_list(self, depth: int) -> list[object]:
        if depth > _MAX_DEPTH:
            raise UnsafeArchiveError(f"NBT nesting depth exceeds maximum of {_MAX_DEPTH}")
        elem_type = self._read_u8()
        count = self._read_i32()
        if count < 0:
            raise UnsafeArchiveError(f"Negative TAG_List length: {count}")
        self._check_collection_len(count, "TAG_List")
        if elem_type not in _VALID_LIST_ELEMENT_TAGS:
            raise UnsafeArchiveError(f"Unknown NBT tag id in list: {elem_type}")
        if count == 0:
            return []
        if elem_type == _TAG_END:
            raise UnsafeArchiveError("Non-empty TAG_List cannot use TAG_End elements")
        if count > len(self._data) - self._offset:
            raise UnsafeArchiveError(f"TAG_List length {count} exceeds remaining payload bytes")
        return [self._read_tag_value(elem_type, depth) for _ in range(count)]

    def read_compound(self, depth: int) -> dict[str, object]:
        if depth > _MAX_DEPTH:
            raise UnsafeArchiveError(f"NBT nesting depth exceeds maximum of {_MAX_DEPTH}")
        result: dict[str, object] = {}
        entry_count = 0
        while True:
            if self._offset >= len(self._data):
                raise UnsafeArchiveError("NBT compound is unterminated (missing TAG_End)")
            tag_id = self._read_u8()
            if tag_id == _TAG_END:
                return result
            entry_count += 1
            self._check_collection_len(entry_count, "TAG_Compound")
            name = self._read_string()
            result[name] = self._read_tag_value(tag_id, depth)

    def _read_tag_value(self, tag_id: int, depth: int) -> object:
        scalar = _SCALAR_SPECS.get(tag_id)
        if scalar is not None:
            fmt, size, is_float = scalar
            return self._read_scalar(fmt, size, is_float)
        if tag_id == _TAG_STRING:
            return self._read_string()
        if tag_id == _TAG_BYTE_ARRAY:
            return self._read_byte_array()
        if tag_id == _TAG_INT_ARRAY:
            return self._read_typed_array(elem_size=4, code="i", label="TAG_Int_Array")
        if tag_id == _TAG_LONG_ARRAY:
            return self._read_typed_array(elem_size=8, code="q", label="TAG_Long_Array")
        if tag_id == _TAG_LIST:
            return self._read_list(depth + 1)
        if tag_id == _TAG_COMPOUND:
            return self.read_compound(depth + 1)
        raise UnsafeArchiveError(f"Unknown NBT tag id: {tag_id}")


def parse_bedrock_level_dat(data: bytes) -> dict[str, object]:
    """Parse a Minecraft Bedrock little-endian level.dat buffer into its root compound."""
    if len(data) < _HEADER_SIZE:
        raise UnsafeArchiveError(
            f"level.dat header is truncated ({len(data)} bytes; expected at least {_HEADER_SIZE})"
        )
    _storage_version, payload_length = struct.unpack_from("<II", data, 0)
    if payload_length > _MAX_PAYLOAD_BYTES:
        raise UnsafeArchiveError(
            f"level.dat payload length {payload_length} exceeds maximum of {_MAX_PAYLOAD_BYTES}"
        )
    actual_payload = len(data) - _HEADER_SIZE
    if actual_payload < payload_length:
        raise UnsafeArchiveError(
            f"level.dat payload is truncated (got {actual_payload} bytes, header says "
            f"{payload_length})"
        )
    if actual_payload > payload_length:
        raise UnsafeArchiveError(
            f"level.dat has trailing bytes beyond declared payload length "
            f"(got {actual_payload}, header says {payload_length})"
        )

    reader = _BufferReader(data, start=_HEADER_SIZE)
    root_tag_id = reader._read_u8()
    if root_tag_id != _TAG_COMPOUND:
        raise UnsafeArchiveError(f"level.dat root tag must be TAG_Compound, got {root_tag_id}")
    reader._read_string()
    root = reader.read_compound(depth=0)
    if reader.offset != len(data):
        raise UnsafeArchiveError(
            f"level.dat has trailing unconsumed bytes ({len(data) - reader.offset} remaining)"
        )
    return root


def _encode_nbt_string(value: str) -> bytes:
    encoded = value.encode("utf-8")
    if len(encoded) > _MAX_STRING_BYTES:
        raise ValueError(f"NBT string exceeds {_MAX_STRING_BYTES} UTF-8 bytes")
    return struct.pack("<H", len(encoded)) + encoded


def _tag_byte(name: str, value: int) -> bytes:
    return bytes([_TAG_BYTE]) + _encode_nbt_string(name) + struct.pack("<b", value)


def _tag_int(name: str, value: int) -> bytes:
    return bytes([_TAG_INT]) + _encode_nbt_string(name) + struct.pack("<i", value)


def _tag_long(name: str, value: int) -> bytes:
    return bytes([_TAG_LONG]) + _encode_nbt_string(name) + struct.pack("<q", value)


def _tag_string(name: str, value: str) -> bytes:
    return bytes([_TAG_STRING]) + _encode_nbt_string(name) + _encode_nbt_string(value)


def _tag_int_list(name: str, values: Sequence[int]) -> bytes:
    header = (
        bytes([_TAG_LIST])
        + _encode_nbt_string(name)
        + bytes([_TAG_INT])
        + struct.pack("<i", len(values))
    )
    body = b"".join(struct.pack("<i", int(value)) for value in values)
    return header + body


def build_bedrock_level_dat(
    *,
    level_name: str,
    min_compatible_version: Sequence[int] = (26, 70, 0, 0, 0),
    last_opened_version: Sequence[int] | None = None,
    last_played: int = 1_766_700_000,
    game_type: int = 0,
    random_seed: int = 42,
    experiments: Mapping[str, bool] | None = None,
    storage_version: int = 10,
) -> bytes:
    """Build an authentic Bedrock little-endian level.dat buffer."""
    opened = min_compatible_version if last_opened_version is None else last_opened_version
    parts: list[bytes] = [
        _tag_string("LevelName", level_name),
        _tag_int_list("MinimumCompatibleClientVersion", min_compatible_version),
        _tag_int_list("lastOpenedWithVersion", opened),
        _tag_long("LastPlayed", last_played),
        _tag_int("GameType", game_type),
        _tag_long("RandomSeed", random_seed),
    ]
    if experiments is not None:
        exp_body = b"".join(
            _tag_byte(key, 1 if enabled else 0) for key, enabled in experiments.items()
        )
        parts.append(
            bytes([_TAG_COMPOUND]) + _encode_nbt_string("experiments") + exp_body + b"\x00"
        )
    payload = bytes([_TAG_COMPOUND]) + _encode_nbt_string("") + b"".join(parts) + b"\x00"
    return struct.pack("<II", storage_version, len(payload)) + payload


def _extract_version(raw: object) -> BedrockVersion | None:
    if (
        isinstance(raw, list)
        and 0 < len(raw) <= 5
        and all(isinstance(item, int) and not isinstance(item, bool) and item >= 0 for item in raw)
    ):
        return BedrockVersion.from_sequence(raw)
    return None


def _extract_int(raw: object) -> int | None:
    if isinstance(raw, bool) or not isinstance(raw, int):
        return None
    return raw


def _decode_fallback_name(world_files: Mapping[str, bytes]) -> str | None:
    fallback_bytes = world_files.get("levelname.txt")
    if fallback_bytes is None:
        return None
    try:
        decoded = fallback_bytes.decode("utf-8").strip()
    except UnicodeDecodeError:
        return None
    return decoded or None


def _resolve_level_name(
    world_id: str,
    root: Mapping[str, object],
    world_files: Mapping[str, bytes],
    warnings: list[str],
) -> str:
    raw_name = root.get("LevelName")
    sibling = _decode_fallback_name(world_files)
    if isinstance(raw_name, str) and raw_name.strip():
        if sibling is not None and sibling != raw_name.strip():
            warnings.append(
                f"World '{world_id}': LevelName {raw_name!r} differs from "
                f"levelname.txt {sibling!r}; using LevelName."
            )
        return raw_name
    if sibling is not None:
        return sibling
    return world_id


def extract_world_metadata(world_id: str, world_files: Mapping[str, bytes]) -> WorldMetadata:
    """Extract typed WorldMetadata, logging any structured warnings."""
    metadata, warnings = extract_world_metadata_with_warnings(world_id, world_files)
    for warning in warnings:
        _LOGGER.warning("%s", warning)
    return metadata


def extract_world_metadata_with_warnings(
    world_id: str, world_files: Mapping[str, bytes]
) -> tuple[WorldMetadata, tuple[str, ...]]:
    """Extract WorldMetadata plus warnings; corrupt level.dat falls back safely (FR-04)."""
    if "level.dat" not in world_files:
        raise UnsafeArchiveError(f"World '{world_id}' is missing required level.dat")
    warnings: list[str] = []
    try:
        root = parse_bedrock_level_dat(world_files["level.dat"])
    except UnsafeArchiveError as exc:
        warnings.append(
            f"World '{world_id}': level.dat could not be parsed ({exc}); "
            "falling back to levelname.txt or folder ID."
        )
        root = {}
    level_name = _resolve_level_name(world_id, root, world_files, warnings)
    game_type_raw = _extract_int(root.get("GameType"))
    experiments = root.get("experiments")
    has_experimental_flags = isinstance(experiments, Mapping) and any(
        bool(value) for value in experiments.values()
    )
    metadata = WorldMetadata(
        world_id=world_id,
        level_name=level_name,
        min_compatible_version=_extract_version(root.get("MinimumCompatibleClientVersion")),
        last_opened_version=_extract_version(root.get("lastOpenedWithVersion")),
        last_played_epoch=_extract_int(root.get("LastPlayed")),
        game_mode=(
            GameMode.from_int(game_type_raw) if game_type_raw is not None else GameMode.UNKNOWN
        ),
        total_bytes=sum(len(content) for content in world_files.values()),
        file_count=len(world_files),
        ldb_file_count=sum(1 for path in world_files if path.lower().endswith(".ldb")),
        is_default_my_world=level_name.strip().lower() == "my world",
        has_experimental_flags=has_experimental_flags,
    )
    return metadata, tuple(warnings)
