# Changelog

All notable changes to **WorldChest** (backup, restore, and version history for
Minecraft Bedrock worlds) are documented in this file.

> NOT AN OFFICIAL MINECRAFT PRODUCT. NOT APPROVED BY OR ASSOCIATED WITH MOJANG OR MICROSOFT.

Published by **CombSmith LLC** | Support: `support@combsmith.com` |
Site: https://worldchest.combsmith.com/

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.2.0] - 2026-12-26

Local-first hardening, vault integrity auditing, migration readiness audit, and
snapshot diff. Zero cloud storage, zero telemetry, zero billing, zero third-party
runtime dependencies (`dependencies = []`), and no `CL-13` commercial gate lifted.

### Added
- **Library Readiness & Bedrock `27.0` Version Audit (`FR-17`, PR #73):**
  - Pure domain `audit_world_library()` / `LibraryAuditReport` (`src/worldchest/domain/audit.py`).
  - CLI `worldchest audit (--folder | --adb | --snapshot) [--target-version <ver>]`.
  - REST `POST /api/audit` (accepts canonical `source_path_or_serial_or_id` and alias `source_path_or_serial`) and accessible Parent Web Companion UI audit form.
  - Reports `<4_gb`/`4_to_10_gb`/`10_to_25_gb`/`gt_25_gb` size bucket, Android `25 MB` Auto Backup / Realms `3-slot` / `4 GB` cloud-cap flags, version distributions, experimental world IDs, compatibility status (marking unreadable worlds unverified), and 6-flag clutter findings.
- **Snapshot Comparison / Rewind Diff (`FR-18`, PR #73):**
  - Pure domain `diff_snapshots()` / `SnapshotDiffReport` (`src/worldchest/domain/diff.py`).
  - CLI `worldchest diff --from <snapshot-a> --to <snapshot-b>`.
  - REST `GET /api/snapshots/diff?from=<id>&to=<id>` and Parent Web Companion UI compare form.
  - Surfaces added, removed, modified, and unchanged worlds with byte/file/LDB deltas, hash-changed file counts, title renames, and `MinimumCompatibleClientVersion` shifts.
- **Whole-Vault Verification, Selective Backup, Export Guard & Diagnostics (`Epic 7`, PR #72, closes #69):**
  - POSIX `dir_fd` + `O_NOFOLLOW` + `O_CLOEXEC` vault anchoring with cross-platform `Path` fallback (`src/worldchest/vault/_dirfd.py`), including `read_bounded_regular_file_at` and `stat_regular_file_size_at`.
  - Whole-vault integrity audit (`worldchest verify --all`, `POST /api/vault/verify`, UI `Verify Entire Vault` button).
  - Path-backed streaming backup (`create_snapshot_from_paths`), zero-write dedup fast path, selective `world_ids` (`--world-id`), and `skipped_by_category` telemetry.
  - `DeviceDiagnosis.data_extraction_rules` parsing from Android `dumpsys package`.
  - Optional pre-export downgrade guard on `export-mcworld --target-version` / `--allow-downgrade` (and REST `GET /api/snapshots/{id}/worlds/{world_id}/mcworld`).
  - Full 6-flag clutter analysis (`default_name`, `blank_name`, `duplicate_name`, `missing_level_dat`, `corrupt_level_dat`, `tiny_save`) plus blank-title & corrupt-`level.dat` snapshot parity.
- **Release Metadata Tests:** `tests/unit/test_release_metadata.py`.

### Security & Reliability
- Re-entrant `.vault.lock` (`threading.RLock` + POSIX `fcntl.flock`) serializing consent and receipt mutations.
- Consent-revocation read gating on initialized vaults (`403` / exit `2`) while keeping `storage_summary()` aggregate-only and clearing/hiding protected Web UI sections on revoke.
- Single-manifest binding between integrity verification and restore materialization, plus `_consent_verified=True` post-mutation receipt durability.
- Fail-loud `IntegrityMismatchError` / `UnsafeArchiveError` on missing, truncated, oversized, symlinked, or non-regular snapshot metadata blobs during audits.
- Non-color `[OK]` / `[!]` / `[X]` indicators on audit cap and compatibility badges (WCAG 2.1 AA SC 1.4.1 / `NFR-06`).

## [0.1.0] - 2026-12-26

Initial local-first, parent-owned-storage functional MVP (`Epics 1`–`6`, PRs `#65`–`#71`).

### Added
- Brand compliance constants and Minecraft Usage Guidelines disclosures (`src/worldchest/brand.py`).
- Local vault initialization and adult parent/guardian consent gate (`src/worldchest/vault/consent.py`).
- Pure-Python Bedrock little-endian `level.dat` NBT parser, Include/Skip filter, `"My World"` clutter detection, and `MinimumCompatibleClientVersion` compatibility guard (`src/worldchest/domain/`).
- Content-addressed SHA-256/MD5 deduplicating vault store and atomic restore receipts with Criterion `(c)` in-game load confirmation (`src/worldchest/vault/store.py`).
- Hardened `.mcworld` ZIP import/export, local/iOS `Files` folder adapter, and Android 14/15 `fuse-bpf`-safe `ADB` adapter (`src/worldchest/adapters/`).
- Application orchestration service, zero-dependency CLI (`worldchest`), and loopback-only CSRF-protected Parent Web Companion UI (`127.0.0.1`).
