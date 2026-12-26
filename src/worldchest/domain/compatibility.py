"""Bedrock restore compatibility checks and prunable default-world detection."""

from __future__ import annotations

from collections import Counter
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass

from worldchest.domain.models import BedrockVersion, WorldMetadata

_UNREADABLE_REASONS = frozenset({"missing_level_dat", "corrupt_level_dat"})
_VALID_CLUTTER_FLAGS = frozenset(
    {
        "default_name",
        "blank_name",
        "duplicate_name",
        "missing_level_dat",
        "corrupt_level_dat",
        "tiny_save",
    }
)


def _require_non_empty_str(value: str, field_name: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Field '{field_name}' must be a non-empty string")


def _require_non_negative_int(value: int, field_name: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"Field '{field_name}' must be a non-negative integer")


@dataclass(frozen=True)
class UnreadableWorldDir:
    """World directory whose level.dat is missing or cannot be parsed."""

    world_id: str
    reason: str
    detail: str = ""
    total_bytes: int = 0

    def __post_init__(self) -> None:
        """Validate world_id, reason code, and byte count."""
        _require_non_empty_str(self.world_id, "world_id")
        if self.reason not in _UNREADABLE_REASONS:
            raise ValueError(
                f"Invalid unreadable world reason {self.reason!r}; "
                f"expected one of {sorted(_UNREADABLE_REASONS)}"
            )
        _require_non_negative_int(self.total_bytes, "total_bytes")

    def to_dict(self) -> dict[str, object]:
        """Serialize unreadable world directory record to a JSON-compatible dict."""
        return {
            "world_id": self.world_id,
            "reason": self.reason,
            "detail": self.detail,
            "total_bytes": self.total_bytes,
        }


@dataclass(frozen=True)
class WorldClutterFinding:
    """Single world flagged by one or more clutter or readability checks."""

    world_id: str
    level_name: str
    total_bytes: int
    flags: tuple[str, ...]
    detail: str = ""

    def __post_init__(self) -> None:
        """Validate world identifier, byte count, and allowed flag values."""
        _require_non_empty_str(self.world_id, "world_id")
        _require_non_negative_int(self.total_bytes, "total_bytes")
        invalid = [flag for flag in self.flags if flag not in _VALID_CLUTTER_FLAGS]
        if invalid:
            raise ValueError(f"Invalid clutter flag(s): {invalid!r}")

    def to_dict(self) -> dict[str, object]:
        """Serialize clutter finding to a JSON-compatible dict."""
        return {
            "world_id": self.world_id,
            "level_name": self.level_name,
            "total_bytes": self.total_bytes,
            "flags": list(self.flags),
            "detail": self.detail,
        }


@dataclass(frozen=True)
class CompatibilityIssue:
    """Single world incompatible with an older target Minecraft Bedrock build."""

    world_id: str
    level_name: str
    required_version: BedrockVersion
    target_version: BedrockVersion
    message: str


@dataclass(frozen=True)
class CompatibilityReport:
    """Summary of version compatibility before restoring worlds to a destination device."""

    compatible: bool
    target_version: BedrockVersion | None
    issues: tuple[CompatibilityIssue, ...]
    unverified_world_ids: tuple[str, ...] = ()

    @property
    def fully_verified(self) -> bool:
        """True only when the target build is known and every world declared a minimum version."""
        return self.target_version is not None and not self.unverified_world_ids


def check_restore_compatibility(
    worlds: Sequence[WorldMetadata],
    target_version: BedrockVersion | None,
) -> CompatibilityReport:
    """Flag worlds whose minimum compatible version exceeds the destination device build."""
    issues: list[CompatibilityIssue] = []
    unverified: list[str] = []
    for world in worlds:
        if world.min_compatible_version is None:
            unverified.append(world.world_id)
        elif target_version is not None and world.min_compatible_version > target_version:
            required = world.min_compatible_version
            issues.append(
                CompatibilityIssue(
                    world_id=world.world_id,
                    level_name=world.level_name,
                    required_version=required,
                    target_version=target_version,
                    message=(
                        f"'{world.level_name}' ({world.world_id}) requires Minecraft {required} "
                        f"or newer, but the destination device is running {target_version}. "
                        "Update Minecraft on the destination device before restoring."
                    ),
                )
            )
    return CompatibilityReport(
        compatible=not issues,
        target_version=target_version,
        issues=tuple(issues),
        unverified_world_ids=tuple(unverified),
    )


def find_prunable_worlds(
    worlds: Sequence[WorldMetadata],
    *,
    max_bytes: int = 524_288,
) -> list[WorldMetadata]:
    """Return small default 'My World' entries suitable for optional parent cleanup."""
    return sorted(
        (world for world in worlds if world.is_default_my_world and world.total_bytes <= max_bytes),
        key=lambda world: (
            world.total_bytes,
            world.last_played_epoch is None,
            world.last_played_epoch or 0,
            world.world_id,
        ),
    )


def _collect_world_clutter_flags(
    world: WorldMetadata,
    *,
    name_counts: Mapping[str, int],
    blank_ids: Collection[str],
    tiny_save_max_bytes: int,
) -> tuple[str, ...]:
    flags: list[str] = []
    normalized = world.level_name.strip().casefold()
    if world.is_default_my_world:
        flags.append("default_name")
    if not normalized or world.world_id in blank_ids:
        flags.append("blank_name")
    if normalized and world.world_id not in blank_ids and name_counts.get(normalized, 0) > 1:
        flags.append("duplicate_name")
    if world.total_bytes <= tiny_save_max_bytes:
        flags.append("tiny_save")
    return tuple(sorted(flags))


def is_blank_world_title(
    parsed_level_dat: Mapping[str, object],
    levelname_bytes: bytes | None = None,
) -> bool:
    """Return True when both LevelName and optional levelname.txt fallback are blank."""
    raw_name = parsed_level_dat.get("LevelName")
    if isinstance(raw_name, str) and raw_name.strip():
        return False
    if levelname_bytes is not None:
        try:
            if levelname_bytes.decode("utf-8").strip():
                return False
        except UnicodeDecodeError:
            pass
    return True


def analyze_clutter(
    worlds: Sequence[WorldMetadata],
    *,
    unreadable_worlds: Sequence[UnreadableWorldDir] = (),
    tiny_save_max_bytes: int = 524_288,
    blank_name_world_ids: Collection[str] = (),
) -> list[WorldClutterFinding]:
    """Evaluate all 6 clutter and health flags across parsed and unreadable world dirs."""
    _require_non_negative_int(tiny_save_max_bytes, "tiny_save_max_bytes")
    blank_ids = frozenset(blank_name_world_ids)
    name_counts: Counter[str] = Counter()
    for world in worlds:
        normalized = world.level_name.strip().casefold()
        if normalized and world.world_id not in blank_ids:
            name_counts[normalized] += 1

    findings: list[WorldClutterFinding] = []
    for world in worlds:
        flags = _collect_world_clutter_flags(
            world,
            name_counts=name_counts,
            blank_ids=blank_ids,
            tiny_save_max_bytes=tiny_save_max_bytes,
        )
        if flags:
            findings.append(
                WorldClutterFinding(
                    world_id=world.world_id,
                    level_name="" if world.world_id in blank_ids else world.level_name,
                    total_bytes=world.total_bytes,
                    flags=flags,
                )
            )

    for unreadable in unreadable_worlds:
        findings.append(
            WorldClutterFinding(
                world_id=unreadable.world_id,
                level_name="",
                total_bytes=unreadable.total_bytes,
                flags=(unreadable.reason,),
                detail=unreadable.detail,
            )
        )

    findings.sort(key=lambda finding: finding.world_id)
    return findings
