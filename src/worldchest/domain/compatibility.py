"""Bedrock restore compatibility checks and prunable default-world detection."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from worldchest.domain.models import BedrockVersion, WorldMetadata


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


def check_restore_compatibility(
    worlds: Sequence[WorldMetadata],
    target_version: BedrockVersion | None,
) -> CompatibilityReport:
    """Flag worlds whose minimum compatible version exceeds the destination device build."""
    if target_version is None:
        return CompatibilityReport(compatible=True, target_version=None, issues=())

    issues: list[CompatibilityIssue] = []
    for world in worlds:
        if (
            world.min_compatible_version is not None
            and world.min_compatible_version > target_version
        ):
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
    )


def find_prunable_worlds(
    worlds: Sequence[WorldMetadata],
    *,
    max_bytes: int = 524_288,
) -> list[WorldMetadata]:
    """Return small default 'My World' entries suitable for optional parent cleanup."""
    return sorted(
        (world for world in worlds if world.is_default_my_world and world.total_bytes <= max_bytes),
        key=lambda world: (world.total_bytes, world.world_id),
    )
