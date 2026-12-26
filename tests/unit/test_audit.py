"""Unit tests for pure library readiness and Bedrock version audit helpers."""

from __future__ import annotations

import json

import pytest

from worldchest.domain.audit import LibraryAuditReport, audit_world_library
from worldchest.domain.compatibility import UnreadableWorldDir
from worldchest.domain.models import BedrockVersion, GameMode, WorldMetadata

_MIB = 1024 * 1024
_GIB = 1024 * 1024 * 1024


def _make_world(
    world_id: str,
    level_name: str = "Castle Oak",
    *,
    min_version: BedrockVersion | None = None,
    last_opened_version: BedrockVersion | None = None,
    total_bytes: int = 1_000_000,
    is_default_my_world: bool = False,
    has_experimental_flags: bool = False,
) -> WorldMetadata:
    return WorldMetadata(
        world_id=world_id,
        level_name=level_name,
        min_compatible_version=min_version,
        last_opened_version=last_opened_version,
        last_played_epoch=1_766_700_000,
        game_mode=GameMode.SURVIVAL,
        total_bytes=total_bytes,
        file_count=4,
        ldb_file_count=1,
        is_default_my_world=is_default_my_world,
        has_experimental_flags=has_experimental_flags,
    )


def test_audit_empty_library_reports_baseline_defaults() -> None:
    report = audit_world_library([])
    assert isinstance(report, LibraryAuditReport)
    assert report.world_count == 0
    assert report.meaningful_world_count == 0
    assert report.unreadable_world_count == 0
    assert report.total_bytes == 0
    assert report.size_bucket == "<4_gb"
    assert report.exceeds_android_25mb_autobackup is False
    assert report.exceeds_realms_3_slot_trial is False
    assert report.exceeds_4gb_cloud_cap is False
    assert report.min_version_distribution == {}
    assert report.last_opened_version_distribution == {}
    assert report.experimental_world_ids == ()
    assert report.compatibility.compatible is True
    assert report.compatibility.target_version is None
    assert report.compatibility.fully_verified is False
    assert report.compatibility.issues == ()
    assert report.compatibility.unverified_world_ids == ()
    assert report.clutter == ()


@pytest.mark.parametrize(
    ("total_bytes", "expected_bucket"),
    [
        (0, "<4_gb"),
        (4 * _GIB - 1, "<4_gb"),
        (4 * _GIB, "4_to_10_gb"),
        (10 * _GIB - 1, "4_to_10_gb"),
        (10 * _GIB, "10_to_25_gb"),
        (25 * _GIB - 1, "10_to_25_gb"),
        (25 * _GIB, "gt_25_gb"),
    ],
)
def test_audit_classifies_size_bucket_boundaries(total_bytes: int, expected_bucket: str) -> None:
    report = audit_world_library([_make_world("w1", total_bytes=total_bytes)])
    assert report.total_bytes == total_bytes
    assert report.size_bucket == expected_bucket


@pytest.mark.parametrize(
    ("total_bytes", "expected_exceeds"),
    [
        (25 * _MIB, False),
        (25 * _MIB + 1, True),
    ],
)
def test_audit_android_25mb_autobackup_boundary(total_bytes: int, expected_exceeds: bool) -> None:
    report = audit_world_library([_make_world("w1", total_bytes=total_bytes)])
    assert report.exceeds_android_25mb_autobackup is expected_exceeds


@pytest.mark.parametrize(
    ("world_count", "expected_exceeds"),
    [
        (3, False),
        (4, True),
    ],
)
def test_audit_realms_3_slot_trial_boundary(world_count: int, expected_exceeds: bool) -> None:
    worlds = [_make_world(f"w{index}", total_bytes=100) for index in range(world_count)]
    report = audit_world_library(worlds)
    assert report.world_count == world_count
    assert report.exceeds_realms_3_slot_trial is expected_exceeds


@pytest.mark.parametrize(
    ("total_bytes", "expected_exceeds"),
    [
        (4 * _GIB, False),
        (4 * _GIB + 1, True),
    ],
)
def test_audit_4gb_cloud_cap_boundary(total_bytes: int, expected_exceeds: bool) -> None:
    report = audit_world_library([_make_world("w1", total_bytes=total_bytes)])
    assert report.exceeds_4gb_cloud_cap is expected_exceeds


def test_audit_version_distributions_experimental_and_meaningful_counts() -> None:
    v26_70 = BedrockVersion((26, 70, 0, 0, 0))
    v27_0 = BedrockVersion((27, 0, 0, 0, 0))
    v1_21 = BedrockVersion((1, 21, 70, 2, 0))
    worlds = [
        _make_world(
            "w_exp_b",
            "Skyblock",
            min_version=v27_0,
            last_opened_version=v27_0,
            total_bytes=2_000_000,
            has_experimental_flags=True,
        ),
        _make_world(
            "w_prunable",
            "My World",
            min_version=v26_70,
            last_opened_version=None,
            total_bytes=524_288,
            is_default_my_world=True,
        ),
        _make_world(
            "w_large_default",
            "My World",
            min_version=v26_70,
            last_opened_version=v1_21,
            total_bytes=524_289,
            is_default_my_world=True,
        ),
        _make_world(
            "w_exp_a",
            "Redstone Lab",
            min_version=None,
            last_opened_version=v27_0,
            total_bytes=900_000,
            has_experimental_flags=True,
        ),
    ]
    report = audit_world_library(worlds)
    assert report.world_count == 4
    assert report.meaningful_world_count == 3
    assert report.experimental_world_ids == ("w_exp_a", "w_exp_b")
    assert list(report.min_version_distribution.items()) == [
        ("26.70.0", 2),
        ("27.0.0", 1),
        ("unknown", 1),
    ]
    assert list(report.last_opened_version_distribution.items()) == [
        ("1.21.70.2", 1),
        ("27.0.0", 2),
        ("unknown", 1),
    ]

    strict_report = audit_world_library(worlds, tiny_save_max_bytes=100_000)
    assert strict_report.meaningful_world_count == 4


def test_audit_compatibility_compatible_incompatible_and_unknown_target() -> None:
    v26_60 = BedrockVersion((26, 60, 0, 0, 0))
    v27_0 = BedrockVersion((27, 0, 0, 0, 0))
    worlds = [
        _make_world("w_ok", "Oak Base", min_version=v26_60, last_opened_version=v26_60),
        _make_world("w_new", "Future Build", min_version=v27_0, last_opened_version=v27_0),
    ]

    compatible_report = audit_world_library(worlds, target_version=v27_0)
    assert compatible_report.compatibility.compatible is True
    assert compatible_report.compatibility.target_version == v27_0
    assert compatible_report.compatibility.fully_verified is True
    assert compatible_report.compatibility.issues == ()

    incompatible_report = audit_world_library(worlds, target_version=v26_60)
    assert incompatible_report.compatibility.compatible is False
    assert incompatible_report.compatibility.fully_verified is True
    assert len(incompatible_report.compatibility.issues) == 1
    assert incompatible_report.compatibility.issues[0].world_id == "w_new"

    unknown_report = audit_world_library(worlds, target_version=None)
    assert unknown_report.compatibility.compatible is True
    assert unknown_report.compatibility.target_version is None
    assert unknown_report.compatibility.fully_verified is False
    unknown_compat = unknown_report.to_dict()["compatibility"]
    assert isinstance(unknown_compat, dict)
    assert unknown_compat["target_version"] is None
    assert unknown_compat["fully_verified"] is False


def test_audit_forwards_unreadable_worlds_and_blank_name_world_ids() -> None:
    worlds = [
        _make_world("w_blank", "Fallback Name", total_bytes=1_000_000),
        _make_world("w_clean", "Castle Oak", total_bytes=2_000_000),
    ]
    unreadable = [
        UnreadableWorldDir(
            world_id="w_corrupt",
            reason="corrupt_level_dat",
            detail="truncated header",
            total_bytes=500_000,
        ),
        UnreadableWorldDir(
            world_id="w_missing",
            reason="missing_level_dat",
            total_bytes=250_000,
        ),
    ]
    report = audit_world_library(
        worlds,
        unreadable_worlds=unreadable,
        blank_name_world_ids={"w_blank"},
    )
    assert report.world_count == 2
    assert report.meaningful_world_count == 2
    assert report.unreadable_world_count == 2
    assert report.total_bytes == 3_750_000
    assert [(item.world_id, item.flags) for item in report.clutter] == [
        ("w_blank", ("blank_name",)),
        ("w_corrupt", ("corrupt_level_dat",)),
        ("w_missing", ("missing_level_dat",)),
    ]


def test_audit_rejects_negative_tiny_save_max_bytes() -> None:
    with pytest.raises(ValueError, match="tiny_save_max_bytes"):
        audit_world_library([], tiny_save_max_bytes=-1)


def test_audit_to_dict_serializes_full_payload_to_json() -> None:
    v26_60 = BedrockVersion((26, 60, 0, 0, 0))
    v27_0 = BedrockVersion((27, 0, 0, 0, 0))
    worlds = [
        _make_world(
            "w_new",
            "Future Build",
            min_version=v27_0,
            last_opened_version=v27_0,
            total_bytes=30 * _MIB,
            has_experimental_flags=True,
        ),
        _make_world(
            "w_unverified",
            "My World",
            min_version=None,
            last_opened_version=None,
            total_bytes=100_000,
            is_default_my_world=True,
        ),
    ]
    unreadable = [
        UnreadableWorldDir(
            world_id="w_bad",
            reason="missing_level_dat",
            detail="no level.dat found",
            total_bytes=200_000,
        )
    ]
    report = audit_world_library(
        worlds,
        target_version=v26_60,
        unreadable_worlds=unreadable,
    )
    payload = report.to_dict()
    round_tripped = json.loads(json.dumps(payload))

    assert round_tripped == {
        "world_count": 2,
        "meaningful_world_count": 1,
        "unreadable_world_count": 1,
        "total_bytes": 30 * _MIB + 300_000,
        "size_bucket": "<4_gb",
        "exceeds_android_25mb_autobackup": True,
        "exceeds_realms_3_slot_trial": False,
        "exceeds_4gb_cloud_cap": False,
        "min_version_distribution": {"27.0.0": 1, "unknown": 1},
        "last_opened_version_distribution": {"27.0.0": 1, "unknown": 1},
        "experimental_world_ids": ["w_new"],
        "compatibility": {
            "compatible": False,
            "target_version": "26.60.0",
            "fully_verified": False,
            "issues": [
                {
                    "world_id": "w_new",
                    "level_name": "Future Build",
                    "required_version": "27.0.0",
                    "target_version": "26.60.0",
                    "message": report.compatibility.issues[0].message,
                }
            ],
            "unverified_world_ids": ["w_unverified", "w_bad"],
        },
        "clutter": [
            {
                "world_id": "w_bad",
                "level_name": "",
                "total_bytes": 200_000,
                "flags": ["missing_level_dat"],
                "detail": "no level.dat found",
            },
            {
                "world_id": "w_unverified",
                "level_name": "My World",
                "total_bytes": 100_000,
                "flags": ["default_name", "tiny_save"],
                "detail": "",
            },
        ],
    }

    min_dist = payload["min_version_distribution"]
    assert isinstance(min_dist, dict)
    min_dist["mutated"] = 99
    assert "mutated" not in report.min_version_distribution


def test_audit_unreadable_only_library_is_not_fully_verified() -> None:
    report = audit_world_library(
        [],
        target_version=BedrockVersion((27, 0, 0, 0, 0)),
        unreadable_worlds=[UnreadableWorldDir(world_id="w_bad", reason="corrupt_level_dat")],
    )
    assert report.compatibility.fully_verified is False
    assert report.compatibility.unverified_world_ids == ("w_bad",)
