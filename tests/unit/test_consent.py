"""Unit tests for parental consent persistence and enforcement."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from worldchest.brand import BRAND_NAME, OFFICIAL_DISCLAIMER, PUBLISHER_NAME, SUPPORT_EMAIL
from worldchest.domain.models import ConsentRequiredError, WorldChestError
from worldchest.vault.consent import ParentConsentManager


def test_initialize_creates_vault_layout_and_brand_metadata(tmp_path: Path) -> None:
    vault_dir = tmp_path / "vault"
    manager = ParentConsentManager(vault_dir)

    assert not manager.is_initialized()
    assert manager.get_consent() is None

    metadata = manager.initialize()

    assert manager.is_initialized()
    assert (vault_dir / "blobs").is_dir()
    assert (vault_dir / "snapshots").is_dir()
    assert (vault_dir / "receipts").is_dir()
    assert (vault_dir / "vault.json").is_file()

    assert metadata["schema_version"] == 1
    assert metadata["brand"] == BRAND_NAME
    assert metadata["publisher"] == PUBLISHER_NAME
    assert metadata["support_email"] == SUPPORT_EMAIL
    assert metadata["disclaimer"] == OFFICIAL_DISCLAIMER
    assert isinstance(metadata["created_at"], str)
    assert metadata["consent"] is None

    on_disk = json.loads((vault_dir / "vault.json").read_text(encoding="utf-8"))
    assert on_disk == metadata


def test_get_vault_metadata_raises_when_uninitialized(tmp_path: Path) -> None:
    manager = ParentConsentManager(tmp_path / "missing-vault")

    with pytest.raises(WorldChestError, match="not initialized"):
        manager.get_vault_metadata()


def test_get_vault_metadata_raises_on_corrupt_json(tmp_path: Path) -> None:
    vault_dir = tmp_path / "vault"
    vault_dir.mkdir()
    (vault_dir / "vault.json").write_text("{not valid json", encoding="utf-8")
    manager = ParentConsentManager(vault_dir)

    with pytest.raises(WorldChestError, match="Corrupt vault metadata"):
        manager.get_vault_metadata()


def test_get_vault_metadata_raises_on_non_object_json(tmp_path: Path) -> None:
    vault_dir = tmp_path / "vault"
    vault_dir.mkdir()
    (vault_dir / "vault.json").write_text('["not", "an", "object"]', encoding="utf-8")
    manager = ParentConsentManager(vault_dir)

    with pytest.raises(WorldChestError, match="Corrupt vault metadata"):
        manager.get_vault_metadata()


def test_record_consent_auto_initializes_and_persists(tmp_path: Path) -> None:
    vault_dir = tmp_path / "vault"
    manager = ParentConsentManager(vault_dir)

    record = manager.record_consent(guardian_confirmed_adult=True, guardian_label="  Mom  ")

    assert manager.is_initialized()
    assert record.guardian_confirmed_adult is True
    assert record.guardian_label == "Mom"
    assert record.policy_version == "1.0"
    assert record.consented_at

    assert manager.get_consent() == record
    assert manager.require_consent() == record


def test_initialize_is_idempotent_and_preserves_existing_consent(tmp_path: Path) -> None:
    vault_dir = tmp_path / "vault"
    manager = ParentConsentManager(vault_dir)
    first = manager.record_consent(guardian_confirmed_adult=True, guardian_label="Dad")
    created_at = manager.get_vault_metadata()["created_at"]

    metadata = manager.initialize()

    assert metadata["created_at"] == created_at
    assert manager.get_consent() == first


@pytest.mark.parametrize(
    ("confirmed", "label", "match"),
    [
        (False, "Mom", "adult"),
        (False, "", "adult"),
        (True, "", "label"),
        (True, "   \t\n  ", "label"),
    ],
)
def test_record_consent_rejects_missing_adult_confirmation_or_label(
    tmp_path: Path, confirmed: bool, label: str, match: str
) -> None:
    manager = ParentConsentManager(tmp_path / "vault")

    with pytest.raises(ConsentRequiredError, match=match):
        manager.record_consent(guardian_confirmed_adult=confirmed, guardian_label=label)

    assert not manager.is_initialized()


def test_require_consent_raises_when_missing_or_revoked(tmp_path: Path) -> None:
    manager = ParentConsentManager(tmp_path / "vault")

    with pytest.raises(
        ConsentRequiredError,
        match="Adult parent or guardian consent is required before accessing Minecraft world data",
    ):
        manager.require_consent()

    manager.record_consent(guardian_confirmed_adult=True, guardian_label="Parent")
    manager.revoke_consent()

    assert manager.get_consent() is None
    assert manager.get_vault_metadata()["consent"] is None
    with pytest.raises(ConsentRequiredError, match="Adult parent or guardian consent is required"):
        manager.require_consent()


def test_revoke_consent_on_uninitialized_vault_initializes_with_null_consent(
    tmp_path: Path,
) -> None:
    manager = ParentConsentManager(tmp_path / "vault")

    manager.revoke_consent()

    assert manager.is_initialized()
    assert manager.get_consent() is None


def test_require_consent_raises_when_stored_record_has_false_flag(tmp_path: Path) -> None:
    vault_dir = tmp_path / "vault"
    manager = ParentConsentManager(vault_dir)
    metadata = manager.initialize()
    metadata["consent"] = {
        "guardian_confirmed_adult": False,
        "guardian_label": "Parent",
        "consented_at": "2026-12-26T00:00:00+00:00",
        "policy_version": "1.0",
    }
    (vault_dir / "vault.json").write_text(json.dumps(metadata), encoding="utf-8")

    with pytest.raises(ConsentRequiredError, match="Adult parent or guardian consent is required"):
        manager.require_consent()


def test_get_consent_raises_on_corrupt_consent_shape(tmp_path: Path) -> None:
    vault_dir = tmp_path / "vault"
    manager = ParentConsentManager(vault_dir)
    metadata = manager.initialize()
    metadata["consent"] = "not-a-dict"
    (vault_dir / "vault.json").write_text(json.dumps(metadata), encoding="utf-8")

    with pytest.raises(WorldChestError, match="Corrupt consent record"):
        manager.get_consent()


def test_get_consent_raises_on_invalid_consent_fields(tmp_path: Path) -> None:
    vault_dir = tmp_path / "vault"
    manager = ParentConsentManager(vault_dir)
    metadata = manager.initialize()
    metadata["consent"] = {"guardian_confirmed_adult": "yes"}
    (vault_dir / "vault.json").write_text(json.dumps(metadata), encoding="utf-8")

    with pytest.raises(WorldChestError, match="Corrupt consent record"):
        manager.get_consent()


def test_atomic_write_cleans_up_temp_file_on_replace_failure(tmp_path: Path) -> None:
    manager = ParentConsentManager(tmp_path / "vault")

    with (
        patch("worldchest.vault.consent.os.replace", side_effect=OSError("disk full")),
        pytest.raises(OSError, match="disk full"),
    ):
        manager.initialize()

    leftover_tmp = list((tmp_path / "vault").glob("*.tmp"))
    assert leftover_tmp == []
    assert not manager.is_initialized()


def test_atomic_write_propagates_temp_file_creation_failure(tmp_path: Path) -> None:
    manager = ParentConsentManager(tmp_path / "vault")

    with (
        patch(
            "worldchest.vault.consent.tempfile.NamedTemporaryFile",
            side_effect=OSError("permission denied"),
        ),
        pytest.raises(OSError, match="permission denied"),
    ):
        manager.initialize()

    assert not manager.is_initialized()


def test_invalid_utf8_and_incomplete_vault_metadata_are_rejected(tmp_path: Path) -> None:
    manager = ParentConsentManager(tmp_path / "vault")
    manager.vault_dir.mkdir()
    manager.metadata_path.write_bytes(b"\xff")
    with pytest.raises(WorldChestError, match="Corrupt vault metadata"):
        manager.get_vault_metadata()
    manager.metadata_path.write_text("{}", encoding="utf-8")
    with pytest.raises(WorldChestError, match="missing"):
        manager.initialize()
    assert manager.metadata_path.read_text(encoding="utf-8") == "{}"


def test_unsupported_schema_version_is_rejected(tmp_path: Path) -> None:
    manager = ParentConsentManager(tmp_path / "vault")
    metadata = manager.initialize()
    metadata["schema_version"] = 99
    manager.metadata_path.write_text(json.dumps(metadata), encoding="utf-8")
    with pytest.raises(WorldChestError, match="Unsupported"):
        manager.get_vault_metadata()
