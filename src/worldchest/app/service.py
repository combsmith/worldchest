"""Application orchestration service shared by the CLI and localhost Parent UI."""

from __future__ import annotations

import os
import secrets
import threading
import weakref
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

from worldchest.adapters.adb import AdbDeviceAdapter, AdbRunner, SubprocessAdbRunner
from worldchest.adapters.filesystem import FilesystemWorldAdapter
from worldchest.adapters.mcworld import (
    export_world_to_mcworld,
    import_mcworld_bytes,
    read_mcworld_archive,
)
from worldchest.brand import (
    BRAND_NAME,
    CANONICAL_SITE_URL,
    OFFICIAL_DISCLAIMER,
    PUBLISHER_NAME,
    SECONDARY_TAGLINE,
    SUPPORT_EMAIL,
)
from worldchest.domain.compatibility import (
    CompatibilityReport,
    check_restore_compatibility,
    find_prunable_worlds,
)
from worldchest.domain.models import (
    BedrockVersion,
    DeviceAccessError,
    DeviceDiagnosis,
    IntegrityMismatchError,
    ParentConsentRecord,
    RestoreReceipt,
    SnapshotManifest,
    SnapshotNotFoundError,
    VersionIncompatibleError,
    WorldChestError,
    WorldMetadata,
)
from worldchest.vault.store import VaultStore

_MAX_RECEIPT_LABEL_LEN = 200
_DESTINATION_LOCKS: weakref.WeakValueDictionary[tuple[str, str], threading.Lock] = (
    weakref.WeakValueDictionary()
)
_DESTINATION_LOCKS_GUARD = threading.Lock()


def _lexical_folder_key(raw_target: str) -> str:
    """Normalize a folder path lexically without querying the filesystem."""
    candidate = raw_target.replace("\\", "/")
    if not candidate.startswith("/"):
        candidate = f"{Path.cwd().as_posix()}/{candidate}"
    parts: list[str] = []
    for segment in candidate.split("/"):
        if segment in ("", "."):
            continue
        if segment == "..":
            if parts:
                parts.pop()
            continue
        parts.append(segment)
    return "/" + "/".join(parts)


def _folder_worlds_key(raw_target: str) -> str:
    """Key a folder target so a com.mojang root and its minecraftWorlds dir share one lock."""
    key = _lexical_folder_key(raw_target)
    suffix = "/minecraftWorlds"
    if key.endswith(suffix):
        return key[: -len(suffix)] or "/"
    return key


def _destination_lock(target_kind: str, target: str) -> threading.Lock:
    """Return the process-wide lock serializing restores to one destination."""
    key = (target_kind, _folder_worlds_key(target) if target_kind == "folder" else target)
    with _DESTINATION_LOCKS_GUARD:
        lock = _DESTINATION_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _DESTINATION_LOCKS[key] = lock
        return lock


def _timestamp_tag() -> str:
    return f"{datetime.now(UTC).strftime('%Y%m%dT%H%M%S%fZ')}-{secrets.token_hex(3)}"


class WorldChestService:
    """Single use-case boundary coordinating vault, consent, and transfer adapters."""

    def __init__(self, vault_dir: Path, *, adb_runner: AdbRunner | None = None) -> None:
        self.vault_dir = vault_dir
        self.vault = VaultStore(vault_dir)
        self.filesystem = FilesystemWorldAdapter()
        if adb_runner is not None:
            self.adb_runner: AdbRunner = adb_runner
        else:
            env_adb = os.environ.get("ADB_PATH", "").strip()
            self.adb_runner = (
                SubprocessAdbRunner(adb_binary=env_adb) if env_adb else SubprocessAdbRunner()
            )
        self.adb = AdbDeviceAdapter(self.adb_runner)

    def _require_adb_device_ready(self, serial: str, *, action: str) -> DeviceDiagnosis:
        diagnosis = self.adb.diagnose_device(serial)
        if diagnosis.state != "device":
            details = "; ".join(diagnosis.warnings) or f"Device state is {diagnosis.state!r}"
            raise DeviceAccessError(f"Device {serial!r} is not ready for {action}: {details}")
        return diagnosis

    def init_vault(self) -> dict[str, object]:
        """Initialize the local/parent-owned vault directory and return metadata."""
        return self.vault.consent.initialize()

    def get_status(self) -> dict[str, object]:
        """Return brand disclosures, consent state, and vault storage metrics."""
        consent = self.vault.consent.get_consent()
        summary = self.vault.storage_summary()
        return {
            "brand": BRAND_NAME,
            "tagline": SECONDARY_TAGLINE,
            "disclaimer": OFFICIAL_DISCLAIMER,
            "publisher": PUBLISHER_NAME,
            "support_email": SUPPORT_EMAIL,
            "site_url": CANONICAL_SITE_URL,
            "vault_dir": str(self.vault_dir),
            "vault_initialized": self.vault.consent.is_initialized(),
            "consent": consent.to_dict() if consent is not None else None,
            "storage": summary,
        }

    def grant_consent(
        self, *, guardian_confirmed_adult: bool, guardian_label: str
    ) -> ParentConsentRecord:
        """Record adult parent/guardian authorization to access local world data."""
        return self.vault.consent.record_consent(
            guardian_confirmed_adult=guardian_confirmed_adult,
            guardian_label=guardian_label,
        )

    def revoke_consent(self) -> None:
        """Revoke adult parent/guardian consent in vault metadata."""
        self.vault.consent.revoke_consent()

    def diagnose_adb(self, serial: str | None = None) -> list[DeviceDiagnosis]:
        """Inspect connected Android devices (or a single serial) over ADB."""
        if serial is not None:
            return [self.adb.diagnose_device(serial)]
        devices = self.adb.list_device_serials()
        return [self.adb.diagnose_device(dev_serial) for dev_serial, _state in devices]

    def pair_adb_wireless(
        self, host_port: str, pairing_code: str, *, connect_host_port: str | None = None
    ) -> dict[str, str]:
        """Pair with Android Wireless Debugging using a 6-digit code and optionally connect."""
        pair_output = self.adb.pair_wireless(host_port, pairing_code)
        result: dict[str, str] = {"pair_output": pair_output}
        if connect_host_port:
            result["connect_output"] = self.adb.connect_wireless(connect_host_port)
        return result

    def scan_source(self, *, source_kind: str, source_path_or_serial: str) -> dict[str, object]:
        """Inspect worlds in a folder or Android device without writing a snapshot."""
        self.vault.consent.require_consent()
        worlds = self._read_worlds_for_scan(source_kind, source_path_or_serial)
        prunable = find_prunable_worlds(worlds)
        return {
            "source_kind": source_kind,
            "source_label": source_path_or_serial,
            "world_count": len(worlds),
            "worlds": [world.to_dict() for world in worlds],
            "prunable_world_ids": [world.world_id for world in prunable],
            "prunable_bytes": sum(world.total_bytes for world in prunable),
        }

    def _read_worlds_for_scan(
        self, source_kind: str, source_path_or_serial: str
    ) -> list[WorldMetadata]:
        if source_kind == "folder":
            return self.filesystem.list_worlds_in_dir(Path(source_path_or_serial))
        if source_kind == "adb":
            self._require_adb_device_ready(source_path_or_serial, action="scan")
            files = self.adb.pull_com_mojang_files(source_path_or_serial, include_media=False)
            grouped: dict[str, dict[str, bytes]] = {}
            for rel_path, content in files.items():
                parts = rel_path.split("/")
                if len(parts) >= 3 and parts[0].lower() == "minecraftworlds":
                    grouped.setdefault(parts[1], {})["/".join(parts[2:])] = content
            from worldchest.domain.nbt import extract_world_metadata

            return [
                extract_world_metadata(world_id, inner)
                for world_id, inner in sorted(grouped.items())
                if "level.dat" in inner
            ]
        raise WorldChestError(f"Unsupported scan source kind: {source_kind!r}")

    def backup_from_folder(
        self,
        source_dir: Path,
        *,
        note: str = "",
        include_media: bool = False,
        source_version: BedrockVersion | None = None,
    ) -> SnapshotManifest:
        """Create a deduplicated snapshot from a local or parent-synced com.mojang folder."""
        self.vault.consent.require_consent()
        files = self.filesystem.scan_com_mojang_dir(source_dir, include_media=include_media)
        return self.vault.create_snapshot(
            files,
            source_kind="folder",
            source_label=str(source_dir),
            source_game_version=source_version,
            note=note,
            include_media=include_media,
        )

    def backup_from_adb(
        self, serial: str, *, note: str = "", include_media: bool = False
    ) -> SnapshotManifest:
        """Stream worlds from an Android device over ADB into a deduplicated snapshot."""
        self.vault.consent.require_consent()
        diagnosis = self._require_adb_device_ready(serial, action="backup")
        files = self.adb.pull_com_mojang_files(serial, include_media=include_media)
        return self.vault.create_snapshot(
            files,
            source_kind="adb",
            source_label=diagnosis.model or serial,
            source_game_version=diagnosis.minecraft_version,
            note=note,
            include_media=include_media,
        )

    def import_mcworld(
        self, archive_path: Path, *, world_id: str | None = None, note: str = ""
    ) -> SnapshotManifest:
        """Import a Tier 1 .mcworld file from disk into a new versioned snapshot."""
        self.vault.consent.require_consent()
        files = read_mcworld_archive(archive_path, world_id=world_id)
        return self.vault.create_snapshot(
            files,
            source_kind="mcworld",
            source_label=archive_path.name,
            note=note,
            include_media=False,
        )

    def import_mcworld_bytes(
        self,
        archive_bytes: bytes,
        *,
        filename: str = "upload.mcworld",
        world_id: str | None = None,
        note: str = "",
    ) -> SnapshotManifest:
        """Import uploaded .mcworld bytes into a new versioned snapshot."""
        self.vault.consent.require_consent()
        files = import_mcworld_bytes(archive_bytes, world_id=world_id)
        return self.vault.create_snapshot(
            files,
            source_kind="mcworld",
            source_label=Path(filename).name or "upload.mcworld",
            note=note,
            include_media=False,
        )

    def export_mcworld(self, snapshot_id: str, world_id: str, output_path: Path) -> Path:
        """Export a single world from a verified snapshot as a .mcworld archive."""
        self.vault.consent.require_consent()
        manifest = self.vault.get_snapshot(snapshot_id)
        if world_id not in {world.world_id for world in manifest.worlds}:
            raise SnapshotNotFoundError(f"World {world_id!r} not found in snapshot {snapshot_id!r}")
        files = self.vault.materialize_snapshot_files(
            snapshot_id, world_ids=[world_id], include_media=False
        )
        return export_world_to_mcworld(files, world_id, output_path)

    def list_snapshots(self) -> list[SnapshotManifest]:
        """List all snapshots in the vault newest-first."""
        return self.vault.list_snapshots()

    def get_snapshot(self, snapshot_id: str) -> SnapshotManifest:
        """Retrieve a single snapshot manifest by ID."""
        return self.vault.get_snapshot(snapshot_id)

    def verify_snapshot(self, snapshot_id: str) -> list[str]:
        """Verify SHA-256, MD5, and size integrity of every blob in a snapshot."""
        return self.vault.verify_snapshot_integrity(snapshot_id)

    @staticmethod
    def compatibility_warnings(report: CompatibilityReport) -> list[str]:
        """Return plain-language soft warnings when restore compatibility is unverified."""
        warnings: list[str] = []
        if report.target_version is None:
            warnings.append(
                "Target Minecraft version is unknown; downgrade protection could not run. "
                "Confirm the destination runs a compatible or newer Minecraft release "
                "before opening worlds."
            )
        if report.unverified_world_ids:
            joined = ", ".join(report.unverified_world_ids)
            warnings.append(
                f"Minimum compatible Minecraft version is missing for world(s): {joined}."
            )
        return warnings

    def restore_snapshot(
        self,
        snapshot_id: str,
        *,
        target_kind: str,
        target_path_or_serial: str,
        world_ids: Sequence[str] | None = None,
        target_version: BedrockVersion | None = None,
        allow_version_override: bool = False,
        verify_integrity: bool = True,
    ) -> RestoreReceipt:
        """Restore or rewind a snapshot non-destructively after integrity and version checks."""
        receipt, _report = self.restore_snapshot_with_report(
            snapshot_id,
            target_kind=target_kind,
            target_path_or_serial=target_path_or_serial,
            world_ids=world_ids,
            target_version=target_version,
            allow_version_override=allow_version_override,
            verify_integrity=verify_integrity,
        )
        return receipt

    def restore_snapshot_with_report(
        self,
        snapshot_id: str,
        *,
        target_kind: str,
        target_path_or_serial: str,
        world_ids: Sequence[str] | None = None,
        target_version: BedrockVersion | None = None,
        allow_version_override: bool = False,
        verify_integrity: bool = True,
    ) -> tuple[RestoreReceipt, CompatibilityReport]:
        """Restore a snapshot and return both its receipt and compatibility report."""
        self.vault.consent.require_consent()
        manifest = self.vault.get_snapshot(snapshot_id)
        if verify_integrity:
            integrity_errors = self.vault.verify_snapshot_integrity(snapshot_id)
            if integrity_errors:
                raise IntegrityMismatchError(
                    f"Snapshot {snapshot_id!r} failed integrity check: "
                    f"{'; '.join(integrity_errors)}"
                )

        selected_worlds = self._select_worlds_for_restore(manifest, world_ids)
        effective_target_version = self._resolve_target_version(
            target_kind, target_path_or_serial, target_version
        )
        report = check_restore_compatibility(selected_worlds, effective_target_version)
        if not report.compatible and not allow_version_override:
            messages = "; ".join(issue.message for issue in report.issues)
            raise VersionIncompatibleError(messages)

        if len(target_path_or_serial) > _MAX_RECEIPT_LABEL_LEN:
            raise WorldChestError(
                f"Restore target is too long to record in a receipt "
                f"(max {_MAX_RECEIPT_LABEL_LEN} characters); nothing was changed."
            )

        selected_ids = [world.world_id for world in selected_worlds]
        include_media = world_ids is None
        files = self.vault.materialize_snapshot_files(
            snapshot_id,
            world_ids=selected_ids if world_ids is not None else None,
            include_media=include_media,
            verify_integrity=verify_integrity,
        )
        tag = _timestamp_tag()
        with _destination_lock(target_kind, target_path_or_serial):
            staged_backup_path = self._execute_restore_target(
                target_kind,
                target_path_or_serial,
                files,
                tag,
                preserve_unselected=(world_ids is not None),
            )
            receipt = self.vault.record_restore_receipt(
                snapshot_id=snapshot_id,
                target_kind=target_kind,
                target_label=target_path_or_serial,
                target_game_version=effective_target_version,
                world_ids=selected_ids,
                staged_backup_path=staged_backup_path,
            )
        return receipt, report

    def _select_worlds_for_restore(
        self, manifest: SnapshotManifest, world_ids: Sequence[str] | None
    ) -> list[WorldMetadata]:
        if world_ids is None:
            return list(manifest.worlds)
        if not world_ids:
            raise ValueError("world_ids must not be empty when specified")
        by_id = {world.world_id: world for world in manifest.worlds}
        selected: list[WorldMetadata] = []
        for wid in dict.fromkeys(world_ids):
            if wid not in by_id:
                raise WorldChestError(
                    f"World {wid!r} is not present in snapshot {manifest.snapshot_id!r}"
                )
            selected.append(by_id[wid])
        return selected

    def _resolve_target_version(
        self, target_kind: str, target_path_or_serial: str, explicit_version: BedrockVersion | None
    ) -> BedrockVersion | None:
        if target_kind == "adb":
            diagnosis = self._require_adb_device_ready(target_path_or_serial, action="restore")
            return explicit_version if explicit_version is not None else diagnosis.minecraft_version
        return explicit_version

    def _execute_restore_target(
        self,
        target_kind: str,
        target_path_or_serial: str,
        files: dict[str, bytes],
        timestamp_tag: str,
        *,
        preserve_unselected: bool = False,
    ) -> str | None:
        if target_kind == "folder":
            return self.filesystem.restore_to_com_mojang_dir(
                Path(target_path_or_serial),
                files,
                timestamp_tag=timestamp_tag,
                preserve_unselected=preserve_unselected,
            )
        if target_kind == "adb":
            return self.adb.restore_worlds_android15_safe(
                target_path_or_serial,
                files,
                timestamp_tag=timestamp_tag,
                preserve_unselected=preserve_unselected,
            )
        raise WorldChestError(f"Unsupported restore target kind: {target_kind!r}")

    def list_receipts(self) -> list[RestoreReceipt]:
        """List all restore receipts newest-first."""
        return self.vault.list_restore_receipts()

    def confirm_in_game_load(
        self, receipt_id: str, verified_world_ids: Sequence[str], *, replace: bool = False
    ) -> RestoreReceipt:
        """Record parent confirmation that restored worlds open in-game without crashing.

        With ``replace=True`` the given IDs become the full confirmed set, so a parent can
        un-confirm a world; otherwise they are merged into existing confirmations.
        """
        return self.vault.confirm_worlds_loaded_in_game(
            receipt_id, verified_world_ids, replace=replace
        )
