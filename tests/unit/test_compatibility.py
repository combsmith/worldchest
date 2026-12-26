"""Unit tests for Bedrock version compatibility checks and prunable world discovery."""

from __future__ import annotations

import pytest

from worldchest.domain.compatibility import (
    CompatibilityIssue,
    CompatibilityReport,
    check_restore_compatibility,
    find_prunable_worlds,
)
from worldchest.domain.models import BedrockVersion, GameMode, WorldMetadata


def _make_world(
    world_id: str,
    level_name: str,
    *,
    min_version: BedrockVersion | None,
    total_bytes: int,
    is_default_my_world: bool = False,
) -> WorldMetadata:
    return WorldMetadata(
        world_id=world_id,
        level_name=level_name,
        min_compatible_version=min_version,
        last_opened_version=min_version,
        last_played_epoch=1_766_700_000,
        game_mode=GameMode.SURVIVAL,
        total_bytes=total_bytes,
        file_count=3,
        ldb_file_count=1,
        is_default_my_world=is_default_my_world,
        has_experimental_flags=False,
    )


def test_check_restore_compatibility_skips_when_target_unknown() -> None:
    worlds = [
        _make_world(
            "w1",
            "Castle Oak",
            min_version=BedrockVersion((26, 70, 0, 0, 0)),
            total_bytes=10_000,
        )
    ]
    report = check_restore_compatibility(worlds, None)
    assert report == CompatibilityReport(compatible=True, target_version=None, issues=())


def test_check_restore_compatibility_passes_when_all_worlds_supported() -> None:
    target = BedrockVersion((26, 70, 0, 0, 0))
    worlds = [
        _make_world("w1", "Castle Oak", min_version=target, total_bytes=10_000),
        _make_world(
            "w2",
            "Redstone Lab",
            min_version=BedrockVersion((1, 21, 70, 0, 0)),
            total_bytes=20_000,
        ),
        _make_world("w3", "No Header Version", min_version=None, total_bytes=5_000),
    ]
    report = check_restore_compatibility(worlds, target)
    assert report.compatible is True
    assert report.target_version == target
    assert report.issues == ()


def test_check_restore_compatibility_flags_newer_worlds() -> None:
    target = BedrockVersion((26, 60, 0, 0, 0))
    newer = BedrockVersion((26, 70, 0, 0, 0))
    worlds = [
        _make_world("w1", "Old OK", min_version=BedrockVersion((26, 50, 0, 0, 0)), total_bytes=100),
        _make_world("-3yMZcw6CwA=", "Castle Oak", min_version=newer, total_bytes=100_000),
    ]
    report = check_restore_compatibility(worlds, target)
    assert report.compatible is False
    assert report.target_version == target
    assert len(report.issues) == 1
    issue = report.issues[0]
    assert isinstance(issue, CompatibilityIssue)
    assert issue.world_id == "-3yMZcw6CwA="
    assert issue.level_name == "Castle Oak"
    assert issue.required_version == newer
    assert issue.target_version == target
    assert "Update Minecraft" in issue.message
    assert "26.70.0" in issue.message
    assert "26.60.0" in issue.message


def test_find_prunable_worlds_filters_and_sorts() -> None:
    worlds = [
        _make_world(
            "w3", "My World", min_version=None, total_bytes=524_288, is_default_my_world=True
        ),
        _make_world(
            "w1", "My World", min_version=None, total_bytes=12_000, is_default_my_world=True
        ),
        _make_world(
            "w2", "My World", min_version=None, total_bytes=12_000, is_default_my_world=True
        ),
        _make_world(
            "w4", "My World", min_version=None, total_bytes=524_289, is_default_my_world=True
        ),
        _make_world(
            "w5", "Castle Oak", min_version=None, total_bytes=1_000, is_default_my_world=False
        ),
    ]
    prunable = find_prunable_worlds(worlds)
    assert [w.world_id for w in prunable] == ["w1", "w2", "w3"]

    smaller_cap = find_prunable_worlds(worlds, max_bytes=20_000)
    assert [w.world_id for w in smaller_cap] == ["w1", "w2"]


@pytest.mark.parametrize("target", [BedrockVersion((26, 70, 0, 0, 0)), None])
def test_check_restore_compatibility_reports_unverified_worlds(
    target: BedrockVersion | None,
) -> None:
    worlds = [_make_world("w3", "No Header Version", min_version=None, total_bytes=5_000)]
    report = check_restore_compatibility(worlds, target)
    assert report.unverified_world_ids == ("w3",)
    assert report.fully_verified is False
    target = BedrockVersion((26, 70, 0, 0, 0))
    assert check_restore_compatibility([], None).fully_verified is False
    assert check_restore_compatibility([], target).fully_verified is True


def test_find_prunable_worlds_orders_equal_sizes_by_last_played() -> None:
    def world(world_id: str, played: int | None) -> WorldMetadata:
        base = _make_world(
            world_id, "My World", min_version=None, total_bytes=100, is_default_my_world=True
        )
        return WorldMetadata(**{**base.__dict__, "last_played_epoch": played})

    ordered = find_prunable_worlds([world("a", 300), world("b", 100), world("c", 200)])
    assert [w.world_id for w in ordered] == ["b", "c", "a"]
    missing = find_prunable_worlds([world("a", None), world("b", 5)])
    assert [w.world_id for w in missing] == ["b", "a"]
