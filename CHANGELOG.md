# Changelog

All notable changes to **WorldChest** (backup, restore, and version history for
Minecraft Bedrock worlds) are documented in this file.

> NOT AN OFFICIAL MINECRAFT PRODUCT. NOT APPROVED BY OR ASSOCIATED WITH MOJANG OR MICROSOFT.

Published by **CombSmith LLC** | Support: `support@combsmith.com` |
Site: https://worldchest.combsmith.com/

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.4.0] - 2026-12-31

Easier setup, world pictures, and safer restores in the Android app. This is a test
build: read **Known limits** before restoring worlds on Android.

### Added
- **World pictures:** the Android app lists scanned worlds with their Minecraft picture, name, last-played date and size, and shows the same when choosing a world to export.
- **Launch Minecraft:** a button opens the game, for checking worlds after a restore.

### Changed
- **Direct route to Wireless debugging:** the setup button opens the Wireless debugging page itself. If Developer options are off, it explains how to turn them on for that phone and opens About phone. It also posts the pairing notification, and explains when notifications are turned off.
- **Simpler Android pairing:** the 6-digit code is enough, because the pairing port is found automatically. A failed attempt now says why and can be retried from the same notification. After pairing, the app connects by itself and hides the pairing fields behind **Pairing options**.

### Fixed
- **Saved consent stays visible:** reopening the Android app shows the saved parent consent in Step 1 instead of an empty form.
- **Interrupted Android restores:** if the connection drops or the app closes during a restore, WorldChest finds out how it ended at the next connection. It records a restore that finished, and offers to put the previous worlds back if it stopped partway. Until then it won't back up, restore again or open Minecraft.
- **Lost connections during a restore:** the message says contact was lost and what is known about the worlds, whichever step it happened in.
- **Failed Android restores:** the previous worlds can no longer end up inside the new `games` folder when Minecraft recreates it during a rollback.
- **Stalled ADB reads:** a timeout is always reported as one, even while the stream is still closing.

### Known limits
Found while testing this version's Android app on a Samsung S22 (Android 16):
- **A restore also removes resource packs, settings and screenshots from the game.** They are kept with the previous worlds in a `games_pre_worldchest_*` folder, which the phone's own file app may not open.
- **A backup skips a world folder that has no `level.dat`** and still reports "Backup complete".
- **Restore offers only the newest readable backup.** If a world is lost and a backup runs afterwards, Restore can't bring that world back; Export can still reach older backups, one world at a time.
- **"Keep current worlds" after an interrupted restore can leave an incomplete set of worlds.** "Put previous worlds back" is the safe choice.
- **A backup in a folder on the same phone is lost if the phone is lost or broken.** Copy the backup folder to a computer or another device.

## [0.3.0] - 2026-12-27

On-device Android companion app (`android/`, pure Java 17 + Groovy Gradle `9.9.4`,
zero Kotlin/`.kts`, zero external Shizuku APK), user-selected SAF cloud/local vault
storage with recoverable commit protocol, and live Android 16 hardware validation.
Python core remains zero-dependency (`dependencies = []`) with no CombSmith cloud
custody (`CL-13`).

### Added
- **Pure Java 17 Android App (`android/`, `Epic 9`, `FR-19`..`FR-22`, `ADR-008`):**
  - `com.combsmith.worldchest` (`minSdk 30`, `targetSdk 36`, `compileSdk 36`, AGP `9.5.3`) with `<queries>` visibility for `com.mojang.minecraftpe`, `POST_NOTIFICATIONS` runtime handling with in-app fallback, and `FileProvider` `.mcworld` export (`content://com.combsmith.worldchest.fileprovider/exports/...`).
  - Domain parity (`BrandCompliance`, `WorldFileFilter`, `BedrockNbtParser`, `CompatibilityChecker`): `ADR-003` include/skip filter, bounded LE NBT tags `0..12`, 6-flag clutter analysis, and downgrade guard.
  - Pluggable `StorageTarget` (`FileStorageTarget`, `SafTreeStorageTarget`, `AndroidSafDocumentNodeOps`) and `VaultEngine` emitting Python-compatible `v1` schemas (`vault.json`, `blobs/<2>/<sha256>`, `snapshots/<id>.json`, `receipts/<id>.json`).
  - Embedded `com.github.MuntashirAkon:libadb-android:3.1.1` (elected under `Apache-2.0`; transitive `LGPL-3.0` `spake2-android:2.2.1` tracked under `#57` for Play Store compliance) with BouncyCastle RSA-2048 X.509 cert generation, `PairingNotificationReceiver` inline `RemoteInput`, `AdbScripts`, and `fuse-bpf` `games_pre_worldchest_<ts>` restore.
  - Dependency verification checksums committed in `android/gradle/verification-metadata.xml` with JitPack scoped strictly to `com.github.MuntashirAkon.*`.
  - CI integration in `.github/workflows/ci.yml` (`gradle -p android test lintDebug assembleDebug`) and `android/**` excluded from Python-only `sonar-project.properties`.
- **Live Android 16 Hardware Validation:**
  - Verified on-device inline `RemoteInput` loopback Wireless Debugging pairing, `Doctor` (`EXTERNAL`, 3 worlds), backup to a user-selected SAF folder, Python `worldchest verify --all` (`ok: true`, 21 blobs, 0 errors) and `audit --snapshot` (3 worlds, 0 unreadable), on-device `fuse-bpf` restore, playable in-game world load, and Criterion `(c)` receipt confirmation updated via `.next`/`.bak` recovery journals.

### Fixed
- **Consistent Android backups:** Back Up Worlds asks the parent to Save & Quit, closes Minecraft, waits for its process to exit, and discards the copy if the game was reopened meanwhile.
- **No silent restore fallback:** unreadable snapshot manifests are named, and restoring an older readable backup needs explicit confirmation. Java `listSnapshots()` now fails on unreadable manifests, matching Python.
- **Restore asks first and rolls back:** Restore Latest Snapshot always asks before replacing worlds. If a restore fails, the original library is moved back and the partial copy is set aside.
- **Desktop restore to Android rolls back too (#77):** if extracting or the device-side checks fail, the script tries to move the previous library back and keeps the partial copy as `games_failed_worldchest_<tag>`; if the move back fails, the error names where the previous worlds are. The final world-listing check runs after the script and does not roll back. The script finishes and removes its archive even when the ADB connection drops.
- **Withdrawn consent stays withdrawn:** recovering `vault.json` from a `.next`/`.bak` journal clears consent, so the parent must consent again.
- **`.mcworld` export selection:** the parent picks the snapshot and world (`FR-22`) instead of always exporting the first world of the newest snapshot.
- **Bounded ADB reads:** `IdleTimeoutInputStream` closes a stalled `AdbStream`, so a truncated transfer fails instead of waiting forever.
- **SAF name check:** `SafDocumentNameGuard` now reports when a provider-renamed duplicate could not be removed.
- **Framed `AdbStream` Reads (`libadb-android:3.1.1` `mPendingClose` deadlock):** Added `WC_TAR_LEN:<bytes>` length-prefixed tar pull (`AdbScripts.buildFramedPullTarCommand` / `readFramedTarBytes`) and marker-terminated reads for `runShell` and `pushBytes` so `WorldChestAdbManager` never calls `read()` past EOF on multi-packet streams.

### Security & Reliability
- The ADB private key and app settings are excluded from cloud backup and device-to-device transfer (`data_extraction_rules.xml`).
- Temporary world copies left by a crash or dropped connection are removed: from the app cache at the next start, and from the device's temporary folder when the restore script ends or, after an hour, at the next connection.
- Recoverable commit protocol on `SafTreeStorageTarget` (`<name>.next` verified write -> `<name>.bak` of last valid primary -> primary `"wt"` rewrite -> read-back verify; automatic recovery and repair on read without silent reinitialization).
- Per-directory SAF child-URI caching avoiding $O(N^2)$ `findFile()` scans and duplicate `"vault (1).json"` suffixes.
- Edge-to-edge inset handling (`android:fitsSystemWindows="true"`) on `targetSdk 36`.
- Dual-checkbox parent consent (`18+` and local-only zero-custody acknowledgement) required before vault access.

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
