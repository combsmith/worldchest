"""Immutable domain value objects, aggregates, and error hierarchy."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import Enum, StrEnum

_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{2,80}$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_MD5_RE = re.compile(r"^[0-9a-f]{32}$")
_SOURCE_KINDS = frozenset({"folder", "adb", "mcworld"})
_TARGET_KINDS = frozenset({"folder", "adb"})
_MAX_LABEL_LEN = 200
_MAX_NOTE_LEN = 500


class WorldChestError(Exception):
    """Base error for all expected WorldChest domain and workflow failures."""


class ConsentRequiredError(WorldChestError):
    """Raised when an operation runs without active adult parent/guardian consent."""


class VersionIncompatibleError(WorldChestError):
    """Raised when a target Bedrock build is older than a world's minimum required build."""


class IntegrityMismatchError(WorldChestError):
    """Raised when a vault blob is missing, truncated, or fails hash verification."""


class UnsafeArchiveError(WorldChestError):
    """Raised when an archive, tar stream, or path violates safety boundaries."""


class DeviceAccessError(WorldChestError):
    """Raised when an Android ADB device or local folder cannot be read or restored."""


class SnapshotNotFoundError(WorldChestError):
    """Raised when a requested snapshot or receipt identifier does not exist."""


class StorageLocation(StrEnum):
    """Minecraft Bedrock Android storage mode."""

    EXTERNAL = "external"
    APPLICATION = "application"
    UNKNOWN = "unknown"


class GameMode(int, Enum):
    """Minecraft Bedrock GameType integer values stored in level.dat."""

    SURVIVAL = 0
    CREATIVE = 1
    ADVENTURE = 2
    SPECTATOR = 6
    UNKNOWN = -1

    @classmethod
    def from_int(cls, value: int) -> GameMode:
        """Convert an arbitrary NBT integer into a typed GameMode."""
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError(f"Expected integer GameMode value, got {value!r}")
        for member in cls:
            if member.value == value:
                return member
        return cls.UNKNOWN


def _require_str(data: Mapping[str, object], key: str) -> str:
    value = data.get(key)
    if not isinstance(value, str):
        raise ValueError(f"Expected string field '{key}'")
    return value


def _require_int(data: Mapping[str, object], key: str) -> int:
    value = data.get(key)
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"Expected integer field '{key}'")
    return value


def _require_bool(data: Mapping[str, object], key: str) -> bool:
    value = data.get(key)
    if not isinstance(value, bool):
        raise ValueError(f"Expected boolean field '{key}'")
    return value


def _optional_str(data: Mapping[str, object], key: str) -> str | None:
    value = data.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"Expected string or null field '{key}'")
    return value


def _optional_int(data: Mapping[str, object], key: str) -> int | None:
    value = data.get(key)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"Expected integer or null field '{key}'")
    return value


def _validate_non_empty_str(value: str, field_name: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Field '{field_name}' must be a non-empty string")


def _validate_non_negative_int(value: int, field_name: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"Field '{field_name}' must be a non-negative integer")


def _validate_identifier(value: str, field_name: str) -> None:
    if not isinstance(value, str) or _ID_RE.fullmatch(value) is None:
        raise ValueError(f"Invalid {field_name}: {value!r}")


def _validate_schema_version(data: Mapping[str, object]) -> None:
    version = _require_int(data, "schema_version")
    if version != 1:
        raise ValueError(f"Unsupported schema_version: {version!r}")


def _require_str_list(data: Mapping[str, object], key: str) -> tuple[str, ...]:
    raw = data.get(key)
    if not isinstance(raw, list):
        raise ValueError(f"Expected list field '{key}'")
    items: list[str] = []
    for item in raw:
        if not isinstance(item, str) or not item:
            raise ValueError(f"Field '{key}' must contain non-empty strings")
        items.append(item)
    return tuple(items)


@dataclass(frozen=True, order=True)
class BedrockVersion:
    """Five-part Minecraft Bedrock client version tuple (comparable lexicographically)."""

    parts: tuple[int, int, int, int, int]

    def __post_init__(self) -> None:
        """Validate 5 non-negative non-boolean integer components."""
        if len(self.parts) != 5:
            raise ValueError(f"BedrockVersion requires exactly 5 parts, got {len(self.parts)}")
        for item in self.parts:
            _validate_non_negative_int(item, "BedrockVersion.parts")

    def __str__(self) -> str:
        """Format using at least three components, trimming trailing zero build slots."""
        trimmed = list(self.parts)
        while len(trimmed) > 3 and trimmed[-1] == 0:
            trimmed.pop()
        return ".".join(str(part) for part in trimmed)

    def to_list(self) -> list[int]:
        """Serialize all five integer components for JSON manifests."""
        return list(self.parts)

    @classmethod
    def from_sequence(cls, seq: Sequence[int]) -> BedrockVersion:
        """Construct a 5-part BedrockVersion, zero-padding shorter tuples."""
        if not seq:
            raise ValueError("Bedrock version sequence cannot be empty")
        if len(seq) > 5:
            raise ValueError(f"Too many components in Bedrock version sequence: {len(seq)}")
        normalized: list[int] = []
        for item in seq:
            if isinstance(item, bool) or not isinstance(item, int) or item < 0:
                raise ValueError(f"Invalid Bedrock version component: {item!r}")
            normalized.append(item)
        while len(normalized) < 5:
            normalized.append(0)
        return cls(
            parts=(normalized[0], normalized[1], normalized[2], normalized[3], normalized[4])
        )

    @classmethod
    def parse(cls, version_str: str) -> BedrockVersion:
        """Parse a dotted Bedrock version string such as '26.70' or '1.21.70.02'."""
        cleaned = version_str.strip()
        if not cleaned:
            raise ValueError("Bedrock version string cannot be empty")
        tokens = cleaned.split(".")
        if len(tokens) > 5:
            raise ValueError(f"Too many components in Bedrock version: {version_str!r}")
        nums: list[int] = []
        for token in tokens:
            if not token.isdigit():
                raise ValueError(f"Invalid Bedrock version string: {version_str!r}")
            nums.append(int(token))
        return cls.from_sequence(nums)

    @classmethod
    def from_optional_raw(cls, raw: object) -> BedrockVersion | None:
        """Deserialize an optional JSON version (list of ints or dotted string)."""
        if raw is None:
            return None
        if isinstance(raw, str):
            return cls.parse(raw)
        if isinstance(raw, list) and all(
            isinstance(x, int) and not isinstance(x, bool) for x in raw
        ):
            return cls.from_sequence(raw)
        raise ValueError(f"Invalid Bedrock version value: {raw!r}")


@dataclass(frozen=True)
class ParentConsentRecord:
    """Attestation that an adult parent or guardian authorized local vault access."""

    guardian_confirmed_adult: bool
    guardian_label: str
    consented_at: str
    policy_version: str = "1.0"

    def __post_init__(self) -> None:
        """Validate consent fields against vault.v1.json invariants."""
        _validate_non_empty_str(self.guardian_label, "guardian_label")
        _validate_non_empty_str(self.consented_at, "consented_at")
        _validate_non_empty_str(self.policy_version, "policy_version")

    def to_dict(self) -> dict[str, object]:
        """Serialize consent record to a JSON-compatible dictionary."""
        return {
            "guardian_confirmed_adult": self.guardian_confirmed_adult,
            "guardian_label": self.guardian_label,
            "consented_at": self.consented_at,
            "policy_version": self.policy_version,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> ParentConsentRecord:
        """Deserialize and validate a stored consent record."""
        policy_version = _require_str(data, "policy_version") if "policy_version" in data else "1.0"
        return cls(
            guardian_confirmed_adult=_require_bool(data, "guardian_confirmed_adult"),
            guardian_label=_require_str(data, "guardian_label"),
            consented_at=_require_str(data, "consented_at"),
            policy_version=policy_version,
        )


@dataclass(frozen=True)
class WorldMetadata:
    """Metadata extracted from a single Bedrock world directory."""

    world_id: str
    level_name: str
    min_compatible_version: BedrockVersion | None
    last_opened_version: BedrockVersion | None
    last_played_epoch: int | None
    game_mode: GameMode
    total_bytes: int
    file_count: int
    ldb_file_count: int
    is_default_my_world: bool
    has_experimental_flags: bool

    def __post_init__(self) -> None:
        """Validate world metadata invariants against snapshot.v1.json."""
        _validate_non_empty_str(self.world_id, "world_id")
        _validate_non_negative_int(self.total_bytes, "total_bytes")
        _validate_non_negative_int(self.file_count, "file_count")
        _validate_non_negative_int(self.ldb_file_count, "ldb_file_count")

    def to_dict(self) -> dict[str, object]:
        """Serialize world metadata to JSON-compatible dict."""
        return {
            "world_id": self.world_id,
            "level_name": self.level_name,
            "min_compatible_version": (
                self.min_compatible_version.to_list()
                if self.min_compatible_version is not None
                else None
            ),
            "last_opened_version": (
                self.last_opened_version.to_list() if self.last_opened_version is not None else None
            ),
            "last_played_epoch": self.last_played_epoch,
            "game_mode": self.game_mode.value,
            "total_bytes": self.total_bytes,
            "file_count": self.file_count,
            "ldb_file_count": self.ldb_file_count,
            "is_default_my_world": self.is_default_my_world,
            "has_experimental_flags": self.has_experimental_flags,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> WorldMetadata:
        """Deserialize world metadata from a snapshot manifest dictionary."""
        return cls(
            world_id=_require_str(data, "world_id"),
            level_name=_require_str(data, "level_name"),
            min_compatible_version=BedrockVersion.from_optional_raw(
                data.get("min_compatible_version")
            ),
            last_opened_version=BedrockVersion.from_optional_raw(data.get("last_opened_version")),
            last_played_epoch=_optional_int(data, "last_played_epoch"),
            game_mode=GameMode.from_int(_require_int(data, "game_mode")),
            total_bytes=_require_int(data, "total_bytes"),
            file_count=_require_int(data, "file_count"),
            ldb_file_count=_require_int(data, "ldb_file_count"),
            is_default_my_world=_require_bool(data, "is_default_my_world"),
            has_experimental_flags=_require_bool(data, "has_experimental_flags"),
        )


@dataclass(frozen=True)
class SnapshotFileEntry:
    """Content-addressed file entry inside a snapshot manifest."""

    relative_path: str
    content_hash: str
    md5_digest: str
    size_bytes: int
    is_immutable_ldb: bool

    def __post_init__(self) -> None:
        """Validate digest formats, non-empty relative path, and non-negative size."""
        _validate_non_empty_str(self.relative_path, "relative_path")
        if _SHA256_RE.fullmatch(self.content_hash) is None:
            raise ValueError(f"Invalid SHA-256 content_hash: {self.content_hash!r}")
        if _MD5_RE.fullmatch(self.md5_digest) is None:
            raise ValueError(f"Invalid MD5 digest: {self.md5_digest!r}")
        _validate_non_negative_int(self.size_bytes, "size_bytes")

    def to_dict(self) -> dict[str, object]:
        """Serialize file entry to JSON-compatible dict."""
        return {
            "relative_path": self.relative_path,
            "content_hash": self.content_hash,
            "md5_digest": self.md5_digest,
            "size_bytes": self.size_bytes,
            "is_immutable_ldb": self.is_immutable_ldb,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> SnapshotFileEntry:
        """Deserialize file entry from JSON dictionary."""
        return cls(
            relative_path=_require_str(data, "relative_path"),
            content_hash=_require_str(data, "content_hash"),
            md5_digest=_require_str(data, "md5_digest"),
            size_bytes=_require_int(data, "size_bytes"),
            is_immutable_ldb=_require_bool(data, "is_immutable_ldb"),
        )


@dataclass(frozen=True)
class SnapshotManifest:
    """Immutable manifest describing a point-in-time vault snapshot."""

    snapshot_id: str
    created_at: str
    source_kind: str
    source_label: str
    source_game_version: BedrockVersion | None
    note: str
    worlds: tuple[WorldMetadata, ...]
    files: tuple[SnapshotFileEntry, ...]
    total_bytes: int
    newly_stored_bytes: int
    deduplicated_bytes: int

    def __post_init__(self) -> None:
        """Validate snapshot manifest invariants against snapshot.v1.json."""
        _validate_identifier(self.snapshot_id, "snapshot_id")
        _validate_non_empty_str(self.created_at, "created_at")
        if self.source_kind not in _SOURCE_KINDS:
            raise ValueError(f"Invalid source_kind: {self.source_kind!r}")
        if len(self.source_label) > _MAX_LABEL_LEN:
            raise ValueError(f"source_label exceeds maximum length {_MAX_LABEL_LEN}")
        if len(self.note) > _MAX_NOTE_LEN:
            raise ValueError(f"note exceeds maximum length {_MAX_NOTE_LEN}")
        _validate_non_negative_int(self.total_bytes, "total_bytes")
        _validate_non_negative_int(self.newly_stored_bytes, "newly_stored_bytes")
        _validate_non_negative_int(self.deduplicated_bytes, "deduplicated_bytes")

    def to_dict(self) -> dict[str, object]:
        """Serialize snapshot manifest to JSON-compatible dict."""
        return {
            "schema_version": 1,
            "snapshot_id": self.snapshot_id,
            "created_at": self.created_at,
            "source_kind": self.source_kind,
            "source_label": self.source_label,
            "source_game_version": (
                self.source_game_version.to_list() if self.source_game_version is not None else None
            ),
            "note": self.note,
            "worlds": [world.to_dict() for world in self.worlds],
            "files": [entry.to_dict() for entry in self.files],
            "total_bytes": self.total_bytes,
            "newly_stored_bytes": self.newly_stored_bytes,
            "deduplicated_bytes": self.deduplicated_bytes,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> SnapshotManifest:
        """Deserialize snapshot manifest from JSON dictionary."""
        _validate_schema_version(data)
        raw_worlds = data.get("worlds")
        raw_files = data.get("files")
        if not isinstance(raw_worlds, list) or not isinstance(raw_files, list):
            raise ValueError("Snapshot manifest requires 'worlds' and 'files' lists")
        worlds: list[WorldMetadata] = []
        for item in raw_worlds:
            if not isinstance(item, Mapping):
                raise ValueError("Snapshot manifest 'worlds' entries must be objects")
            worlds.append(WorldMetadata.from_dict(item))
        files: list[SnapshotFileEntry] = []
        for item in raw_files:
            if not isinstance(item, Mapping):
                raise ValueError("Snapshot manifest 'files' entries must be objects")
            files.append(SnapshotFileEntry.from_dict(item))
        return cls(
            snapshot_id=_require_str(data, "snapshot_id"),
            created_at=_require_str(data, "created_at"),
            source_kind=_require_str(data, "source_kind"),
            source_label=_require_str(data, "source_label"),
            source_game_version=BedrockVersion.from_optional_raw(data.get("source_game_version")),
            note=_require_str(data, "note"),
            worlds=tuple(worlds),
            files=tuple(files),
            total_bytes=_require_int(data, "total_bytes"),
            newly_stored_bytes=_require_int(data, "newly_stored_bytes"),
            deduplicated_bytes=_require_int(data, "deduplicated_bytes"),
        )


@dataclass(frozen=True)
class RestoreReceipt:
    """Audit record for a restore/rewind operation and Criterion (c) load verification."""

    receipt_id: str
    restored_at: str
    snapshot_id: str
    target_kind: str
    target_label: str
    target_game_version: BedrockVersion | None
    world_ids: tuple[str, ...]
    staged_backup_path: str | None
    verified_world_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        """Validate restore receipt invariants against receipt.v1.json."""
        _validate_identifier(self.receipt_id, "receipt_id")
        _validate_non_empty_str(self.restored_at, "restored_at")
        _validate_non_empty_str(self.snapshot_id, "snapshot_id")
        if self.target_kind not in _TARGET_KINDS:
            raise ValueError(f"Invalid target_kind: {self.target_kind!r}")
        if len(self.target_label) > _MAX_LABEL_LEN:
            raise ValueError(f"target_label exceeds maximum length {_MAX_LABEL_LEN}")
        for wid in self.world_ids:
            _validate_non_empty_str(wid, "world_ids")
        for wid in self.verified_world_ids:
            _validate_non_empty_str(wid, "verified_world_ids")

    def to_dict(self) -> dict[str, object]:
        """Serialize restore receipt to JSON-compatible dict."""
        return {
            "schema_version": 1,
            "receipt_id": self.receipt_id,
            "restored_at": self.restored_at,
            "snapshot_id": self.snapshot_id,
            "target_kind": self.target_kind,
            "target_label": self.target_label,
            "target_game_version": (
                self.target_game_version.to_list() if self.target_game_version is not None else None
            ),
            "world_ids": list(self.world_ids),
            "staged_backup_path": self.staged_backup_path,
            "verified_world_ids": list(self.verified_world_ids),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> RestoreReceipt:
        """Deserialize restore receipt from JSON dictionary."""
        _validate_schema_version(data)
        return cls(
            receipt_id=_require_str(data, "receipt_id"),
            restored_at=_require_str(data, "restored_at"),
            snapshot_id=_require_str(data, "snapshot_id"),
            target_kind=_require_str(data, "target_kind"),
            target_label=_require_str(data, "target_label"),
            target_game_version=BedrockVersion.from_optional_raw(data.get("target_game_version")),
            world_ids=_require_str_list(data, "world_ids"),
            staged_backup_path=_optional_str(data, "staged_backup_path"),
            verified_world_ids=_require_str_list(data, "verified_world_ids"),
        )


@dataclass(frozen=True)
class DeviceDiagnosis:
    """Read-only diagnostic summary for a connected Android device over ADB."""

    serial: str
    state: str
    model: str | None
    android_release: str | None
    minecraft_installed: bool
    minecraft_version: BedrockVersion | None
    allow_backup_flag: bool | None
    storage_location: StorageLocation
    external_worlds_readable: bool
    world_count: int
    warnings: tuple[str, ...] = ()
    data_extraction_rules: str | None = None

    def __post_init__(self) -> None:
        """Validate non-negative world_count."""
        _validate_non_negative_int(self.world_count, "world_count")

    def to_dict(self) -> dict[str, object]:
        """Serialize diagnosis record to JSON-compatible dict."""
        return {
            "serial": self.serial,
            "state": self.state,
            "model": self.model,
            "android_release": self.android_release,
            "minecraft_installed": self.minecraft_installed,
            "minecraft_version": (
                str(self.minecraft_version) if self.minecraft_version is not None else None
            ),
            "allow_backup_flag": self.allow_backup_flag,
            "storage_location": self.storage_location.value,
            "external_worlds_readable": self.external_worlds_readable,
            "world_count": self.world_count,
            "warnings": list(self.warnings),
            "data_extraction_rules": self.data_extraction_rules,
        }
