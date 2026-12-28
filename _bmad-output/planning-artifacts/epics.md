---
artifact: epics
project: worldchest
version: 0.3.0
status: done
last_updated: 2026-12-27
---

# Epics & Implementation Stories — WorldChest (v0.1.0 baseline → v0.2.0 hardening → v0.3.0 Android companion)

> NOT AN OFFICIAL MINECRAFT PRODUCT. NOT APPROVED BY OR ASSOCIATED WITH MOJANG OR MICROSOFT.

**Secondary title:** WorldChest — backup, restore, and version history for Minecraft Bedrock worlds
**Publisher:** CombSmith LLC · **Direct contact:** `support@combsmith.com` · **Canonical URL:** `https://worldchest.combsmith.com/`

---

## Epic & Story Overview

9 Epics · 27 Stories (`1.1`–`6.2` shipped in `v0.1.0`; `7.1`–`8.3` `done` in `v0.2.0`; `9.1`–`9.4` `done` for `v0.3.0`) traced to `FR-01`..`FR-22` and `NFR-01`..`NFR-10`. Every story requires TDD (failing test first); Python stories (`1.1`–`8.3`) require zero runtime third-party dependencies (`src/worldchest/`), and Android stories (`9.1`–`9.4`) follow `ADR-008` licensing rules. `v0.2.0` adds zero cloud/telemetry/billing code, and `v0.3.0` keeps zero CombSmith cloud custody and lifts no `CL-13` commercial gate.

| Epic | Story | Title | FR(s) | NFR(s) | ADR(s) | Target Module(s) |
|---|---|---|---|---|---|---|
| 1 | `1.1` | Brand Compliance & Usage Guidelines Module | `FR-01` | `NFR-01`, `NFR-06`, `NFR-08` | `ADR-006`, `ADR-007` | `src/worldchest/brand.py` |
| 1 | `1.2` | Local Vault Init & Adult Guardian Consent Gate | `FR-02`, `FR-03` | `NFR-02`, `NFR-03`, `NFR-09` | `ADR-001` | `src/worldchest/vault/consent.py` |
| 1 | `1.3` | Core Domain Models & Immutable Contracts | `FR-03` | `NFR-01`, `NFR-08`, `NFR-10` | `ADR-006` | `src/worldchest/domain/models.py` |
| 2 | `2.1` | Pure-Python Bedrock LE `level.dat` NBT Parser | `FR-04` | `NFR-01`, `NFR-04`, `NFR-09` | `ADR-004` | `src/worldchest/domain/nbt.py` |
| 2 | `2.2` | Codified User-Content-Only Include/Skip Filter | `FR-05` | `NFR-01`, `NFR-04`, `NFR-09` | `ADR-003` | `src/worldchest/domain/filter.py` |
| 2 | `2.3` | `"My World"` Clutter Review & Compatibility Guard | `FR-13`, `FR-14` | `NFR-01`, `NFR-04`, `NFR-10` | `ADR-004` | `src/worldchest/domain/compatibility.py` |
| 3 | `3.1` | Content-Addressed SHA-256 Blob Vault Store | `FR-06` | `NFR-02`, `NFR-03`, `NFR-04`, `NFR-09` | `ADR-001`, `ADR-002` | `src/worldchest/vault/store.py` |
| 3 | `3.2` | Dual-Hash Snapshot Manifests & Dedup Telemetry | `FR-07` | `NFR-02`, `NFR-03`, `NFR-04`, `NFR-09` | `ADR-002` | `src/worldchest/vault/store.py` |
| 3 | `3.3` | Snapshot & Blob Integrity Verification | `FR-08` | `NFR-03`, `NFR-04`, `NFR-09` | `ADR-002` | `src/worldchest/vault/store.py` |
| 4 | `4.1` | Hardened `.mcworld` ZIP Import/Export Adapter | `FR-09` | `NFR-04`, `NFR-09` | `ADR-003`, `ADR-005` | `src/worldchest/adapters/mcworld.py` |
| 4 | `4.2` | Local / iOS `Files` Directory Adapter | `FR-10` | `NFR-03`, `NFR-04`, `NFR-09` | `ADR-003`, `ADR-005` | `src/worldchest/adapters/filesystem.py` |
| 4 | `4.3` | Android `ADB` Diagnostics & Wireless Pairing | `FR-11` | `NFR-01`, `NFR-04`, `NFR-09`, `NFR-10` | `ADR-005` | `src/worldchest/adapters/adb.py` |
| 4 | `4.4` | Android 14/15 `fuse-bpf` Safe Backup & Restore | `FR-12` | `NFR-03`, `NFR-04`, `NFR-09` | `ADR-003`, `ADR-005` | `src/worldchest/adapters/adb.py` |
| 5 | `5.1` | Service Orchestration, Rewind & Criterion `(c)` Receipts | `FR-13`, `FR-14`, `FR-15` | `NFR-01`, `NFR-02`, `NFR-03`, `NFR-10` | `ADR-001`..`ADR-006` | `src/worldchest/app/service.py` |
| 6 | `6.1` | Parent-Facing CLI & E2E Tests | `FR-03`, `FR-16` | `NFR-01`, `NFR-06`, `NFR-07`, `NFR-08`, `NFR-09`, `NFR-10` | `ADR-006` | `src/worldchest/cli.py`, `src/worldchest/__main__.py` |
| 6 | `6.2` | Localhost Hardened Web Companion UI/API & E2E Tests | `FR-16` | `NFR-05`, `NFR-06`, `NFR-07`, `NFR-08`, `NFR-09`, `NFR-10` | `ADR-007` | `src/worldchest/web/server.py`, `src/worldchest/web/ui.py` |
| 7 | `7.1` | Vault Locking, Consent-Revocation Read Gating & Durability | `FR-02` | `NFR-02`, `NFR-03`, `NFR-04`, `NFR-09` | `ADR-001` | `src/worldchest/vault/consent.py`, `src/worldchest/vault/store.py`, `src/worldchest/app/service.py`, `src/worldchest/web/server.py`, `src/worldchest/web/ui.py` |
| 7 | `7.2` | POSIX `dir_fd` + `O_NOFOLLOW` Anchoring & Single-Manifest Binding | `FR-06`, `FR-08` | `NFR-03`, `NFR-04`, `NFR-09` | `ADR-002` | `src/worldchest/vault/_dirfd.py`, `src/worldchest/vault/store.py`, `src/worldchest/app/service.py` |
| 7 | `7.3` | Streaming Multi-GB Backup, Selective `world_ids` & Skip Telemetry | `FR-05`, `FR-07` | `NFR-01`, `NFR-03`, `NFR-09` | `ADR-002`, `ADR-005` | `src/worldchest/adapters/filesystem.py`, `src/worldchest/vault/store.py`, `src/worldchest/app/service.py`, `src/worldchest/cli.py`, `src/worldchest/web/ui.py` |
| 7 | `7.4` | Whole-Vault Audit, `dataExtractionRules`, Export Guard & 6-Flag Clutter | `FR-08`, `FR-11`, `FR-13`, `FR-14` | `NFR-03`, `NFR-04`, `NFR-09`, `NFR-10` | `ADR-002`, `ADR-004`, `ADR-005` | `src/worldchest/vault/store.py`, `src/worldchest/adapters/adb.py`, `src/worldchest/domain/compatibility.py`, `src/worldchest/app/service.py`, `src/worldchest/cli.py`, `src/worldchest/web/server.py`, `src/worldchest/web/ui.py` |
| 8 | `8.1` | Read-Only Library Readiness & Bedrock `27.0` Version Audit | `FR-17` | `NFR-01`, `NFR-02`, `NFR-06`, `NFR-09`, `NFR-10` | `ADR-004` | `src/worldchest/domain/audit.py`, `src/worldchest/app/service.py`, `src/worldchest/cli.py`, `src/worldchest/web/` |
| 8 | `8.2` | Read-Only Snapshot Comparison / Rewind Diff | `FR-18` | `NFR-01`, `NFR-02`, `NFR-06`, `NFR-09`, `NFR-10` | `ADR-004` | `src/worldchest/domain/diff.py`, `src/worldchest/app/service.py`, `src/worldchest/cli.py`, `src/worldchest/web/` |
| 8 | `8.3` | `v0.2.0` Local-First Hardening Release Verification | `FR-01`..`FR-18` | `NFR-01`..`NFR-10` | `ADR-001`..`ADR-007` | Full package, tests & BMAD status reconciliation |
| 9 | `9.1` | Android Domain Parity (Brand, Filter, NBT, Clutter & Compat) | `FR-21` | `NFR-04`, `NFR-08`, `NFR-09` | `ADR-003`, `ADR-004`, `ADR-008` | `android/.../domain/` |
| 9 | `9.2` | Pluggable User-Selected `StorageTarget` & `v1` Vault Engine | `FR-20`, `FR-21` | `NFR-02`, `NFR-03`, `NFR-04`, `NFR-09` | `ADR-001`, `ADR-002`, `ADR-008` | `android/.../vault/` |
| 9 | `9.3` | Embedded `libadb-android` Pairing, Doctor & `fuse-bpf` Restore | `FR-19` | `NFR-03`, `NFR-04`, `NFR-09`, `NFR-10` | `ADR-005`, `ADR-008` | `android/.../adb/` |
| 9 | `9.4` | Parent UI, `FileProvider` `.mcworld` Export, CI & `v0.3.0` Release | `FR-22` | `NFR-06`, `NFR-07`, `NFR-08` | `ADR-008` | `android/.../ui/MainActivity.java`, `.github/workflows/ci.yml`, `sonar-project.properties` |

---

## Epic 1: Brand Compliance, Consent & Core Domain Contracts

### Story 1.1: Brand Compliance & Usage Guidelines Module (`FR-01`)

As a publisher (`CombSmith LLC`), I want canonical brand constants, secondary-title formatting, publisher identity, direct support contact, and the verbatim Mojang disclaimer centralized in one module so every CLI and web surface stays compliant with the Minecraft Usage Guidelines.

**Technical Notes:** `src/worldchest/brand.py`, `src/worldchest/__init__.py`.

**Acceptance Criteria:**
- **Given** `worldchest.brand` is imported, **When** inspecting constants, **Then** `BRAND_NAME == "WorldChest"`, `SECONDARY_TITLE` contains `"Minecraft Bedrock worlds"` only as a secondary descriptor (never prefixed with `"Minecraft"`), `PUBLISHER == "CombSmith LLC"`, `SUPPORT_EMAIL == "support@combsmith.com"`, `CANONICAL_URL == "https://worldchest.combsmith.com/"`, and `OFFICIAL_DISCLAIMER == "NOT AN OFFICIAL MINECRAFT PRODUCT. NOT APPROVED BY OR ASSOCIATED WITH MOJANG OR MICROSOFT."`.
- **Given** a helper `format_compliance_banner()` is called, **When** rendered to plain text, **Then** the output includes `OFFICIAL_DISCLAIMER`, `PUBLISHER`, and `SUPPORT_EMAIL` with no chat/forum-only contact links.
- **Given** package name and brand constants are checked by unit tests, **When** validating naming rules, **Then** `"minecraft"` does not appear in `BRAND_NAME`, Python package name, or domain hostname.

**Verification:** `tests/unit/test_brand_and_models.py`.

### Story 1.2: Local Vault Init & Adult Guardian Consent Gate (`FR-02`, `FR-03`)

As a parent/guardian, I want WorldChest to initialize a self-contained local vault directory safely and require an explicit, revocable adult consent record before scanning, backing up, importing, exporting, or restoring worlds — storing zero child PII and documenting OS/`rclone` encryption — so minors' data stays protected under COPPA/GDPR-K/TX SB 2420/CA AB 1043 guardrails.

**Technical Notes:** `src/worldchest/vault/consent.py`, schema `vault.v1.json`.

**Acceptance Criteria:**
- **Given** a fresh vault directory, **When** calling `initialize()`, **Then** `blobs/`, `snapshots/`, `receipts/`, and `vault.json` (matching `vault.v1.json` with `consent: null`, `brand`, `publisher`, `support_email`, `disclaimer`, and `created_at`) are created atomically; calling `initialize()` again preserves existing metadata and consent without destructive reset.
- **Given** a fresh vault directory without `vault.json`, **When** checking consent status, **Then** `get_consent()` returns `None` and `require_consent()` raises a domain `ConsentRequiredError`.
- **Given** a caller submits `guardian_confirmed_adult=True` and a non-empty `guardian_label`, **When** calling `record_consent(...)`, **Then** `vault.json` is written atomically (temp file + `os.replace`) matching `vault.v1.json` with UTC ISO-8601 `consented_at`, `policy_version`, and zero child-identifier fields.
- **Given** `guardian_confirmed_adult=False` or a blank `guardian_label`, **When** calling `record_consent(...)`, **Then** `ConsentRequiredError` is raised and `vault.json` is unchanged.
- **Given** active consent exists, **When** calling `revoke_consent()`, **Then** `consent` is set back to `null` atomically and subsequent `require_consent()` calls raise `ConsentRequiredError` while snapshots remain intact.

**Verification:** `tests/unit/test_consent.py`.

### Story 1.3: Core Domain Models & Immutable Contracts (`FR-03`)

As a developer, I want strict zero-dependency dataclasses, enums, and exception types in `domain/models.py` so `vault/`, `adapters/`, `app/`, and `web/` communicate through explicit, validated contracts.

**Technical Notes:** `src/worldchest/domain/models.py`, `src/worldchest/domain/__init__.py`.

**Acceptance Criteria:**
- **Given** domain models are imported, **When** inspecting dependencies, **Then** only Python 3.12 stdlib modules are imported (zero imports from `vault`, `adapters`, `app`, `web`, or third-party packages).
- **Given** immutable dataclasses (`BedrockVersion`, `ParentConsentRecord`, `WorldMetadata`, `SnapshotFileEntry`, `SnapshotManifest`, `RestoreReceipt`, `DeviceDiagnosis`) and enums (`StorageLocation`, `GameMode`) are constructed, **When** serialized to/from JSON dictionaries, **Then** every enum value and field name matches `architecture.md` §5 JSON schemas exactly.
- **Given** invalid vault/archive/version inputs, **When** validated, **Then** typed domain exceptions (`WorldChestError`, `ConsentRequiredError`, `VersionIncompatibleError`, `IntegrityMismatchError`, `UnsafeArchiveError`, `DeviceAccessError`, `SnapshotNotFoundError`) are raised.

**Verification:** `tests/unit/test_brand_and_models.py`.

---

## Epic 2: Bedrock Binary NBT, Filter & Compatibility Engine

### Story 2.1: Pure-Python Bedrock LE `level.dat` NBT Parser (`FR-04`)

As a parent, I want WorldChest to parse Bedrock's binary little-endian `level.dat` safely in pure Python so it displays accurate world names and detects version compatibility without native binaries or crashing on corrupt files.

**Technical Notes:** `src/worldchest/domain/nbt.py`.

**Acceptance Criteria:**
- **Given** valid Bedrock little-endian `level.dat` bytes with an 8-byte `<II` header `(storage_version, payload_length)` containing `TAG_End (0)` through `TAG_Long_Array (12)` and optional `experiments` compound, **When** parsing metadata, **Then** all tag types decode accurately and metadata extracts `level_name` (cross-checked against sibling `levelname.txt` with safe fallback), `min_compatible_version`, `last_opened_version`, `last_played_epoch`, `game_mode`, and `has_experimental_flags`.
- **Given** truncated bytes (`< 8` bytes), mismatched `payload_length > len(data) - 8`, unknown tag IDs (`> 12`), or invalid UTF-8 strings, **When** calling `parse_level_dat(data)`, **Then** a typed `NBTParseError` is raised without unhandled `struct.error` or buffer overrun.
- **Given** deeply nested `TAG_Compound`/`TAG_List` exceeding `MAX_DEPTH=64` or payloads exceeding `MAX_PAYLOAD_BYTES` (16 MiB) / collection caps, **When** parsing, **Then** `NBTParseError` is raised promptly without `RecursionError` or unbounded memory allocation.

**Verification:** `tests/unit/test_nbt.py`.

### Story 2.2: Codified User-Content-Only Include/Skip Filter (`FR-05`)

As a parent and legal stakeholder, I want one deterministic filter module excluding POC crash files and proprietary Mojang/Marketplace assets so backups load without crashing and never redistribute copyrighted add-ons.

**Technical Notes:** `src/worldchest/domain/filter.py`.

**Acceptance Criteria:**
- **Given** paths matching `ud*.dat` (case-insensitive basename), `minecraftpe/...`, `archive.zip`, or `db/LOCK`, **When** classified by `filter.py`, **Then** decision is excluded with category `crash_account_file`, `crash_settings_dir`, `excluded_archive`, or `excluded_lock_file`.
- **Given** paths inside `resource_packs/`, `behavior_packs/`, `skin_packs/`, `world_templates/`, `premium_cache/`, `persona/`, `treatments/`, or matching `*.ent`, **When** classified, **Then** decision is excluded with category `excluded_mojang_asset` or `excluded_entitlement` regardless of `include_media` flags.
- **Given** paths inside `Screenshots/` or `custom_skins/`, **When** `include_media` is `False` (default), **Then** decision is excluded with its media category; **When** `include_media` is `True`, **Then** decision is included.
- **Given** user world files (`level.dat`, `level.dat_old`, `levelname.txt`, `world_icon.jpeg`, `db/000005.ldb`, `db/CURRENT`, `db/MANIFEST-000001`), **When** classified, **Then** decision is `include`.
- **Given** traversal/unsafe paths (`../secret`, `/abs/path`, `C:\win\file`, NUL byte, empty), **When** classified, **Then** `UnsafePathError` is raised.

**Verification:** `tests/unit/test_filter.py`.

### Story 2.3: `"My World"` Clutter Review & Compatibility Guard (`FR-13`, `FR-14`)

As a parent migrating 200+ worlds, I want WorldChest to flag `"My World"` clutter and block unsafe downgrades (such as Bedrock `27.0` → `26.70`) so I can spot junk saves and prevent crash-on-open restores.

**Technical Notes:** `src/worldchest/domain/compatibility.py`.

**Acceptance Criteria:**
- **Given** a scanned list of worlds containing default `"My World"` names, blank names, duplicate names across distinct `world_id`s, missing/corrupt `level.dat`, and saves below a tiny-byte threshold, **When** calling `analyze_clutter(worlds)`, **Then** each matching world receives the exact corresponding `clutter_flags` (`default_name`, `blank_name`, `duplicate_name`, `missing_level_dat`, `corrupt_level_dat`, `tiny_save`) without mutating or deleting any world.
- **Given** a world with `MinimumCompatibleClientVersion = (27, 0, 22, 0, 0)` and target Bedrock version `(26, 70, 0, 0, 0)`, **When** calling `check_compatibility(...)`, **Then** status is `incompatible` with a plain-language warning explaining the newer-version requirement.
- **Given** a world with `MinimumCompatibleClientVersion = (1, 21, 0, 0, 0)` and target `(26, 70, 0, 0, 0)`, **When** checked, **Then** status is `compatible`.
- **Given** either the world version or target version is `None`, **When** checked, **Then** status is `unknown` with an advisory warning (not hard-blocked).

**Verification:** `tests/unit/test_compatibility.py`.

---

## Epic 3: Content-Addressed Vault, Dedup & Integrity Verification

### Story 3.1: Content-Addressed SHA-256 Blob Vault Store (`FR-06`)

As a parent storing backups on my encrypted drive, I want unique file payloads stored once under `blobs/<first2>/<sha256>` with atomic writes so interrupted backups never corrupt the vault and repeat saves reuse immutable LevelDB `.ldb` files.

**Technical Notes:** `src/worldchest/vault/store.py`.

**Acceptance Criteria:**
- **Given** a vault root is initialized, **When** calling `VaultStore.put_bytes(data)` or `put_file(path)`, **Then** payload is streamed in bounded chunks, hashed with SHA-256 and MD5 (`usedforsecurity=False`), and written atomically via temp file + `os.replace()` to `blobs/<sha256[:2]>/<sha256>`.
- **Given** the identical byte payload (e.g., an unchanged LevelDB `.ldb` SSTable) is ingested a second time, **When** stored, **Then** `is_new_blob` is `False`, no duplicate file is created, and existing blob mtime/content remain intact.
- **Given** an invalid digest string (e.g., path traversal `../xx` or non-hex), **When** calling `blob_path(digest)` or `get_blob(digest)`, **Then** `InvalidIdentifierError` is raised.

**Verification:** `tests/unit/test_vault_store.py`.

### Story 3.2: Dual-Hash Snapshot Manifests & Dedup Telemetry (`FR-07`)

As a parent keeping multiple save versions, I want immutable snapshot manifests with both SHA-256 and MD5 hashes plus raw-vs-stored dedup metrics so I can verify compatibility with Google Drive/`rclone` and see real storage savings.

**Technical Notes:** `src/worldchest/vault/store.py`, schema `snapshot.v1.json`.

**Acceptance Criteria:**
- **Given** two successive backups of a multi-world library where only one small `*.log` file changed and immutable `*.ldb` files stayed identical, **When** manifests are written under `snapshots/<id>.json`, **Then** Snapshot 2 records `newly_stored_bytes < total_bytes`, `deduplicated_bytes > 0`, optional human `note`, and every file entry contains both 64-hex `content_hash` (SHA-256) and 32-hex `md5_digest` (computed with `usedforsecurity=False`).
- **Given** `list_snapshots()` is called, **When** multiple snapshots exist, **Then** they are returned sorted newest-first with byte totals and dedup metrics (`total_bytes`, `newly_stored_bytes`, `deduplicated_bytes`) matching `snapshot.v1.json`.
- **Given** an existing snapshot ID already exists, **When** saving a snapshot with that duplicate ID, **Then** an error is raised instead of silently overwriting history.

**Verification:** `tests/unit/test_vault_store.py`.

### Story 3.3: Snapshot & Blob Integrity Verification (`FR-08`)

As a parent relying on backups after a phone loss, I want an integrity check that re-reads every referenced blob and validates both SHA-256 and MD5 so silent corruption or missing files are caught immediately.

**Technical Notes:** `src/worldchest/vault/store.py`.

**Acceptance Criteria:**
- **Given** an intact snapshot and blob store, **When** `verify_snapshot(snapshot_id)` runs, **Then** it returns `ok=True`, `checked_files` equal to total manifest file entries, and empty `errors`.
- **Given** a blob file is deleted or one byte is flipped on disk, **When** `verify_snapshot(snapshot_id)` runs, **Then** it returns `ok=False` with a structured error listing the affected `world_id`, `rel_path`, `sha256`, and failure type (`missing_blob`, `sha256_mismatch`, `md5_mismatch`, or `size_mismatch`).
- **Given** a nonexistent `snapshot_id`, **When** verified, **Then** `FileNotFoundError` / `SnapshotNotFoundError` is raised cleanly.

**Verification:** `tests/unit/test_vault_store.py`.

---

## Epic 4: Multi-Tier Device & Archive Adapters

### Story 4.1: Hardened `.mcworld` ZIP Import/Export Adapter (`FR-09`)

As an iOS or Android parent needing a zero-setup fallback, I want to import and export single `.mcworld` files hardened against Zip-Slip, symlinks, zip bombs, and proprietary Mojang files.

**Technical Notes:** `src/worldchest/adapters/mcworld.py`.

**Acceptance Criteria:**
- **Given** a valid `.mcworld` archive containing user world files plus a proprietary `resource_packs/item.json` and `db/LOCK`, **When** imported, **Then** only EULA-safe/non-crash user files are emitted and skipped counts are returned accurately.
- **Given** an archive containing `../evil.txt`, absolute path `/etc/passwd`, duplicate normalized paths, or a POSIX symlink entry (`S_ISLNK`), **When** inspected/imported, **Then** import is aborted with `UnsafeArchiveError` and zero files are extracted to disk.
- **Given** a zip bomb exceeding max entry count, max uncompressed total bytes, single-file cap, or compression ratio threshold, **When** imported, **Then** import fails fast with `UnsafeArchiveError` before filling disk or memory.
- **Given** a snapshot and `world_id`, **When** exporting to `.mcworld`, **Then** a deterministic valid ZIP archive is built containing only filtered user world files.

**Verification:** `tests/unit/test_mcworld.py`.

### Story 4.2: Local / iOS `Files` Directory Adapter (`FR-10`)

As a parent using a local folder, USB drive, or iOS `Files` whole-folder copy (`On My iPad/iPhone > Minecraft > games > com.mojang > minecraftWorlds`), I want safe scanning and non-destructive staging restores with zero symlink escapes.

**Technical Notes:** `src/worldchest/adapters/filesystem.py`.

**Acceptance Criteria:**
- **Given** a `minecraftWorlds/` folder with multiple worlds (including a world ID starting with `-`, e.g., `-abc123=`), **When** scanned, **Then** all valid directories are discovered, filtered via `domain/filter.py`, parsed via `domain/nbt.py`, and symlinks escaping the root are rejected with `UnsafePathError`.
- **Given** a restore target directory, **When** restoring worlds, **Then** files are first staged, pre-existing target directories are rotated non-destructively to `<dir>_pre_worldchest_<timestamp>` (never overwritten in place, never `rm -rf`), new worlds are promoted atomically, and `staged_backup_path` is returned for receipt tracking; failed staging cleans up temp artifacts without leaving half-written worlds.

**Verification:** `tests/unit/test_filesystem_adapter.py`.

### Story 4.3: Android `ADB` Diagnostics & Wireless Pairing (`FR-11`)

As a non-technical parent on Android 11–15, I want guided USB/Wireless Debugging diagnostics and 6-digit pairing built into WorldChest so I do not need to install the dormant external Shizuku APK or memorize terminal commands.

**Technical Notes:** `src/worldchest/adapters/adb.py` (with injectable `runner` callable for zero-hardware unit tests).

**Acceptance Criteria:**
- **Given** a mocked/real `adb` runner, **When** `doctor()` executes, **Then** it checks `adb` availability, lists connected devices with model/Android version, checks `com.mojang.minecraftpe` presence and `ALLOW_BACKUP`/`dataExtractionRules` from `dumpsys package`, and includes plain-English Samsung `Auto Blocker` and Google Family Link guidance — using `shell=False` argument lists exclusively.
- **Given** a valid `host:port` and 6-digit numeric pairing code, **When** `pair(host_port, code)` runs, **Then** `adb pair <host_port> <code>` is invoked via `shell=False` and returns structured success/failure without echoing sensitive arguments on error.
- **Given** malformed `host:port` (shell metacharacters, whitespace, out-of-range port) or non-6-digit code, **When** `pair()` runs, **Then** `ValueError` is raised before invoking `adb`.

**Verification:** `tests/unit/test_adb_adapter.py`.

### Story 4.4: Android 14/15 `fuse-bpf` Safe Backup & Restore (`FR-12`)

As a parent migrating or restoring worlds on Android 14/15, I want the `ADB` adapter to handle `fuse-bpf` `ext_data_rw` pre-created directories and leading-`-` Bedrock world IDs safely so restores complete without crashes, option injection, or overwrites.

**Technical Notes:** `src/worldchest/adapters/adb.py`.

**Acceptance Criteria:**
- **Given** a remote `minecraftWorlds/` containing world ID `-9AbCdEf=`, **When** listing, backing up, or restoring via `adb`, **Then** every remote path uses safe `./<id>` prefixing and `--` end-of-options markers so `-9AbCdEf=` is never parsed as a CLI flag.
- **Given** restoring onto Android 14/15 `Android/data/com.mojang.minecraftpe/files/games`, **When** executing restore, **Then** the adapter runs `am force-stop com.mojang.minecraftpe`, rotates any existing `files/games` to `files/games_pre_worldchest_<timestamp>`, pre-creates directories via `adb shell mkdir -p` (`ext_data_rw` context), extracts/transfers worlds with `--` / `./<world_id>`, runs `chmod -R g+rwX`, removes temp tar artifacts, verifies restored world inventory count, and returns `staged_backup_path`.
- **Given** a backup runs from an Android device, **When** files are pulled, **Then** ADR-003 filtering runs before ingestion into the vault, and zero source files on the phone are modified or deleted.

**Verification:** `tests/unit/test_adb_adapter.py`.

---

## Epic 5: Application Orchestration & Verification Receipts

### Story 5.1: Service Orchestration, Rewind & Criterion `(c)` Receipts (`FR-13`, `FR-14`, `FR-15`)

As a parent, I want one application service coordinating consent checks, scanning, deduplicated backups, snapshot rewinds, compatibility blocking, non-destructive restores, and durable in-game load confirmation receipts so every operation follows the same safety rules across CLI and Web UI.

**Technical Notes:** `src/worldchest/app/service.py`, schema `receipt.v1.json`.

**Acceptance Criteria:**
- **Given** consent has not been granted (or was revoked), **When** calling `scan_source()`, `backup_from_folder()`, `backup_from_adb()`, `import_mcworld()`, `import_mcworld_bytes()`, `export_mcworld()`, or `restore_snapshot()`, **Then** `ConsentRequiredError` is raised before any adapter read/write or vault mutation occurs.
- **Given** a snapshot contains a world incompatible with `target_version`, **When** calling `restore_snapshot(..., allow_version_override=False)`, **Then** `VersionIncompatibleError` is raised listing the offending world(s) and zero files are written to the destination; **When** `allow_version_override=True`, **Then** restore proceeds and writes the receipt recording `staged_backup_path`.
- **Given** a restore or rewind to an earlier snapshot succeeds, **When** `receipts/<id>.json` is persisted atomically, **Then** `verified_world_ids` starts empty (`[]`) — checksums alone **never** satisfy Criterion `(c)`.
- **Given** `confirm_in_game_load(receipt_id, verified_world_ids)` records parent confirmation, **When** saved, **Then** `verified_world_ids` updates atomically in `receipts/<id>.json`; Criterion `(c)` is satisfied only when every restored world in `world_ids` is present in `verified_world_ids`.

**Verification:** `tests/e2e/test_cli_e2e.py`, `tests/e2e/test_web_api_e2e.py`.

---

## Epic 6: CLI & Localhost Parent Web Companion UI

### Story 6.1: Parent-Facing CLI & E2E Tests (`FR-03`, `FR-16`)

As a power-user parent or maintainer, I want a clean zero-dependency CLI (`worldchest` / `python -m worldchest`) exposing every vault, backup, verify, `.mcworld`, ADB, restore, rewind, receipt, and web-launch command with built-in Brand Disclaimer disclosures.

**Technical Notes:** `src/worldchest/cli.py`, `src/worldchest/__main__.py`, `pyproject.toml` console script entry point.

**Acceptance Criteria:**
- **Given** running `python -m worldchest --help` or `status`, **When** output is printed, **Then** `OFFICIAL_DISCLAIMER`, `CombSmith LLC`, `support@combsmith.com`, and secondary-title wording are present.
- **Given** a clean temp vault and sample fixture worlds (including a leading-`-` world ID, `db/LOCK`, `ud0.dat`, `resource_packs/`, duplicate `"My World"` titles, and an immutable `.ldb` file), **When** running CLI commands end-to-end (`init` → `status` → `consent --adult --guardian` → `scan` → `backup --note` → repeat `backup` showing dedup → `snapshots` → `verify` → `export-mcworld` / `import-mcworld` → `restore` / `rewind` → `confirm-load` → `receipts`, plus `consent --revoke`), **Then** every command exits `0`, produces valid JSON (with `--json`), skips crash/EULA files, detects dedup savings, refuses incompatible downgrade without `--allow-downgrade`, and populates `verified_world_ids` only after `confirm-load`.
- **Given** invalid input or missing/revoked consent, **When** running data-accessing commands, **Then** CLI prints a plain-language error to stderr and exits non-zero.

**Verification:** `tests/e2e/test_cli_e2e.py`.

### Story 6.2: Localhost Hardened Web Companion UI/API & E2E Tests (`FR-16`)

As a non-technical parent, I want a calm, accessible localhost web interface matching `worldchest.combsmith.com` tokens and backed by hardened REST endpoints so I can complete consent, pairing, backup, clutter review, safe restore, rewind, and Criterion `(c)` load verification without touching the command line.

**Technical Notes:** `src/worldchest/web/server.py`, `src/worldchest/web/ui.py`.

**Acceptance Criteria:**
- **Given** the server starts, **When** checking bind host and configuration, **Then** it binds strictly to `127.0.0.1` (refusing `0.0.0.0` or non-loopback hosts) and sends `Content-Security-Policy`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Cache-Control: no-store`, and `Referrer-Policy: no-referrer` on every response.
- **Given** any `POST` endpoint (`/api/consent`, `/api/adb/pair`, `/api/scan`, `/api/backup`, `/api/snapshots/{id}/verify`, `/api/mcworld/import`, `/api/restore`, `/api/receipts/{id}/confirm-load`), **When** called without matching `X-WorldChest-Token`, with a mismatched `Host` (DNS rebinding), or with a cross-origin `Origin`, **Then** the server responds `403 Forbidden` with zero side effects.
- **Given** `GET /` is fetched, **When** inspected, **Then** HTML uses `worldchest.combsmith.com` light/dark CSS tokens (`#fbfbfa`/`#0f1415`, `#ffffff`/`#161d1e`, `#14191a`/`#eaf0ef`, `#556065`/`#9fb0b1`, `#2563eb`/`#60a5fa`), WCAG 2.1 AA landmarks (`header`, `nav`, `main`, `footer`, skip link, `aria-live`), permanent `official-disclaimer`, `publisher-footer` (`CombSmith LLC` + `support@combsmith.com`), and every `data-testid` listed in `ux-design-specification.md` §6.
- **Given** all 14 REST endpoints from `architecture.md` §6 are exercised end-to-end against a live `127.0.0.1` ephemeral-port server (with fake `adb` runner), **When** running the full parent flow from consent through `confirm-load` and `.mcworld` download, **Then** every response matches documented status codes and JSON schemas, and incompatible downgrade restores return `409 Conflict` unless overridden.

**Verification:** `tests/e2e/test_web_api_e2e.py`.

---

## Epic 7: Vault Security Hardening & Spec Closure (`done`)

Tracks Issue `#69` and deferred PR `#71` review items (`PRRT_kwDOVRefZM7JJO6s`, `PRRT_kwDOVRefZM7JJO6b`) alongside spec-parity closures for `FR-05`, `FR-07`, `FR-08`, `FR-11`, `FR-13`, and `FR-14`.

### Story 7.1: Vault Locking, Consent-Revocation Read Gating & Durability (`FR-02`, `ADR-001`)

**Status:** `done`

As a parent/guardian, I want initialized vaults to block snapshot/receipt reads once consent is revoked, serialize concurrent consent/receipt writes with `.vault.lock`, and still persist a receipt if consent is revoked mid-restore so privacy and durability both hold under concurrency.

**Technical Notes:** `src/worldchest/vault/consent.py`, `src/worldchest/vault/store.py`, `src/worldchest/app/service.py`, `src/worldchest/web/server.py`, `src/worldchest/web/ui.py`.

**Acceptance Criteria:**
- **Given** an uninitialized empty vault, **When** calling snapshot/receipt list reads, **Then** `[]` is returned cleanly; **Given** an initialized vault with missing or revoked consent, **When** calling `list_snapshots`, `get_snapshot`, `verify_snapshot_integrity`, `verify_vault_integrity`, `list_restore_receipts`, or `get_restore_receipt`, **Then** `ConsentRequiredError` (HTTP `403`) is raised while `storage_summary` exposes aggregate integer counts only.
- **Given** a restore passed its pre-restore consent check and mutated the destination, **When** writing the receipt, **Then** internal `_consent_verified=True` handoff persists the receipt even if consent is concurrently revoked.
- **Given** concurrent `initialize`, `record_consent`, `revoke_consent`, or `confirm_worlds_loaded_in_game` calls, **When** executed under process `RLock` + POSIX `flock` (`.vault.lock`), **Then** no lost updates or partial JSON writes occur.
- **Given** the Web UI runs `refreshAll()`, **When** `statusRes.data.consent` is `null`, **Then** `/api/snapshots` and `/api/receipts` are not called and DOM inventories are cleared cleanly.

### Story 7.2: POSIX `dir_fd` + `O_NOFOLLOW` Anchoring & Single-Manifest Binding (`FR-06`, `FR-08`, `ADR-002`)

**Status:** `done`

As a parent storing backups locally, I want vault blob operations anchored via POSIX `dir_fd` + `O_NOFOLLOW` and restores bound to a single loaded manifest so symlink-swap and verify-vs-materialize TOCTOU races cannot corrupt or escape the vault.

**Technical Notes:** `src/worldchest/vault/_dirfd.py`, `src/worldchest/vault/store.py`, `src/worldchest/app/service.py`.

**Acceptance Criteria:**
- **Given** a symlink planted inside `blobs/` on a POSIX host, **When** storing or reading blobs via `vault/_dirfd.py`, **Then** `dir_fd` + `O_NOFOLLOW` anchoring refuses symlink traversal and fails closed.
- **Given** a restore runs integrity verification and materialization, **When** executing, **Then** verification and materialization bind to the exact same single loaded `SnapshotManifest` instance (no second unverified disk re-read).

### Story 7.3: Streaming Multi-GB Backup, Selective `world_ids` & Skip Telemetry (`FR-05`, `FR-07`, `ADR-002`, `ADR-005`)

**Status:** `done`

As a parent backing up a 4–25+ GB world library, I want path-backed streaming ingestion, optional selective-world backup (`world_ids` / repeatable `--world-id`), and per-category `skipped_by_category` counts and bytes in scan/backup previews so large libraries run with bounded memory and transparent filtering.

**Technical Notes:** `src/worldchest/adapters/filesystem.py`, `src/worldchest/vault/store.py`, `src/worldchest/app/service.py`, `src/worldchest/cli.py`, `src/worldchest/web/ui.py`.

**Acceptance Criteria:**
- **Given** a multi-file local `com.mojang` directory, **When** inspecting via `inspect_com_mojang_dir` and backing up via `create_snapshot_from_paths`, **Then** files stream in chunks directly from disk without buffering whole world payloads in memory.
- **Given** optional `world_ids` / repeatable `--world-id` filters are supplied, **When** creating a snapshot, **Then** only matching worlds are snapshotted and unknown IDs fail explicitly.
- **Given** excluded crash/EULA/opt-in files are encountered during scan or backup preview, **When** returning summary telemetry, **Then** `skipped_by_category` reports exact file counts and byte totals per skip category (without persisting skip logs into `snapshots/<id>.json`).

### Story 7.4: Whole-Vault Audit, `dataExtractionRules`, Export Guard & 6-Flag Clutter (`FR-08`, `FR-11`, `FR-13`, `FR-14`)

**Status:** `done`

As a parent verifying long-term backup health and preparing device transfers, I want whole-vault integrity verification (`verify --all`), `dataExtractionRules` diagnostics, optional `.mcworld` export version checks, and full 6-flag clutter inspection including unreadable directories.

**Technical Notes:** `src/worldchest/vault/store.py`, `src/worldchest/adapters/adb.py`, `src/worldchest/domain/compatibility.py`, `src/worldchest/app/service.py`, `src/worldchest/cli.py`, `src/worldchest/web/server.py`, `src/worldchest/web/ui.py`.

**Acceptance Criteria:**
- **Given** snapshots, receipts, and blobs in a vault, **When** running `verify_vault_integrity()` / `worldchest verify --all` (or clicking `"Verify Entire Vault"` in `#snapshots`), **Then** all snapshot manifests, `receipts/*.json` files, and orphaned/corrupt/misplaced blobs are audited and reported with non-zero exit on defects.
- **Given** `dumpsys package com.mojang.minecraftpe` contains `dataExtractionRules`, **When** `doctor()` runs, **Then** `DeviceDiagnosis.data_extraction_rules` is parsed and surfaced in CLI and Web Device Diagnostics.
- **Given** `export-mcworld` receives `--target-version`, **When** the world's `MinimumCompatibleClientVersion` is newer than the target, **Then** export is blocked unless `--allow-downgrade` is explicitly passed.
- **Given** world directories include default, blank, duplicate, missing/corrupt `level.dat`, tiny, or unreadable entries, **When** `analyze_clutter()` runs, **Then** all 6 flags (`default_name`, `blank_name`, `duplicate_name`, `missing_level_dat`, `corrupt_level_dat`, `tiny_save`) and unreadable directory warnings are reported without crashing or auto-deleting.

---

## Epic 8: Library Readiness Audit, Snapshot Diff & `v0.2.0` Release (`done`)

Delivers read-only `FR-17` and `FR-18` capabilities and verifies `v0.2.0` release hygiene with zero cloud, telemetry, billing, or third-party runtime dependencies.

### Story 8.1: Read-Only Library Readiness & Bedrock `27.0` Version Audit (`FR-17`, `CL-05(c)`, `#63`, `#32`)

**Status:** `done`

As a parent evaluating a large world library ahead of Bedrock `27.0` or a phone migration, I want a strictly read-only audit reporting size buckets, substitute limits, version distributions, experimental worlds, compatibility, and clutter without creating backups or uploading data.

**Technical Notes:** `src/worldchest/domain/audit.py`, `src/worldchest/app/service.py`, `src/worldchest/cli.py`, `src/worldchest/web/server.py`, `src/worldchest/web/ui.py`.

**Acceptance Criteria:**
- **Given** `--folder`, `--adb`, or `--snapshot` (and optional `--target-version`), **When** running `worldchest audit` or `POST /api/audit`, **Then** output reports `<4_gb`/`4_to_10_gb`/`10_to_25_gb`/`gt_25_gb` size bucket, `exceeds_android_25mb_autobackup`, `exceeds_realms_3_slot_trial`, `exceeds_4gb_cloud_cap`, `min_version_distribution`, `last_opened_version_distribution`, `experimental_world_ids`, compatibility assessment, and 6-flag clutter counts.
- **Given** any audit runs, **When** checking source directories and vault state, **Then** zero files are modified and zero snapshots are created; snapshot-backed audits require active consent on initialized vaults (`ADR-001`).

### Story 8.2: Read-Only Snapshot Comparison / Rewind Diff (`FR-18`, `#38`, `#52`)

**Status:** `done`

As a parent deciding whether to rewind, I want to compare two snapshots side by side to see added, removed, modified, and unchanged worlds plus byte/file/LDB deltas, hash-changed file counts, and title/version changes.

**Technical Notes:** `src/worldchest/domain/diff.py`, `src/worldchest/app/service.py`, `src/worldchest/cli.py`, `src/worldchest/web/server.py`, `src/worldchest/web/ui.py`.

**Acceptance Criteria:**
- **Given** two valid snapshot IDs, **When** running `worldchest diff --from <id> --to <id>` or `GET /api/snapshots/diff?from=<id>&to=<id>`, **Then** added/removed/modified/unchanged worlds, byte/file/LDB deltas, changed file counts via SHA-256 content hash, and title / `MinimumCompatibleClientVersion` changes are returned without mutating any vault or world file.
- **Given** consent is revoked on an initialized vault, **When** calling `diff`, **Then** `ConsentRequiredError` (HTTP `403`) is raised.

### Story 8.3: `v0.2.0` Local-First Hardening Release Verification (`FR-01`..`FR-18`, `NFR-01`..`NFR-10`)

**Status:** `done`

As a maintainer, I want full offline verification (unit + E2E tests, `>= 90%` branch coverage, `mypy --strict`, `ruff check`, `ruff format --check`, zero inline suppressions, zero runtime dependencies, `CL-03` brand checks, and `CL-13` zero-custody audit) before updating `sprint-status.yaml` verification metrics for `v0.2.0`.

**Technical Notes:** Release checklist across `src/`, `tests/`, and `_bmad-output/implementation-artifacts/sprint-status.yaml`.

**Acceptance Criteria:**
- **Given** all Epic 7 and Epic 8 stories land, **When** running the local CI verification suite offline, **Then** `pytest`, `ruff check`, `ruff format --check`, and `mypy --strict` all pass cleanly with `>= 90%` branch coverage, zero inline suppression markers, and zero third-party runtime dependencies.
- **Given** `v0.2.0` is verified, **When** updating `sprint-status.yaml`, **Then** measured `v0.2.0` verification numbers replace/supplement the `v0.1.0` baseline honestly (never pre-populated before execution) and `deferred_human_evidence` remains honestly `pending-human`.

---

## Epic 9: On-Device Android Mobile App & User-Selected Cloud Storage (`v0.3.0`, `done`)

Delivers the standalone Java 17 Android companion (`com.combsmith.worldchest`) embedding guided `127.0.0.1` Wireless Debugging pairing (`libadb-android:3.1.1`, `Apache-2.0`; transitive `LGPL-3.0` `spake2-android:2.2.1` tracked under `#57`) and user-selected SAF `StorageTarget` vaults with byte-compatible `v1` schemas.

### Story 9.1: Android Domain Parity — Brand, Filter, NBT, Clutter & Compatibility (`FR-21`, `ADR-008`)

**Status:** `done`

As a parent using the Android app, I want the exact same brand compliance, user-content-only filter, bounded `level.dat` NBT parser, 6-flag clutter analysis, and downgrade guard as the Python core so backups are safe, crash-free, and EULA-compliant on-device.

**Technical Notes:** `android/app/src/main/java/com/combsmith/worldchest/domain/` + JUnit tests.

**Acceptance Criteria:**
- **Given** `BrandCompliance`, `WorldFileFilter`, and `BedrockNbtParser` are tested via JUnit, **When** running `gradle -p android test`, **Then** all brand strings, `ADR-003` include/skip rules, unsafe-path rejections, LE NBT tags `0..12`, bounds guards, 6-flag clutter checks, and version compatibility guards match Python `v0.2.0`.

### Story 9.2: Pluggable User-Selected `StorageTarget` & `v1` Cross-Platform Vault Engine (`FR-20`, `FR-21`)

**Status:** `done`

As a parent, I want to pick my own backup folder (device, SD card, USB, or synced cloud folder) during setup via Android `ACTION_OPEN_DOCUMENT_TREE` and have the vault match Python `WorldChest`'s `v1` format so I keep custody of my family's worlds and can verify/restore across devices.

**Technical Notes:** `android/app/src/main/java/com/combsmith/worldchest/vault/` (`StorageTarget`, `FileStorageTarget`, `SafTreeStorageTarget`, `VaultEngine`) + JUnit tests.

**Acceptance Criteria:**
- **Given** a vault written by Java `VaultEngine` into a `FileStorageTarget` or Android `SafTreeStorageTarget`, **When** inspected by Python `.venv/bin/worldchest verify --all` and `audit --snapshot`, **Then** `vault.json`, `blobs/<2>/<sha256>`, `snapshots/<id>.json`, and `receipts/<id>.json` validate with zero errors.
- **Given** `SafTreeStorageTarget` updates mutable files (`vault.json`, `receipts/<id>.json`) or stores many blobs, **When** operating over Android SAF, **Then** it caches directory child URIs per shard (avoiding $O(N^2)$ `findFile()` scans) and updates existing document URIs through a recoverable commit protocol (verified `<name>.next` write, `<name>.bak` of the last valid copy, then primary rewrite via `openOutputStream(uri, "wt")`) instead of producing `"vault (1).json"` duplicates, **And** when the write is interrupted at any step (process kill, full destination, disconnected removable storage) leaving the primary empty or partial, the next read recovers the last valid `vault.json` / receipt from `.next` or `.bak`, repairs the primary (a recovered `vault.json` never carries consent, so the parent consents again), and verification and restore of intact snapshots still succeed.

### Story 9.3: Embedded `libadb-android` Wireless Pairing, Doctor, Streaming Pull & `fuse-bpf` Restore (`FR-19`, `ADR-008`)

**Status:** `done`

As a parent without a PC or external Shizuku APK, I want guided on-device `127.0.0.1` Wireless Debugging pairing (`AdbMdns` + notification `RemoteInput`), storage-mode diagnostics warning about `Application` worlds, streaming backup, and non-destructive Android 14–16 `fuse-bpf` restore directly from my phone.

**Technical Notes:** `android/app/src/main/java/com/combsmith/worldchest/adb/` (`AdbScripts`, `WorldChestAdbManager`, `PairingNotificationReceiver`) + JUnit tests.

**Acceptance Criteria:**
- **Given** `AdbScripts` generates shell scripts for `doctor`, backup, and restore, **When** unit-tested with leading-hyphen IDs (`-9AbCdEf=`), **Then** every path uses safe quoting, `./<id>` prefixing, `games_pre_worldchest_<ts>` rotation, and `chmod -R g+rwX`.
- **Given** the compiled debug APK is installed on the Galaxy S22 (Android 16), **When** paired over `127.0.0.1` Wireless Debugging, **Then** on-device `doctor`, backup to SAF folder, Python cross-verification, on-device restore, and in-game load all succeed.

### Story 9.4: Parent UI, `FileProvider` `.mcworld` Export, CI Integration & `v0.3.0` Release (`FR-22`)

**Status:** `done`

As a maintainer, I want a clean parent-facing Android `MainActivity`, `FileProvider`-backed `.mcworld` export, CI compilation/lint/unit-test checks (`ci.yml`), Carbon PR review, and honest `v0.3.0` release verification.

**Technical Notes:** `android/app/src/main/java/com/combsmith/worldchest/ui/MainActivity.java`, `res/xml/file_paths.xml`, `.github/workflows/ci.yml`, `sonar-project.properties`, `pyproject.toml`, `CHANGELOG.md`, `README.md`, `AGENTS.md`.

**Acceptance Criteria:**
- **Given** `ci.yml` runs on PRs, **When** executing `build-and-test`, **Then** both Python checks (`ruff`, `mypy --strict`, `pytest`) and Android checks (`gradle -p android test lintDebug assembleDebug`) pass cleanly with zero inline suppressions.
