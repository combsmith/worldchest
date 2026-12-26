"""Pure library readiness, substitute-cap, and Bedrock version distribution audit."""

from __future__ import annotations

from collections import Counter
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass

from worldchest.domain.compatibility import (
    CompatibilityReport,
    UnreadableWorldDir,
    WorldClutterFinding,
    analyze_clutter,
    check_restore_compatibility,
    find_prunable_worlds,
)
from worldchest.domain.models import BedrockVersion, WorldMetadata

_ANDROID_AUTOBACKUP_CAP_BYTES = 25 * 1024 * 1024
_REALMS_3_SLOT_MAX_WORLDS = 3
_CLOUD_4GB_CAP_BYTES = 4 * 1024 * 1024 * 1024
_TEN_GB_BYTES = 10 * 1024 * 1024 * 1024
_TWENTY_FIVE_GB_BYTES = 25 * 1024 * 1024 * 1024


def _classify_size_bucket(total_bytes: int) -> str:
    if total_bytes < _CLOUD_4GB_CAP_BYTES:
        return "<4_gb"
    if total_bytes < _TEN_GB_BYTES:
        return "4_to_10_gb"
    if total_bytes < _TWENTY_FIVE_GB_BYTES:
        return "10_to_25_gb"
    return "gt_25_gb"


def _count_versions(versions: Iterable[BedrockVersion | None]) -> dict[str, int]:
    counts = Counter("unknown" if version is None else str(version) for version in versions)
    return dict(sorted(counts.items()))


def _compatibility_to_dict(report: CompatibilityReport) -> dict[str, object]:
    return {
        "compatible": report.compatible,
        "target_version": (
            str(report.target_version) if report.target_version is not None else None
        ),
        "fully_verified": report.fully_verified,
        "issues": [
            {
                "world_id": issue.world_id,
                "level_name": issue.level_name,
                "required_version": str(issue.required_version),
                "target_version": str(issue.target_version),
                "message": issue.message,
            }
            for issue in report.issues
        ],
        "unverified_world_ids": list(report.unverified_world_ids),
    }


@dataclass(frozen=True)
class LibraryAuditReport:
    """Readiness, capacity-threshold, version, and clutter summary for a world library."""

    world_count: int
    meaningful_world_count: int
    unreadable_world_count: int
    total_bytes: int
    size_bucket: str
    exceeds_android_25mb_autobackup: bool
    exceeds_realms_3_slot_trial: bool
    exceeds_4gb_cloud_cap: bool
    min_version_distribution: dict[str, int]
    last_opened_version_distribution: dict[str, int]
    experimental_world_ids: tuple[str, ...]
    compatibility: CompatibilityReport
    clutter: tuple[WorldClutterFinding, ...]

    def to_dict(self) -> dict[str, object]:
        """Serialize the library audit report to JSON-compatible primitives."""
        return {
            "world_count": self.world_count,
            "meaningful_world_count": self.meaningful_world_count,
            "unreadable_world_count": self.unreadable_world_count,
            "total_bytes": self.total_bytes,
            "size_bucket": self.size_bucket,
            "exceeds_android_25mb_autobackup": self.exceeds_android_25mb_autobackup,
            "exceeds_realms_3_slot_trial": self.exceeds_realms_3_slot_trial,
            "exceeds_4gb_cloud_cap": self.exceeds_4gb_cloud_cap,
            "min_version_distribution": dict(self.min_version_distribution),
            "last_opened_version_distribution": dict(self.last_opened_version_distribution),
            "experimental_world_ids": list(self.experimental_world_ids),
            "compatibility": _compatibility_to_dict(self.compatibility),
            "clutter": [item.to_dict() for item in self.clutter],
        }


def audit_world_library(
    worlds: Sequence[WorldMetadata],
    *,
    target_version: BedrockVersion | None = None,
    unreadable_worlds: Sequence[UnreadableWorldDir] = (),
    blank_name_world_ids: Collection[str] = (),
    tiny_save_max_bytes: int = 524_288,
) -> LibraryAuditReport:
    """Compute a deterministic readiness, compatibility, and clutter audit for a library."""
    clutter = tuple(
        analyze_clutter(
            worlds,
            unreadable_worlds=unreadable_worlds,
            tiny_save_max_bytes=tiny_save_max_bytes,
            blank_name_world_ids=blank_name_world_ids,
        )
    )
    prunable = find_prunable_worlds(worlds, max_bytes=tiny_save_max_bytes)
    world_count = len(worlds)
    total_bytes = sum(world.total_bytes for world in worlds) + sum(
        entry.total_bytes for entry in unreadable_worlds
    )
    base_compat = check_restore_compatibility(worlds, target_version)
    compatibility = CompatibilityReport(
        compatible=base_compat.compatible,
        target_version=base_compat.target_version,
        issues=base_compat.issues,
        unverified_world_ids=(
            *base_compat.unverified_world_ids,
            *(entry.world_id for entry in unreadable_worlds),
        ),
    )
    experimental_world_ids = tuple(
        sorted(world.world_id for world in worlds if world.has_experimental_flags)
    )
    return LibraryAuditReport(
        world_count=world_count,
        meaningful_world_count=world_count - len(prunable),
        unreadable_world_count=len(unreadable_worlds),
        total_bytes=total_bytes,
        size_bucket=_classify_size_bucket(total_bytes),
        exceeds_android_25mb_autobackup=total_bytes > _ANDROID_AUTOBACKUP_CAP_BYTES,
        exceeds_realms_3_slot_trial=world_count > _REALMS_3_SLOT_MAX_WORLDS,
        exceeds_4gb_cloud_cap=total_bytes > _CLOUD_4GB_CAP_BYTES,
        min_version_distribution=_count_versions(world.min_compatible_version for world in worlds),
        last_opened_version_distribution=_count_versions(
            world.last_opened_version for world in worlds
        ),
        experimental_world_ids=experimental_world_ids,
        compatibility=compatibility,
        clutter=clutter,
    )
