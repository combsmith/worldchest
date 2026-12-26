"""Command-line interface for WorldChest local Minecraft Bedrock world backups."""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import NoReturn

from worldchest.adapters.adb import AdbRunner, SubprocessAdbRunner
from worldchest.app.service import WorldChestService
from worldchest.brand import (
    BRAND_NAME,
    CANONICAL_SITE_URL,
    OFFICIAL_DISCLAIMER,
    PUBLISHER_NAME,
    SECONDARY_TAGLINE,
    SUPPORT_EMAIL,
    format_brand_banner,
)
from worldchest.domain.models import (
    BedrockVersion,
    ConsentRequiredError,
    DeviceAccessError,
    IntegrityMismatchError,
    SnapshotManifest,
    UnsafeArchiveError,
    VersionIncompatibleError,
    WorldChestError,
)

DEFAULT_VAULT_DIR = ".worldchest-vault"
DEFAULT_SERVE_HOST = "127.0.0.1"
DEFAULT_SERVE_PORT = 8765
_LOOPBACK_URL_PREFIXES: dict[str, str] = {
    "127.0.0.1": "http://127.0.0.1",
    "localhost": "http://localhost",
    "::1": "http://[::1]",
}

_CLI_EPILOG = (
    f"{OFFICIAL_DISCLAIMER}\n"
    f"Published by {PUBLISHER_NAME} | Contact: {SUPPORT_EMAIL} | {CANONICAL_SITE_URL}"
)


@dataclass(frozen=True)
class _CommandResult:
    """Structured outcome returned by a CLI command handler."""

    exit_code: int
    data: dict[str, object]
    text: str
    error_type: str | None = None
    error_message: str | None = None


_Handler = Callable[[argparse.Namespace, WorldChestService], _CommandResult]


class _WorldChestArgumentParser(argparse.ArgumentParser):
    """ArgumentParser whose usage errors also carry the official disclaimer (exit code 2)."""

    def error(self, message: str) -> NoReturn:
        self.print_usage(sys.stderr)
        self.exit(2, f"{self.prog}: error: {message}\n{OFFICIAL_DISCLAIMER}\n")


type _Subparsers = argparse._SubParsersAction[_WorldChestArgumentParser]


def _write_stdout(text: str) -> None:
    sys.stdout.write(f"{text}\n")
    sys.stdout.flush()


def _write_stderr(text: str) -> None:
    sys.stderr.write(f"{text}\n")
    sys.stderr.flush()


def _format_bytes(num_bytes: int) -> str:
    if num_bytes < 1024:
        return f"{num_bytes:,} B"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.1f} KiB"
    return f"{num_bytes / (1024 * 1024):.2f} MiB"


def _build_json_envelope(
    *,
    command: str,
    ok: bool,
    data: dict[str, object] | None = None,
    error: dict[str, object] | None = None,
) -> dict[str, object]:
    envelope: dict[str, object] = {
        "ok": ok,
        "command": command,
        "brand": BRAND_NAME,
        "publisher": PUBLISHER_NAME,
        "support_email": SUPPORT_EMAIL,
        "disclaimer": OFFICIAL_DISCLAIMER,
    }
    if data is not None:
        envelope["data"] = data
    if error is not None:
        envelope["error"] = error
    return envelope


def _exit_code_for_error(exc: Exception) -> int:
    if isinstance(exc, ConsentRequiredError):
        return 2
    if isinstance(exc, VersionIncompatibleError):
        return 3
    if isinstance(exc, (IntegrityMismatchError, UnsafeArchiveError)):
        return 4
    if isinstance(exc, DeviceAccessError):
        return 5
    return 1


def _build_service(vault_dir: Path, adb_runner: AdbRunner | None) -> WorldChestService:
    if adb_runner is not None:
        return WorldChestService(vault_dir, adb_runner=adb_runner)
    adb_path = os.environ.get("ADB_PATH")
    if adb_path:
        return WorldChestService(vault_dir, adb_runner=SubprocessAdbRunner(adb_binary=adb_path))
    return WorldChestService(vault_dir)


def _format_snapshot_summary(manifest: SnapshotManifest, heading: str) -> str:
    lines = [
        f"{heading}: {manifest.snapshot_id}",
        f"  Created: {manifest.created_at}",
        f"  Source:  {manifest.source_kind} ({manifest.source_label})",
        f"  Worlds:  {len(manifest.worlds)}",
        (
            f"  Size:    {_format_bytes(manifest.total_bytes)} total "
            f"({_format_bytes(manifest.newly_stored_bytes)} new, "
            f"{_format_bytes(manifest.deduplicated_bytes)} deduplicated)"
        ),
    ]
    if manifest.note:
        lines.append(f"  Note:    {manifest.note}")
    return "\n".join(lines)


def _cmd_init(_args: argparse.Namespace, service: WorldChestService) -> _CommandResult:
    metadata = service.init_vault()
    text = f"Initialized local vault at {service.vault_dir}."
    return _CommandResult(exit_code=0, data=metadata, text=text)


def _cmd_status(_args: argparse.Namespace, service: WorldChestService) -> _CommandResult:
    status = service.get_status()
    consent = status["consent"]
    storage = status["storage"]
    consent_line = (
        f"Active (guardian: {consent['guardian_label']}, at {consent['consented_at']})"
        if isinstance(consent, dict)
        else 'Not granted (run: worldchest consent --adult --guardian "Your Name")'
    )
    if not isinstance(storage, dict):
        raise WorldChestError("Vault status response is missing storage summary.")
    snapshot_count = int(storage["snapshot_count"])
    receipt_count = int(storage["receipt_count"])
    blob_count = int(storage["unique_blob_count"])
    blob_bytes = int(storage["vault_blob_bytes"])
    logical_bytes = int(storage["logical_total_bytes"])
    dedup_bytes = int(storage["total_deduplicated_bytes"])

    text = "\n".join(
        [
            format_brand_banner(),
            "",
            f"Vault directory: {status['vault_dir']}",
            f"Initialized:     {'yes' if status['vault_initialized'] else 'no'}",
            f"Parent consent:  {consent_line}",
            f"Snapshots:       {snapshot_count}",
            f"Receipts:        {receipt_count}",
            f"Unique blobs:    {blob_count} ({_format_bytes(blob_bytes)} on disk)",
            f"Logical total:   {_format_bytes(logical_bytes)}",
            f"Dedup savings:   {_format_bytes(dedup_bytes)}",
        ]
    )
    return _CommandResult(exit_code=0, data=status, text=text)


def _cmd_consent(args: argparse.Namespace, service: WorldChestService) -> _CommandResult:
    if args.revoke:
        if args.guardian is not None:
            raise ValueError("--guardian cannot be combined with --revoke.")
        service.revoke_consent()
        return _CommandResult(
            exit_code=0,
            data={"consent_active": False},
            text="Adult parent/guardian consent revoked.",
        )

    guardian_label: str | None = args.guardian
    if not guardian_label or not guardian_label.strip():
        raise ValueError("--guardian <label> is required when recording consent with --adult.")
    record = service.grant_consent(
        guardian_confirmed_adult=True,
        guardian_label=guardian_label.strip(),
    )
    return _CommandResult(
        exit_code=0,
        data=record.to_dict(),
        text=f"Adult parent/guardian consent recorded for '{record.guardian_label}'.",
    )


def _cmd_doctor(args: argparse.Namespace, service: WorldChestService) -> _CommandResult:
    diagnoses = service.diagnose_adb(args.serial)
    data: dict[str, object] = {"devices": [diag.to_dict() for diag in diagnoses]}
    if not diagnoses:
        return _CommandResult(
            exit_code=0,
            data=data,
            text="No Android devices detected over ADB.",
        )
    blocks: list[str] = []
    for diag in diagnoses:
        lines = [
            f"Device: {diag.serial} ({diag.state})",
            f"  Model:            {diag.model or 'unknown'}",
            f"  Android release:  {diag.android_release or 'unknown'}",
            (
                f"  Minecraft:        {diag.minecraft_version or 'installed'}"
                if diag.minecraft_installed
                else "  Minecraft:        not installed"
            ),
            f"  Storage location: {diag.storage_location.value}",
            f"  External worlds:  {diag.world_count} (readable: {diag.external_worlds_readable})",
        ]
        if diag.data_extraction_rules is not None:
            lines.append(f"  Extraction rules: {diag.data_extraction_rules}")
        for warning in diag.warnings:
            lines.append(f"  Warning:          {warning}")
        blocks.append("\n".join(lines))
    return _CommandResult(exit_code=0, data=data, text="\n\n".join(blocks))


def _cmd_pair(args: argparse.Namespace, service: WorldChestService) -> _CommandResult:
    result = service.pair_adb_wireless(
        args.host,
        args.code,
        connect_host_port=args.connect,
    )
    lines = [f"Paired with {args.host}: {result['pair_output']}"]
    if "connect_output" in result:
        lines.append(f"Connected to {args.connect}: {result['connect_output']}")
    data: dict[str, object] = dict(result)
    return _CommandResult(exit_code=0, data=data, text="\n".join(lines))


def _resolve_source(args: argparse.Namespace) -> tuple[str, str]:
    if args.folder is not None:
        return "folder", str(args.folder)
    return "adb", str(args.adb)


def _cmd_scan(args: argparse.Namespace, service: WorldChestService) -> _CommandResult:
    source_kind, source_target = _resolve_source(args)
    report = service.scan_source(source_kind=source_kind, source_path_or_serial=source_target)
    raw_worlds = report["worlds"]
    raw_prunable = report["prunable_world_ids"]
    prunable_ids = set(raw_prunable) if isinstance(raw_prunable, list) else set()
    lines = [
        f"Scan source: {source_kind} ({source_target})",
        f"Worlds found: {report['world_count']}",
    ]
    if isinstance(raw_worlds, list):
        for item in raw_worlds:
            if isinstance(item, dict):
                wid = str(item["world_id"])
                name = str(item["level_name"])
                size_str = _format_bytes(int(item["total_bytes"]))
                marker = " [prunable]" if wid in prunable_ids else ""
                lines.append(f"  - {wid}: {name} ({size_str}){marker}")
    raw_prunable_bytes = report["prunable_bytes"]
    prunable_bytes = int(raw_prunable_bytes) if isinstance(raw_prunable_bytes, int) else 0
    lines.append(f"Prunable worlds: {len(prunable_ids)} ({_format_bytes(prunable_bytes)})")
    lines.extend(_format_scan_extras(report))
    return _CommandResult(exit_code=0, data=report, text="\n".join(lines))


def _format_scan_extras(report: dict[str, object]) -> list[str]:
    lines: list[str] = []
    raw_clutter = report.get("clutter")
    if isinstance(raw_clutter, list) and raw_clutter:
        lines.append(f"Clutter findings: {len(raw_clutter)}")
        for item in raw_clutter:
            if isinstance(item, dict):
                flags = item.get("flags")
                flag_text = (
                    ", ".join(str(flag) for flag in flags) if isinstance(flags, list) else ""
                )
                lines.append(f"  ! {item.get('world_id')}: [{flag_text}]")
    raw_skipped = report.get("skipped_by_category")
    if isinstance(raw_skipped, dict) and raw_skipped:
        lines.append("Skipped by category:")
        for category, stats in sorted(raw_skipped.items()):
            if isinstance(stats, dict):
                count = int(stats["count"]) if isinstance(stats.get("count"), int) else 0
                byte_val = int(stats["bytes"]) if isinstance(stats.get("bytes"), int) else 0
                lines.append(f"  - {category}: {count} file(s) ({_format_bytes(byte_val)})")
    return lines


def _resolve_audit_source(args: argparse.Namespace) -> tuple[str, str]:
    if args.folder is not None:
        return "folder", str(args.folder)
    if args.adb is not None:
        return "adb", str(args.adb)
    return "snapshot", str(args.snapshot)


def _format_version_distribution(raw: object) -> str:
    if not isinstance(raw, dict) or not raw:
        return "none"
    return ", ".join(f"{ver}={count}" for ver, count in raw.items())


def _format_audit_compatibility(raw: object) -> list[str]:
    if not isinstance(raw, dict):
        return []
    target = raw.get("target_version") or "unspecified"
    compatible = "yes" if raw.get("compatible") is True else "no"
    verified = "yes" if raw.get("fully_verified") is True else "no"
    lines = [f"Compatibility: compatible={compatible}, target={target}, fully_verified={verified}"]
    issues = raw.get("issues")
    if isinstance(issues, list):
        for issue in issues:
            if isinstance(issue, dict):
                lines.append(f"  ! {issue.get('world_id')}: {issue.get('message')}")
    unverified = raw.get("unverified_world_ids")
    if isinstance(unverified, list) and unverified:
        lines.append(f"  Unverified min-version worlds: {', '.join(str(w) for w in unverified)}")
    return lines


def _cmd_audit(args: argparse.Namespace, service: WorldChestService) -> _CommandResult:
    source_kind, source_target = _resolve_audit_source(args)
    target_version = (
        BedrockVersion.parse(args.target_version) if args.target_version is not None else None
    )
    report = service.audit_library(
        source_kind=source_kind,
        source_path_or_serial_or_id=source_target,
        target_version=target_version,
    )
    total_bytes = report["total_bytes"]
    byte_int = int(total_bytes) if isinstance(total_bytes, int) else 0
    exp_ids = report.get("experimental_world_ids")
    exp_list = [str(wid) for wid in exp_ids] if isinstance(exp_ids, list) else []
    exp_text = f"{len(exp_list)} ({', '.join(exp_list)})" if exp_list else "0"
    clutter = report.get("clutter")
    clutter_list = clutter if isinstance(clutter, list) else []
    lines = [
        f"Audit source: {source_kind} ({source_target})",
        (
            f"Worlds: {report['world_count']} total "
            f"({report['meaningful_world_count']} meaningful, "
            f"{report['unreadable_world_count']} unreadable)"
        ),
        f"Size:   {_format_bytes(byte_int)} (bucket: {report['size_bucket']})",
        (
            f"Caps:   android_25mb={report['exceeds_android_25mb_autobackup']}, "
            f"realms_3_slot={report['exceeds_realms_3_slot_trial']}, "
            f"cloud_4gb={report['exceeds_4gb_cloud_cap']}"
        ),
        f"Min versions:         {_format_version_distribution(report['min_version_distribution'])}",
        (
            "Last opened versions: "
            f"{_format_version_distribution(report['last_opened_version_distribution'])}"
        ),
        f"Experimental worlds:  {exp_text}",
        *_format_audit_compatibility(report.get("compatibility")),
        f"Clutter findings:     {len(clutter_list)}",
    ]
    for item in clutter_list:
        if isinstance(item, dict):
            flags = item.get("flags")
            flag_text = ", ".join(str(flag) for flag in flags) if isinstance(flags, list) else ""
            lines.append(f"  ! {item.get('world_id')}: [{flag_text}]")
    return _CommandResult(exit_code=0, data=report, text="\n".join(lines))


def _format_signed_bytes(delta: int) -> str:
    sign = "+" if delta >= 0 else "-"
    return f"{sign}{_format_bytes(abs(delta))}"


def _format_diff_world_lines(label: str, raw_entries: object) -> list[str]:
    if not isinstance(raw_entries, list) or not raw_entries:
        return []
    lines = [f"{label} ({len(raw_entries)}):"]
    for item in raw_entries:
        if not isinstance(item, dict):
            continue
        wid = str(item.get("world_id", ""))
        byte_delta = int(item["bytes_delta"]) if isinstance(item.get("bytes_delta"), int) else 0
        file_delta = (
            int(item["file_count_delta"]) if isinstance(item.get("file_count_delta"), int) else 0
        )
        ldb_delta = (
            int(item["ldb_file_count_delta"])
            if isinstance(item.get("ldb_file_count_delta"), int)
            else 0
        )
        changed = (
            int(item["changed_file_count"])
            if isinstance(item.get("changed_file_count"), int)
            else 0
        )
        name_text = _format_diff_label(item)
        lines.append(
            f"  - {wid} ({name_text}): {_format_signed_bytes(byte_delta)}, "
            f"files {file_delta:+d}, ldb {ldb_delta:+d}, changed {changed}"
        )
    return lines


def _format_diff_label(item: dict[object, object]) -> str:
    old_name = item.get("old_level_name")
    new_name = item.get("new_level_name")
    old_ver = item.get("old_min_version") or "unknown"
    new_ver = item.get("new_min_version") or "unknown"
    if old_name is None:
        return f"{new_name}, min {new_ver}"
    if new_name is None:
        return f"{old_name}, min {old_ver}"
    parts: list[str] = []
    if old_name != new_name:
        parts.append(f"{old_name} -> {new_name}")
    else:
        parts.append(str(new_name))
    if old_ver != new_ver:
        parts.append(f"min {old_ver} -> {new_ver}")
    return ", ".join(parts)


def _cmd_diff(args: argparse.Namespace, service: WorldChestService) -> _CommandResult:
    report = service.diff_snapshots(args.from_snapshot, args.to_snapshot)
    data = report.to_dict()
    lines = [
        f"Snapshot diff: {report.from_snapshot_id} -> {report.to_snapshot_id}",
        f"Total byte delta: {_format_signed_bytes(report.total_bytes_delta)}",
        (
            f"Summary: {len(report.added_worlds)} added, {len(report.removed_worlds)} removed, "
            f"{len(report.modified_worlds)} modified, {len(report.unchanged_world_ids)} unchanged"
        ),
        *_format_diff_world_lines("Added", data["added_worlds"]),
        *_format_diff_world_lines("Removed", data["removed_worlds"]),
        *_format_diff_world_lines("Modified", data["modified_worlds"]),
    ]
    return _CommandResult(exit_code=0, data=data, text="\n".join(lines))


def _cmd_backup(args: argparse.Namespace, service: WorldChestService) -> _CommandResult:
    source_kind, source_target = _resolve_source(args)
    if source_kind == "folder":
        source_version = (
            BedrockVersion.parse(args.source_version) if args.source_version is not None else None
        )
        manifest = service.backup_from_folder(
            Path(source_target),
            note=args.note,
            include_media=args.include_media,
            source_version=source_version,
            world_ids=args.world_ids,
        )
    else:
        if args.source_version is not None:
            raise ValueError("--source-version is only supported with --folder backups.")
        manifest = service.backup_from_adb(
            source_target,
            note=args.note,
            include_media=args.include_media,
            world_ids=args.world_ids,
        )
    return _CommandResult(
        exit_code=0,
        data=manifest.to_dict(),
        text=_format_snapshot_summary(manifest, "Snapshot created"),
    )


def _cmd_snapshots(_args: argparse.Namespace, service: WorldChestService) -> _CommandResult:
    snapshots = service.list_snapshots()
    data: dict[str, object] = {"snapshots": [snap.to_dict() for snap in snapshots]}
    if not snapshots:
        return _CommandResult(exit_code=0, data=data, text="No snapshots found in vault.")
    text = "\n\n".join(_format_snapshot_summary(snap, "Snapshot") for snap in snapshots)
    return _CommandResult(exit_code=0, data=data, text=text)


def _format_vault_verify_lines(report: dict[str, object]) -> tuple[list[str], int]:
    snap_errors = report.get("snapshot_errors")
    rcpt_errors = report.get("receipt_errors")
    corrupt_blobs = report.get("corrupt_blobs")
    misplaced_blobs = report.get("misplaced_blobs")
    orphaned_blobs = report.get("orphaned_blobs")
    error_lines: list[str] = []
    if isinstance(snap_errors, dict):
        for sid, errs in sorted(snap_errors.items()):
            error_lines.append(f"  - snapshot {sid}: {errs}")
    if isinstance(rcpt_errors, dict):
        for rid, err in sorted(rcpt_errors.items()):
            error_lines.append(f"  - receipt {rid}: {err}")
    if isinstance(corrupt_blobs, list):
        error_lines.extend(f"  - corrupt blob: {item}" for item in corrupt_blobs)
    if isinstance(misplaced_blobs, list):
        error_lines.extend(f"  - misplaced blob: {item}" for item in misplaced_blobs)
    orphan_count = len(orphaned_blobs) if isinstance(orphaned_blobs, list) else 0
    return error_lines, orphan_count


def _cmd_verify(args: argparse.Namespace, service: WorldChestService) -> _CommandResult:
    if args.verify_all:
        report = service.verify_vault()
        error_lines, orphan_count = _format_vault_verify_lines(report)
        snap_count = report.get("snapshot_count", 0)
        blob_count = report.get("blob_count", 0)
        if report.get("ok") is True:
            text = (
                f"Vault verified OK ({snap_count} snapshot(s), {blob_count} blob(s), "
                f"{orphan_count} orphaned blob(s))."
            )
            return _CommandResult(exit_code=0, data=report, text=text)
        summary = f"Vault failed integrity check ({len(error_lines)} issue(s))."
        detail_lines = [summary, *error_lines, f"Orphaned blobs: {orphan_count}"]
        return _CommandResult(
            exit_code=4,
            data=report,
            text="\n".join(detail_lines),
            error_type="IntegrityMismatchError",
            error_message=summary,
        )

    errors = service.verify_snapshot(args.snapshot)
    data: dict[str, object] = {
        "snapshot_id": args.snapshot,
        "valid": not errors,
        "errors": errors,
    }
    if not errors:
        return _CommandResult(
            exit_code=0,
            data=data,
            text=f"Snapshot {args.snapshot} verified OK.",
        )
    summary = (
        f"Snapshot {args.snapshot} failed integrity check "
        f"({len(errors)} issue(s)): {'; '.join(errors)}"
    )
    detail_lines = [summary, *(f"  - {err}" for err in errors)]
    return _CommandResult(
        exit_code=4,
        data=data,
        text="\n".join(detail_lines),
        error_type="IntegrityMismatchError",
        error_message=summary,
    )


def _cmd_import_mcworld(args: argparse.Namespace, service: WorldChestService) -> _CommandResult:
    manifest = service.import_mcworld(
        Path(args.archive),
        world_id=args.world_id,
        note=args.note,
    )
    return _CommandResult(
        exit_code=0,
        data=manifest.to_dict(),
        text=_format_snapshot_summary(manifest, "Imported .mcworld snapshot"),
    )


def _cmd_export_mcworld(args: argparse.Namespace, service: WorldChestService) -> _CommandResult:
    target_version = (
        BedrockVersion.parse(args.target_version) if args.target_version is not None else None
    )
    output = service.export_mcworld(
        args.snapshot,
        args.world_id,
        Path(args.output),
        target_version=target_version,
        allow_version_override=args.allow_downgrade,
    )
    data: dict[str, object] = {
        "snapshot_id": args.snapshot,
        "world_id": args.world_id,
        "output_path": str(output),
    }
    text = f"Exported world '{args.world_id}' from snapshot {args.snapshot} to {output}."
    return _CommandResult(exit_code=0, data=data, text=text)


def _cmd_restore(args: argparse.Namespace, service: WorldChestService) -> _CommandResult:
    target_kind, target_dest = _resolve_source(args)
    target_version = (
        BedrockVersion.parse(args.target_version) if args.target_version is not None else None
    )
    receipt, report = service.restore_snapshot_with_report(
        args.snapshot,
        target_kind=target_kind,
        target_path_or_serial=target_dest,
        world_ids=args.world_ids,
        target_version=target_version,
        allow_version_override=args.allow_downgrade,
    )
    compat_warnings = service.compatibility_warnings(report)
    lines = [
        f"Restore complete: {receipt.receipt_id}",
        f"  Snapshot: {receipt.snapshot_id}",
        f"  Target:   {receipt.target_kind} ({receipt.target_label})",
        f"  Worlds:   {', '.join(receipt.world_ids)}",
    ]
    if receipt.staged_backup_path is not None:
        lines.append(f"  Previous games staged at: {receipt.staged_backup_path}")
    override_used = bool(args.allow_downgrade and not report.compatible)
    if override_used:
        lines.append(
            "  Override: --allow-downgrade used; restored worlds may require a newer "
            "Minecraft version than the target."
        )
    for warning in compat_warnings:
        lines.append(f"  Warning:  {warning}")
    lines.append(
        "Next step: open each world in-game, then run "
        f"'worldchest confirm-load --receipt {receipt.receipt_id} --world-id <id>'."
    )
    payload = receipt.to_dict()
    payload["compatibility_fully_verified"] = report.fully_verified
    payload["compatibility_warnings"] = compat_warnings
    payload["downgrade_override_used"] = override_used
    return _CommandResult(exit_code=0, data=payload, text="\n".join(lines))


def _cmd_receipts(_args: argparse.Namespace, service: WorldChestService) -> _CommandResult:
    receipts = service.list_receipts()
    data: dict[str, object] = {"receipts": [receipt.to_dict() for receipt in receipts]}
    if not receipts:
        return _CommandResult(exit_code=0, data=data, text="No restore receipts found.")
    blocks: list[str] = []
    for receipt in receipts:
        verified = ", ".join(receipt.verified_world_ids) if receipt.verified_world_ids else "none"
        lines = [
            f"Receipt: {receipt.receipt_id}",
            f"  Restored: {receipt.restored_at}",
            f"  Snapshot: {receipt.snapshot_id}",
            f"  Target:   {receipt.target_kind} ({receipt.target_label})",
            f"  Worlds:   {', '.join(receipt.world_ids)}",
            f"  Verified: {verified}",
        ]
        if receipt.staged_backup_path is not None:
            lines.append(f"  Staged:   {receipt.staged_backup_path}")
        blocks.append("\n".join(lines))
    return _CommandResult(exit_code=0, data=data, text="\n\n".join(blocks))


def _cmd_confirm_load(args: argparse.Namespace, service: WorldChestService) -> _CommandResult:
    receipt = service.confirm_in_game_load(args.receipt, args.world_ids)
    text = (
        f"Confirmed in-game load for receipt {receipt.receipt_id}: "
        f"{', '.join(receipt.verified_world_ids)}."
    )
    return _CommandResult(exit_code=0, data=receipt.to_dict(), text=text)


def _format_server_endpoint(server_address: tuple[object, ...]) -> tuple[str, int]:
    raw_host, raw_port = server_address[0], server_address[1]
    host = raw_host.decode("ascii") if isinstance(raw_host, (bytes, bytearray)) else str(raw_host)
    if not isinstance(raw_port, int):
        raise WorldChestError(f"Unexpected server port value: {raw_port!r}")
    prefix = _LOOPBACK_URL_PREFIXES.get(host.strip().lower())
    if prefix is None:
        raise WorldChestError(f"Unexpected non-loopback server host: {host!r}")
    return f"{prefix}:{raw_port}/", raw_port


def _cmd_serve(args: argparse.Namespace, service: WorldChestService) -> _CommandResult:
    from worldchest.web.server import create_server

    server, _csrf_token = create_server(service, host=args.host, port=args.port)
    url, bound_port = _format_server_endpoint(server.server_address)
    payload: dict[str, object] = {"url": url, "host": args.host, "port": bound_port}
    if args.json:
        _write_stdout(
            json.dumps(
                _build_json_envelope(command="serve", ok=True, data=payload),
                indent=2,
            )
        )
    else:
        _write_stdout(
            f"{format_brand_banner()}\n\n"
            f"Parent Companion UI running at: {url}\n"
            "Press Ctrl+C to stop."
        )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return _CommandResult(exit_code=0, data=payload, text=f"Stopped server at {url}.")


_DISPATCH: dict[str, _Handler] = {
    "init": _cmd_init,
    "status": _cmd_status,
    "consent": _cmd_consent,
    "doctor": _cmd_doctor,
    "pair": _cmd_pair,
    "scan": _cmd_scan,
    "audit": _cmd_audit,
    "diff": _cmd_diff,
    "backup": _cmd_backup,
    "snapshots": _cmd_snapshots,
    "verify": _cmd_verify,
    "import-mcworld": _cmd_import_mcworld,
    "export-mcworld": _cmd_export_mcworld,
    "restore": _cmd_restore,
    "rewind": _cmd_restore,
    "receipts": _cmd_receipts,
    "confirm-load": _cmd_confirm_load,
    "serve": _cmd_serve,
}


def _add_source_group(parser: argparse.ArgumentParser, *, target: bool = False) -> None:
    label = "target" if target else "source"
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--folder", help=f"Local com.mojang {label} directory path.")
    group.add_argument("--adb", help=f"Android ADB serial for {label} device.")


def _add_subparser(
    subparsers: _Subparsers,
    name: str,
    help_text: str,
    common: _WorldChestArgumentParser,
    *,
    aliases: Sequence[str] = (),
) -> _WorldChestArgumentParser:
    return subparsers.add_parser(
        name,
        aliases=list(aliases),
        parents=[common],
        help=help_text,
        description=help_text,
        epilog=_CLI_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )


def _register_vault_commands(
    subparsers: _Subparsers,
    common: _WorldChestArgumentParser,
) -> None:
    _add_subparser(subparsers, "init", "Initialize the local parent-owned vault.", common)
    _add_subparser(subparsers, "status", "Show disclosures, consent, and vault metrics.", common)

    consent_parser = _add_subparser(
        subparsers, "consent", "Record or revoke adult parent/guardian consent.", common
    )
    consent_group = consent_parser.add_mutually_exclusive_group(required=True)
    consent_group.add_argument(
        "--adult", action="store_true", help="Confirm you are an adult parent or guardian."
    )
    consent_group.add_argument(
        "--revoke", action="store_true", help="Revoke stored parent/guardian consent."
    )
    consent_parser.add_argument(
        "--guardian", help="Adult parent/guardian label (required with --adult)."
    )

    _add_subparser(subparsers, "snapshots", "List stored snapshots newest-first.", common)
    verify_parser = _add_subparser(
        subparsers,
        "verify",
        "Verify SHA-256, MD5, and size integrity of a snapshot or the whole vault.",
        common,
    )
    verify_group = verify_parser.add_mutually_exclusive_group(required=True)
    verify_group.add_argument("--snapshot", help="Snapshot ID to verify.")
    verify_group.add_argument(
        "--all",
        action="store_true",
        dest="verify_all",
        help="Verify all snapshots, receipts, and sharded blobs across the vault.",
    )
    _add_subparser(subparsers, "receipts", "List restore receipts newest-first.", common)


def _register_adb_commands(
    subparsers: _Subparsers,
    common: _WorldChestArgumentParser,
) -> None:
    doctor_parser = _add_subparser(
        subparsers, "doctor", "Diagnose Android ADB readiness and storage mode.", common
    )
    doctor_parser.add_argument("--serial", help="Optional ADB device serial to inspect.")

    pair_parser = _add_subparser(
        subparsers, "pair", "Pair with Android Wireless Debugging using a 6-digit code.", common
    )
    pair_parser.add_argument("--host", required=True, help="Wireless debugging IP:port.")
    pair_parser.add_argument("--code", required=True, help="6-digit pairing code.")
    pair_parser.add_argument("--connect", help="Optional IP:port to connect after pairing.")


def _register_transfer_commands(
    subparsers: _Subparsers,
    common: _WorldChestArgumentParser,
) -> None:
    scan_parser = _add_subparser(
        subparsers, "scan", "Inspect worlds without writing a snapshot.", common
    )
    _add_source_group(scan_parser)

    audit_parser = _add_subparser(
        subparsers,
        "audit",
        "Run a read-only library readiness, substitute-cap, and version audit.",
        common,
    )
    audit_group = audit_parser.add_mutually_exclusive_group(required=True)
    audit_group.add_argument("--folder", help="Local com.mojang directory path to audit.")
    audit_group.add_argument("--adb", help="Android ADB serial to audit.")
    audit_group.add_argument("--snapshot", help="Stored snapshot ID to audit.")
    audit_parser.add_argument(
        "--target-version",
        help="Optional target Bedrock version for readiness check (e.g., 27.0).",
    )

    diff_parser = _add_subparser(
        subparsers,
        "diff",
        "Compare two snapshots and summarize added, removed, and modified worlds.",
        common,
    )
    diff_parser.add_argument(
        "--from", dest="from_snapshot", required=True, help="Earlier baseline snapshot ID."
    )
    diff_parser.add_argument(
        "--to", dest="to_snapshot", required=True, help="Later target snapshot ID."
    )

    backup_parser = _add_subparser(
        subparsers, "backup", "Create a deduplicated backup snapshot.", common
    )
    _add_source_group(backup_parser)
    backup_parser.add_argument("--note", default="", help="Optional snapshot note.")
    backup_parser.add_argument(
        "--include-media", action="store_true", help="Include screenshots and custom skins."
    )
    backup_parser.add_argument(
        "--source-version", help="Optional Bedrock version for --folder backups (e.g., 26.70)."
    )
    backup_parser.add_argument(
        "--world-id",
        action="append",
        dest="world_ids",
        help="Limit backup to specific world ID(s) (repeatable).",
    )

    import_parser = _add_subparser(
        subparsers, "import-mcworld", "Import a .mcworld archive into a new snapshot.", common
    )
    import_parser.add_argument("archive", help="Path to the .mcworld archive file.")
    import_parser.add_argument("--world-id", help="Optional target world directory ID.")
    import_parser.add_argument("--note", default="", help="Optional snapshot note.")

    export_parser = _add_subparser(
        subparsers, "export-mcworld", "Export a single world from a snapshot to .mcworld.", common
    )
    export_parser.add_argument("--snapshot", required=True, help="Source snapshot ID.")
    export_parser.add_argument("--world-id", required=True, help="World directory ID to export.")
    export_parser.add_argument("--output", required=True, help="Destination .mcworld file path.")
    export_parser.add_argument(
        "--target-version",
        help="Optional target Bedrock version for pre-export downgrade protection.",
    )
    export_parser.add_argument(
        "--allow-downgrade",
        action="store_true",
        help="Allow exporting a world newer than --target-version.",
    )

    restore_parser = _add_subparser(
        subparsers,
        "restore",
        "Restore or rewind worlds non-destructively from a snapshot.",
        common,
        aliases=("rewind",),
    )
    restore_parser.add_argument("--snapshot", required=True, help="Snapshot ID to restore.")
    _add_source_group(restore_parser, target=True)
    restore_parser.add_argument(
        "--world-id",
        action="append",
        dest="world_ids",
        help="Limit restore to specific world ID(s) (repeatable).",
    )
    restore_parser.add_argument(
        "--target-version", help="Optional target Bedrock version override for checks."
    )
    restore_parser.add_argument(
        "--allow-downgrade",
        action="store_true",
        help="Allow restoring worlds newer than the target game version.",
    )

    confirm_parser = _add_subparser(
        subparsers, "confirm-load", "Confirm restored worlds opened cleanly in-game.", common
    )
    confirm_parser.add_argument("--receipt", required=True, help="Restore receipt ID.")
    confirm_parser.add_argument(
        "--world-id",
        action="append",
        dest="world_ids",
        required=True,
        help="Verified world ID that opened in-game (repeatable).",
    )


def _register_server_command(
    subparsers: _Subparsers,
    common: _WorldChestArgumentParser,
) -> None:
    serve_parser = _add_subparser(
        subparsers, "serve", "Run the localhost Parent Companion Web UI.", common
    )
    serve_parser.add_argument(
        "--host",
        default=DEFAULT_SERVE_HOST,
        help=f"Loopback host to bind (default: {DEFAULT_SERVE_HOST}).",
    )
    serve_parser.add_argument(
        "--port",
        type=int,
        default=DEFAULT_SERVE_PORT,
        help=f"Port to bind (default: {DEFAULT_SERVE_PORT}).",
    )


def _build_parser() -> argparse.ArgumentParser:
    env_vault = os.environ.get("WORLDCHEST_VAULT", "").strip()
    default_vault = env_vault or DEFAULT_VAULT_DIR
    parser = _WorldChestArgumentParser(
        prog="worldchest",
        description=f"{BRAND_NAME} — {SECONDARY_TAGLINE}",
        epilog=_CLI_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--vault",
        default=default_vault,
        help=f"Local vault directory (default: WORLDCHEST_VAULT or {DEFAULT_VAULT_DIR}).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        default=False,
        help="Emit machine-readable JSON output envelope.",
    )

    common = _WorldChestArgumentParser(add_help=False)
    common.add_argument("--vault", default=argparse.SUPPRESS, help=argparse.SUPPRESS)
    common.add_argument(
        "--json", action="store_true", default=argparse.SUPPRESS, help=argparse.SUPPRESS
    )

    subparsers = parser.add_subparsers(
        dest="command", required=True, parser_class=_WorldChestArgumentParser
    )
    _register_vault_commands(subparsers, common)
    _register_adb_commands(subparsers, common)
    _register_transfer_commands(subparsers, common)
    _register_server_command(subparsers, common)
    return parser


def _emit_error(command: str, use_json: bool, exc: Exception, exit_code: int) -> None:
    message = str(exc)
    if use_json:
        envelope = _build_json_envelope(
            command=command,
            ok=False,
            error={"type": type(exc).__name__, "message": message, "exit_code": exit_code},
        )
        _write_stdout(json.dumps(envelope, indent=2))
    else:
        _write_stderr(f"Error: {message}\n{OFFICIAL_DISCLAIMER}")


def _emit_result(command: str, use_json: bool, result: _CommandResult) -> int:
    if command == "serve":
        return result.exit_code
    if use_json:
        ok = result.exit_code == 0
        error: dict[str, object] | None = None
        if not ok:
            error = {
                "type": result.error_type or "WorldChestError",
                "message": result.error_message or result.text,
                "exit_code": result.exit_code,
            }
        envelope = _build_json_envelope(command=command, ok=ok, data=result.data, error=error)
        _write_stdout(json.dumps(envelope, indent=2))
    elif result.exit_code == 0:
        output = (
            result.text
            if OFFICIAL_DISCLAIMER in result.text
            else f"{result.text}\n{OFFICIAL_DISCLAIMER}"
        )
        _write_stdout(output)
    else:
        output = (
            result.text
            if OFFICIAL_DISCLAIMER in result.text
            else f"{result.text}\n{OFFICIAL_DISCLAIMER}"
        )
        _write_stderr(f"Error: {output}")
    return result.exit_code


def main(argv: Sequence[str] | None = None, *, adb_runner: AdbRunner | None = None) -> int:
    """Run the WorldChest CLI and return a process exit code."""
    parser = _build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        if exc.code is None:
            return 0
        return exc.code if isinstance(exc.code, int) else 1

    command: str = args.command
    use_json: bool = bool(args.json)
    try:
        vault_raw = str(args.vault).strip()
        if not vault_raw:
            raise ValueError("Vault directory path must not be empty")
        service = _build_service(Path(vault_raw), adb_runner)
        handler = _DISPATCH[command]
        result = handler(args, service)
    except (WorldChestError, ValueError, OSError) as exc:
        exit_code = _exit_code_for_error(exc)
        _emit_error(command, use_json, exc, exit_code)
        return exit_code

    return _emit_result(command, use_json, result)
