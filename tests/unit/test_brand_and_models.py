"""Unit tests for brand compliance helpers and domain models."""

from __future__ import annotations

import time
from typing import cast

import pytest

from worldchest.brand import (
    BRAND_NAME,
    CANONICAL_SITE_URL,
    CANONICAL_URL,
    OFFICIAL_DISCLAIMER,
    PUBLISHER,
    PUBLISHER_NAME,
    SECONDARY_TAGLINE,
    SECONDARY_TITLE,
    SUPPORT_EMAIL,
    format_brand_banner,
    format_compliance_banner,
    validate_brand_copy,
)
from worldchest.domain.models import (
    BedrockVersion,
    ConsentRequiredError,
    DeviceAccessError,
    DeviceDiagnosis,
    GameMode,
    IntegrityMismatchError,
    ParentConsentRecord,
    RestoreReceipt,
    SnapshotFileEntry,
    SnapshotManifest,
    SnapshotNotFoundError,
    StorageLocation,
    UnsafeArchiveError,
    VersionIncompatibleError,
    WorldChestError,
    WorldMetadata,
)


def test_format_brand_banner_contains_required_disclosures() -> None:
    banner = format_brand_banner()
    assert format_compliance_banner() == banner
    assert SECONDARY_TITLE == SECONDARY_TAGLINE
    assert PUBLISHER == PUBLISHER_NAME
    assert CANONICAL_URL == CANONICAL_SITE_URL
    assert BRAND_NAME in banner
    assert SECONDARY_TAGLINE in banner
    assert OFFICIAL_DISCLAIMER in banner
    assert PUBLISHER_NAME in banner
    assert SUPPORT_EMAIL in banner
    assert CANONICAL_SITE_URL in banner
    assert validate_brand_copy(banner, require_publisher_contact=True) == []


def test_validate_brand_copy_accepts_compliant_copy_without_contact() -> None:
    text = (
        f"{BRAND_NAME} — backup for Minecraft worlds. "
        f"Package com.mojang.minecraftpe.\n{OFFICIAL_DISCLAIMER}"
    )
    assert validate_brand_copy(text) == []


def test_validate_brand_copy_linear_time_on_adversarial_inputs() -> None:
    payload_url = "https://" + ("minecraft." * 5000) + "invalid"
    payload_handle = "@" + ("minecraft" * 5000) + "\u00e9"
    start = time.monotonic()
    _ = validate_brand_copy(f"{payload_url} {payload_handle}\n{OFFICIAL_DISCLAIMER}")
    elapsed = time.monotonic() - start
    assert elapsed < 0.05


def test_validate_brand_copy_flags_missing_disclaimer_and_contact() -> None:
    violations = validate_brand_copy("WorldChest backs up worlds.", require_publisher_contact=True)
    assert "missing official non-affiliation disclaimer" in violations
    assert f"missing publisher name ({PUBLISHER_NAME})" in violations
    assert f"missing direct contact email ({SUPPORT_EMAIL})" in violations


@pytest.mark.parametrize(
    ("bad_copy", "expected_fragment"),
    [
        (
            f"Minecraft WorldChest\n{OFFICIAL_DISCLAIMER}",
            "prohibited 'Minecraft' prefix",
        ),
        (
            f"MinecraftWorldChest\n{OFFICIAL_DISCLAIMER}",
            "prohibited 'Minecraft' prefix",
        ),
        (
            f"Minecraft-WorldChest\n{OFFICIAL_DISCLAIMER}",
            "prohibited 'Minecraft' prefix",
        ),
        (
            f"WorldChest-Minecraft\n{OFFICIAL_DISCLAIMER}",
            "prohibited 'Minecraft' prefix",
        ),
        (
            f"Visit https://minecraftbackup.com\n{OFFICIAL_DISCLAIMER}",
            "domain name or handle",
        ),
        (
            f"Visit minecraftworldchest.com\n{OFFICIAL_DISCLAIMER}",
            "domain name or handle",
        ),
        (
            f"Visit https://minecraftbackup.dev\n{OFFICIAL_DISCLAIMER}",
            "domain name or handle",
        ),
        (
            f"Follow @worldminecraft\n{OFFICIAL_DISCLAIMER}",
            "starting with @",
        ),
    ],
)
def test_validate_brand_copy_flags_prohibited_naming_patterns(
    bad_copy: str,
    expected_fragment: str,
) -> None:
    violations = validate_brand_copy(bad_copy)
    assert any(expected_fragment in item for item in violations)


def test_error_hierarchy_inherits_from_worldchest_error() -> None:
    for err_cls in (
        ConsentRequiredError,
        VersionIncompatibleError,
        IntegrityMismatchError,
        UnsafeArchiveError,
        DeviceAccessError,
        SnapshotNotFoundError,
    ):
        assert issubclass(err_cls, WorldChestError)


def test_storage_location_values() -> None:
    assert StorageLocation.EXTERNAL.value == "external"
    assert StorageLocation.APPLICATION.value == "application"
    assert StorageLocation.UNKNOWN.value == "unknown"


@pytest.mark.parametrize(
    ("raw_int", "expected"),
    [
        (0, GameMode.SURVIVAL),
        (1, GameMode.CREATIVE),
        (2, GameMode.ADVENTURE),
        (6, GameMode.SPECTATOR),
        (-1, GameMode.UNKNOWN),
        (99, GameMode.UNKNOWN),
    ],
)
def test_game_mode_from_int(raw_int: int, expected: GameMode) -> None:
    assert GameMode.from_int(raw_int) is expected


@pytest.mark.parametrize("bad_mode", [True, False])
def test_game_mode_from_int_rejects_booleans(bad_mode: bool) -> None:
    with pytest.raises(ValueError):
        GameMode.from_int(bad_mode)


def test_bedrock_version_str_list_and_ordering() -> None:
    v1 = BedrockVersion.parse("26.70")
    v2 = BedrockVersion.parse("26.70.0.02")
    v3 = BedrockVersion.from_sequence([1, 21, 70, 2, 0])
    assert str(v1) == "26.70.0"
    assert str(v2) == "26.70.0.2"
    assert str(v3) == "1.21.70.2"
    assert v1.to_list() == [26, 70, 0, 0, 0]
    assert v3 < v1 < v2


@pytest.mark.parametrize(
    "bad_seq",
    [
        [],
        [-1, 0, 0],
        [True, 0, 0],
        [1, 2, 3, 4, 5, 6],
        [1, 2, 3, 4, 5, -999],
    ],
)
def test_bedrock_version_from_sequence_rejects_invalid_values(bad_seq: list[int]) -> None:
    with pytest.raises(ValueError):
        BedrockVersion.from_sequence(bad_seq)


@pytest.mark.parametrize(
    "bad_parts",
    [
        (-1, 0, 0, 0, 0),
        (True, 0, 0, 0, 0),
        (1, 2, 3, 4),
    ],
)
def test_bedrock_version_post_init_rejects_invalid_parts(
    bad_parts: tuple[int, ...],
) -> None:
    with pytest.raises(ValueError):
        BedrockVersion(cast(tuple[int, int, int, int, int], bad_parts))


@pytest.mark.parametrize(
    "bad_str",
    [
        "",
        "   ",
        "1.2.3.4.5.6",
        "1.21.alpha",
        "1.-2.3",
    ],
)
def test_bedrock_version_parse_rejects_invalid_strings(bad_str: str) -> None:
    with pytest.raises(ValueError):
        BedrockVersion.parse(bad_str)


def test_bedrock_version_from_optional_raw() -> None:
    assert BedrockVersion.from_optional_raw(None) is None
    assert BedrockVersion.from_optional_raw("26.70.1") == BedrockVersion((26, 70, 1, 0, 0))
    assert BedrockVersion.from_optional_raw([26, 70, 2]) == BedrockVersion((26, 70, 2, 0, 0))
    with pytest.raises(ValueError):
        BedrockVersion.from_optional_raw([26, True, 0])
    with pytest.raises(ValueError):
        BedrockVersion.from_optional_raw(12345)


def test_parent_consent_record_round_trip_and_validation() -> None:
    record = ParentConsentRecord(
        guardian_confirmed_adult=True,
        guardian_label="Parent A",
        consented_at="2026-12-26T00:00:00Z",
        policy_version="1.1",
    )
    assert ParentConsentRecord.from_dict(record.to_dict()) == record

    with pytest.raises(ValueError):
        ParentConsentRecord.from_dict({"guardian_confirmed_adult": "yes"})
    with pytest.raises(ValueError):
        ParentConsentRecord.from_dict(
            {
                "guardian_confirmed_adult": True,
                "guardian_label": 123,
                "consented_at": "2026-12-26T00:00:00Z",
            }
        )
    for bad_policy in (None, 123, "", "   "):
        with pytest.raises(ValueError):
            ParentConsentRecord.from_dict(
                {
                    "guardian_confirmed_adult": True,
                    "guardian_label": "Parent A",
                    "consented_at": "2026-12-26T00:00:00Z",
                    "policy_version": bad_policy,
                }
            )
    with pytest.raises(ValueError):
        ParentConsentRecord(
            guardian_confirmed_adult=True,
            guardian_label="",
            consented_at="2026-12-26T00:00:00Z",
        )


def test_world_metadata_round_trip_and_validation() -> None:
    meta = WorldMetadata(
        world_id="-3yMZcw6CwA=",
        level_name="Castle Oak",
        min_compatible_version=BedrockVersion((26, 70, 0, 0, 0)),
        last_opened_version=BedrockVersion((26, 71, 0, 0, 0)),
        last_played_epoch=1_766_700_000,
        game_mode=GameMode.SURVIVAL,
        total_bytes=4096,
        file_count=5,
        ldb_file_count=2,
        is_default_my_world=False,
        has_experimental_flags=True,
    )
    assert WorldMetadata.from_dict(meta.to_dict()) == meta

    meta_minimal = WorldMetadata(
        world_id="abc=",
        level_name="My World",
        min_compatible_version=None,
        last_opened_version=None,
        last_played_epoch=None,
        game_mode=GameMode.CREATIVE,
        total_bytes=1024,
        file_count=2,
        ldb_file_count=0,
        is_default_my_world=True,
        has_experimental_flags=False,
    )
    assert WorldMetadata.from_dict(meta_minimal.to_dict()) == meta_minimal

    bad_epoch = meta.to_dict()
    bad_epoch["last_played_epoch"] = True
    with pytest.raises(ValueError):
        WorldMetadata.from_dict(bad_epoch)

    bad_mode = meta.to_dict()
    bad_mode["game_mode"] = False
    with pytest.raises(ValueError):
        WorldMetadata.from_dict(bad_mode)


def test_snapshot_file_entry_and_manifest_round_trip() -> None:
    entry = SnapshotFileEntry(
        relative_path="minecraftWorlds/-3yMZcw6CwA=/db/000005.ldb",
        content_hash="a" * 64,
        md5_digest="b" * 32,
        size_bytes=2048,
        is_immutable_ldb=True,
    )
    assert SnapshotFileEntry.from_dict(entry.to_dict()) == entry

    meta = WorldMetadata(
        world_id="-3yMZcw6CwA=",
        level_name="Redstone Lab",
        min_compatible_version=BedrockVersion((26, 70, 0, 0, 0)),
        last_opened_version=None,
        last_played_epoch=1_766_700_000,
        game_mode=GameMode.CREATIVE,
        total_bytes=2048,
        file_count=1,
        ldb_file_count=1,
        is_default_my_world=False,
        has_experimental_flags=False,
    )
    manifest = SnapshotManifest(
        snapshot_id="snap-001",
        created_at="2026-12-26T00:00:00Z",
        source_kind="adb",
        source_label="Tablet A",
        source_game_version=BedrockVersion((26, 70, 0, 0, 0)),
        note="Before update",
        worlds=(meta,),
        files=(entry,),
        total_bytes=2048,
        newly_stored_bytes=2048,
        deduplicated_bytes=0,
    )
    assert SnapshotManifest.from_dict(manifest.to_dict()) == manifest

    manifest_no_version = SnapshotManifest(
        snapshot_id="snap-002",
        created_at="2026-12-26T00:05:00Z",
        source_kind="folder",
        source_label="Folder Import",
        source_game_version=None,
        note="",
        worlds=(),
        files=(),
        total_bytes=0,
        newly_stored_bytes=0,
        deduplicated_bytes=0,
    )
    assert SnapshotManifest.from_dict(manifest_no_version.to_dict()) == manifest_no_version

    bad_manifest = manifest.to_dict()
    bad_manifest["worlds"] = "not-a-list"
    with pytest.raises(ValueError):
        SnapshotManifest.from_dict(bad_manifest)

    for bad_version in (None, 2, True, "1"):
        bad_sv = manifest.to_dict()
        bad_sv["schema_version"] = bad_version
        with pytest.raises(ValueError):
            SnapshotManifest.from_dict(bad_sv)

    bad_world_item = manifest.to_dict()
    bad_world_item["worlds"] = [123]
    with pytest.raises(ValueError):
        SnapshotManifest.from_dict(bad_world_item)

    bad_file_item = manifest.to_dict()
    bad_file_item["files"] = [None]
    with pytest.raises(ValueError):
        SnapshotManifest.from_dict(bad_file_item)

    with pytest.raises(ValueError):
        SnapshotFileEntry("../escape", "a" * 64, "b" * 32, -1, False)
    with pytest.raises(ValueError):
        SnapshotFileEntry("minecraftWorlds/w/level.dat", "badhash", "b" * 32, 1, False)
    with pytest.raises(ValueError):
        SnapshotFileEntry("minecraftWorlds/w/level.dat", "a" * 64, "BADMD5", 1, False)
    with pytest.raises(ValueError):
        SnapshotManifest(
            snapshot_id="../vault",
            created_at="2026-12-26T00:00:00Z",
            source_kind="adb",
            source_label="Tablet A",
            source_game_version=None,
            note="",
            worlds=(),
            files=(),
            total_bytes=0,
            newly_stored_bytes=0,
            deduplicated_bytes=0,
        )
    with pytest.raises(ValueError):
        SnapshotManifest(
            snapshot_id="snap-003",
            created_at="2026-12-26T00:00:00Z",
            source_kind="cloud",
            source_label="bad kind",
            source_game_version=None,
            note="",
            worlds=(),
            files=(),
            total_bytes=0,
            newly_stored_bytes=0,
            deduplicated_bytes=0,
        )
    with pytest.raises(ValueError):
        SnapshotManifest(
            snapshot_id="snap-003b",
            created_at="2026-12-26T00:00:00Z",
            source_kind="folder",
            source_label="x" * 201,
            source_game_version=None,
            note="",
            worlds=(),
            files=(),
            total_bytes=0,
            newly_stored_bytes=0,
            deduplicated_bytes=0,
        )
    with pytest.raises(ValueError):
        SnapshotManifest(
            snapshot_id="snap-004",
            created_at="2026-12-26T00:00:00Z",
            source_kind="folder",
            source_label="ok",
            source_game_version=None,
            note="n" * 501,
            worlds=(),
            files=(),
            total_bytes=0,
            newly_stored_bytes=0,
            deduplicated_bytes=0,
        )
    with pytest.raises(ValueError):
        SnapshotManifest(
            snapshot_id="snap-005",
            created_at="2026-12-26T00:00:00Z",
            source_kind="folder",
            source_label="ok",
            source_game_version=None,
            note="",
            worlds=(),
            files=(),
            total_bytes=True,
            newly_stored_bytes=0,
            deduplicated_bytes=0,
        )


def test_restore_receipt_round_trip_and_validation() -> None:
    receipt = RestoreReceipt(
        receipt_id="rcpt-001",
        restored_at="2026-12-26T01:00:00Z",
        snapshot_id="snap-001",
        target_kind="adb",
        target_label="Phone B",
        target_game_version=BedrockVersion((26, 71, 0, 0, 0)),
        world_ids=("-3yMZcw6CwA=",),
        staged_backup_path="/tmp/staging",
        verified_world_ids=("-3yMZcw6CwA=",),
    )
    assert RestoreReceipt.from_dict(receipt.to_dict()) == receipt

    receipt_none = RestoreReceipt(
        receipt_id="rcpt-002",
        restored_at="2026-12-26T01:05:00Z",
        snapshot_id="snap-001",
        target_kind="folder",
        target_label="Export",
        target_game_version=None,
        world_ids=("abc=",),
        staged_backup_path=None,
    )
    assert RestoreReceipt.from_dict(receipt_none.to_dict()) == receipt_none

    bad_receipt = receipt.to_dict()
    bad_receipt["world_ids"] = "not-a-list"
    with pytest.raises(ValueError):
        RestoreReceipt.from_dict(bad_receipt)

    bad_staged = receipt.to_dict()
    bad_staged["staged_backup_path"] = 42
    with pytest.raises(ValueError):
        RestoreReceipt.from_dict(bad_staged)

    for bad_version in (None, 2, True, "1"):
        bad_sv = receipt.to_dict()
        bad_sv["schema_version"] = bad_version
        with pytest.raises(ValueError):
            RestoreReceipt.from_dict(bad_sv)

    missing_verified = receipt.to_dict()
    del missing_verified["verified_world_ids"]
    with pytest.raises(ValueError):
        RestoreReceipt.from_dict(missing_verified)

    bad_wids = receipt.to_dict()
    bad_wids["world_ids"] = [None]
    with pytest.raises(ValueError):
        RestoreReceipt.from_dict(bad_wids)

    bad_verified = receipt.to_dict()
    bad_verified["verified_world_ids"] = [123]
    with pytest.raises(ValueError):
        RestoreReceipt.from_dict(bad_verified)

    with pytest.raises(ValueError):
        RestoreReceipt(
            receipt_id="../evil",
            restored_at="2026-12-26T01:00:00Z",
            snapshot_id="snap-001",
            target_kind="adb",
            target_label="Phone B",
            target_game_version=None,
            world_ids=("abc=",),
            staged_backup_path=None,
        )
    with pytest.raises(ValueError):
        RestoreReceipt(
            receipt_id="rcpt-003",
            restored_at="2026-12-26T01:00:00Z",
            snapshot_id="snap-001",
            target_kind="cloud",
            target_label="Phone B",
            target_game_version=None,
            world_ids=("abc=",),
            staged_backup_path=None,
        )
    with pytest.raises(ValueError):
        RestoreReceipt(
            receipt_id="rcpt-004",
            restored_at="2026-12-26T01:00:00Z",
            snapshot_id="snap-001",
            target_kind="folder",
            target_label="y" * 201,
            target_game_version=None,
            world_ids=("abc=",),
            staged_backup_path=None,
        )


def test_device_diagnosis_to_dict() -> None:
    diag = DeviceDiagnosis(
        serial="DEV001",
        state="device",
        model="SampleTab",
        android_release="14",
        minecraft_installed=True,
        minecraft_version=BedrockVersion((26, 70, 0, 0, 0)),
        allow_backup_flag=False,
        storage_location=StorageLocation.EXTERNAL,
        external_worlds_readable=True,
        world_count=12,
        warnings=("allowBackup is false",),
    )
    payload = diag.to_dict()
    assert payload["minecraft_version"] == "26.70.0"
    assert payload["storage_location"] == "external"
    assert payload["warnings"] == ["allowBackup is false"]

    diag_none = DeviceDiagnosis(
        serial="DEV002",
        state="unauthorized",
        model=None,
        android_release=None,
        minecraft_installed=False,
        minecraft_version=None,
        allow_backup_flag=None,
        storage_location=StorageLocation.UNKNOWN,
        external_worlds_readable=False,
        world_count=0,
    )
    assert diag_none.to_dict()["minecraft_version"] is None
