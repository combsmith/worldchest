---
artifact: prd
version: 2.0
status: final
---

# PRD v2.0 — WorldChest: Product & Evidence Programme (backup, restore, and version history for Minecraft Bedrock worlds)

> NOT AN OFFICIAL MINECRAFT PRODUCT. NOT APPROVED BY OR ASSOCIATED WITH MOJANG OR MICROSOFT.

- **Slug:** `worldchest`
- **Publisher / responsible party:** CombSmith LLC (`https://combsmith.com/`)
- **Direct contact:** `support@combsmith.com`
- **Canonical domain:** `https://worldchest.combsmith.com/` (standardized `2026-12-23`, PR `#62`)
- **Source Discussion:** https://github.com/combsmith/incubator/discussions/5
- **Seeded from:** `brief.md` (updated `2026-12-25`); `brainstorm.md`, `market-research.md`, `ost.md`, and `_bmad-output/evidence/change-list.md` (signed off `2026-12-25`)
- **Owner:** John 📋 (PM), `bmad-prd` `update` (`v1.0` Evidence Programme → `v2.0` Product & Evidence Programme)
- **Last updated:** 2026-12-27

> **Version 2.0 Scope & Decider Authorization Note (`2026-12-25`).**
> `prd.md` `v1.0` (`2026-10-21`) scoped the pre-product Evidence Programme only. On **2026-12-25**,
> the Decider signed off [`../evidence/change-list.md`](../evidence/change-list.md)
> (`CL-01`–`CL-11` accepted; `CL-12`–`CL-14` accepted into Product PRD `v2.0` & `architecture.md`;
> `CL-15`–`CL-16` rejected) and authorized proceeding directly to full BMAD Product Specification
> (`prd.md` `v2.0`, `architecture.md`, `ux-design-specification.md`, `epics.md`) and delivery of
> the **Local-First & Parent-Owned-Storage Functional MVP (`v0.1.0`)**.
>
> - **Why `v0.1.0` exists:** Retires Graduation Criterion `(c)` in `brief.md §7` (a non-technical
>   parent completing an end-to-end restore with zero crashes, verified destination inventory, and
>   recorded in-game load confirmation).
> - **What remains gated:** **Zero** minor world data is sent to any CombSmith server. Hosted cloud
>   storage, paid Family-plan billing, and mobile app-store publication remain gated until the
>   Evidence Programme (`EFR-1`–`EFR-8` below) and COPPA/GDPR-K/state-law backend compliance close.
> - **Evidence Programme continuity:** All `v1.0` Evidence Programme requirements are preserved
>   verbatim in substance below, re-labeled cleanly as `EFR-1`–`EFR-8` (previously `FR-1`–`FR-8`) so
>   they do not collide with Product MVP requirements `FR-01`–`FR-18`.
>
> **Version `v0.2.0` Addendum — Local-First Hardening, Vault Audit & Migration Readiness (`2026-12-26`).**
> Clarifies `FR-05`, `FR-07`, `FR-08`, `FR-11`, `FR-13`, and `FR-14` to close deferred hardening and
> spec-parity items (Issue `#69`, PR `#71`), and adds read-only `FR-17` (Library Readiness & Bedrock
> `27.0` Version Audit) and `FR-18` (Snapshot Comparison / Rewind Diff). **`v0.2.0` adds zero cloud
> storage, zero telemetry, zero billing/app-store code, zero third-party runtime dependencies, and
> lifts no `CL-13` commercial gate.**
>
> **Version `v0.3.0` Addendum — On-Device Android App & User-Selected Cloud Storage (`2026-12-27`).**
> Authorized by the Decider on `2026-12-27` (`3.1` & `3.2`) following live Galaxy S22 / Android 16
> sandbox experiments (`share-sheet.md`). Adds `FR-19`–`FR-22` (`ADR-008`) for a standalone Java 17
> Android companion (`com.combsmith.worldchest`) using guided `127.0.0.1` Wireless Debugging pairing
> and a user-selected SAF `StorageTarget` vault. **`v0.3.0` keeps zero CombSmith server custody of
> minors' data, zero billing/telemetry, and no Play Store publication until `#57` review (including
> `libadb-android:3.1.1`'s transitive `LGPL-3.0` `spake2-android:2.2.1` dependency) and `CL-13` close.**

---

## 0. Document Purpose & Structure

This document is the single Product Requirements source of truth for:
- **Part A (§1–§3):** Vision, Target Users, User Journeys (`UJ-1`–`UJ-8`), and Glossary.
- **Part B (§4):** Product Functional Requirements (`FR-01`–`FR-22`; `v0.1.0` MVP `FR-01`–`FR-16`, `v0.2.0` hardening/audit/diff `FR-17`–`FR-18`, plus `v0.3.0` Android app & user-selected storage `FR-19`–`FR-22`).
- **Part C (§5):** Product MVP (`v0.1.0`) Non-Functional Requirements (`NFR-01`–`NFR-10`).
- **Part D (§6):** Integrated Post-Gate Architectural & Legal Decisions (`CL-12`, `CL-13`, `CL-14`).
- **Part E (§7):** Active Evidence Programme Requirements (`EFR-1`–`EFR-8`, incorporating `CL-01`–`CL-11`).
- **Part F (§8–§12):** Constraints, Explicit Non-Goals, Success & Counter Metrics (`PM-1`–`PM-4`, `SM-1`–`SM-6`, `SM-C1`–`SM-C3`), Open Questions, and Assumptions Index.

Inferences carry inline `[ASSUMPTION]` tags indexed in §12.

---

## Part A — Vision, Users, Journeys & Glossary

## 1. Vision

A parent can keep every Minecraft Bedrock world their child has built, and rewind to an earlier
save, across a device change, broken screen, or bad update — **with zero crashes and no technical
work**.

- **Product MVP (`v0.1.0`) vision:** Give parents a zero-dependency, local-first &
  parent-owned-storage backup, versioning, `.mcworld` import/export, and Android ADB
  non-destructive restore tool (`worldchest` CLI + `127.0.0.1` Parent Web Companion UI) that keeps
  100% of world data under the parent's control and retires Graduation Criterion `(c)`.
- **Evidence Programme vision:** In parallel, finish the human field tests (`EFR-1`–`EFR-4`),
  written Mojang inquiry (`EFR-5`), and Check #2 incumbent watch (`EFR-7`) so the Decider has a
  dated commercial/legal decision on whether to graduate to a hosted Family plan (~$5/mo).

**Why now (load-bearing).** Android 11, 13, 14, and 15 progressively restricted `Android/data`
access, making manual copying error-prone while Samsung Smart Switch continues to produce crashing
restores. Meanwhile, Bedrock `26.40` (Aug 2026) limited cloud storage to Windows at 4 GB and
`26.43` disabled it 3 days later (`MCPE-241385`); `26.70` (Dec 2026) fixed `.mcworld` import-while-open
(`MCPE-227874`); and Preview `27.0.22` (Dec 2026) introduces `Compact Block Storage`, elevating
cross-version downgrade risk (`#63`). No native whole-library mobile backup with version history
exists (`mojang-watch.md`).

## 2. Target User

### 2.1 Jobs To Be Done

- **Parent (buyer & `v0.1.0` operator):** "When my child gets a new phone/tablet, breaks a screen,
  or hits a bad Bedrock update, I want to back up every local world, keep safe version history in
  storage I own, and restore everything without crashes or command-line debugging, so my child
  keeps hundreds of hours of builds."
- **Young Bedrock player (~7–15; indirect beneficiary, never a `v0.1.0` account holder):** Keeps
  playing their worlds seamlessly after a device swap or rewind.
- **Decider (idea owner):** Retires Graduation Criterion `(c)` honestly while gathering demand,
  onboarding, platform, legal, and incumbent evidence before committing to hosted infrastructure,
  billing, or store listings.

### 2.2 Non-Users

- **Children under 18 as account holders or test participants:** Every user of `worldchest` `v0.1.0`
  and every participant in `EFR-1`–`EFR-3` is an adult parent/guardian. No child accounts, child
  emails, or child-directed UI data collection exist.
- **Minecraft Education classrooms:** **Retired `2026-12-25` (`CL-11`)** because Minecraft
  Education `1.21.03+` already ships native OneDrive backup with version history.
- **Java Edition players:** Out of scope.
- **Map creators / streamers:** Unvalidated secondary segment (`brief.md §8`).
- **Hosted-cloud / subscription buyers in `v0.1.0`:** Not served until commercial/legal gates close.

### 2.3 Key User Journeys

**Evidence Programme & Baseline Journeys**
- **UJ-1. Author migrates 232 worlds by hand (baseline):** Don moves a Bedrock Library from a
  Galaxy S22 to an S24. Smart Switch yields a corrupt/crashing restore. Manual ADB + Chromebook
  takes most of a day, yielding the known Include/skip file set and md5-verified Google Drive copy.
- **UJ-2. Recruited parent is interviewed (`EFR-2`):** Adult parent recruited incident-blind talks
  for ~15 min about devices, last-12-month incidents, cause, free substitutes tried, paid anchors,
  and optional `Settings > Storage` read-off (`CL-07`).
- **UJ-3. Parent attempts Shizuku setup unaided (`EFR-3`):** Non-technical adult follows frozen
  `onboarding-script.md` `v1.0` alone on their own Android 11+ phone; observer records
  `pairing_complete_at`, Shizuku running state, Family Link, and post-timer storage mode (`CL-06`).
- **UJ-4. Decider reads results & decides (`EFR-8`):** Results roll into `brief.md §6` and
  worldchest Discussion `#6` against Graduation criteria `(a)`, `(b)`, `(c)` and `"say no"` rules.

**Product MVP (`v0.1.0`) Journeys**
- **UJ-5. Parent initializes vault & backs up a local/`Files` `com.mojang` folder:** Adult confirms
  `18+` guardian consent (`FR-02`), picks a local folder or parent-synced Drive/iCloud/OneDrive
  folder (`FR-03`), scans a local, Chromebook, or iOS `Files`-copied `com.mojang` folder (`FR-10`),
  views parsed world names/sizes/versions (`FR-04`), and creates a deduplicated snapshot (`FR-06`,
  `FR-07`) with `verify` integrity confirmation (`FR-08`).
- **UJ-6. Parent imports/exports `.mcworld` & rewinds one world:** Parent drags or passes a
  `.mcworld` file from the share sheet into the vault (`FR-09`, hardened against Zip-Slip/bombs),
  inspects version history, and rewinds either the full library or one corrupted world to an
  earlier snapshot — or exports a historical version back out as `.mcworld` (`FR-14`, `FR-09`).
- **UJ-7. Parent runs Android 14/15 Wireless Debugging backup, safe restore & Criterion `(c)` receipt:**
  Parent opens `worldchest serve` (`FR-16`) or CLI, runs `doctor` to catch Samsung `Auto Blocker`,
  `ALLOW_BACKUP` status, and `Application` vs `External` storage (`FR-11`), pairs with a 6-digit
  Wireless Debugging code, backs up directly into the vault, restores to a target Android 14/15
  phone via non-destructive rotation + `fuse-bpf` `ext_data_rw` permissions (`FR-12`) protected by
  the downgrade guard (`FR-13`), opens worlds in Minecraft, and records an in-game load receipt
  (`confirm-load`, `FR-15`).
- **UJ-8. Parent inspects clutter safely before a big migration:** Parent runs clutter analysis to
  spot unused auto-named `"My World"` saves sorted by size and `LastPlayed` (`FR-14`) without
  automatically deleting anything.

## 3. Glossary

- **World** — One Minecraft Bedrock save folder inside `games/com.mojang/minecraftWorlds/<id>/`.
- **Library** — All Worlds on one device or inside one `com.mojang` directory.
- **Vault** — Parent-owned directory containing `vault.json` (metadata + revocable `18+` guardian
  consent ledger), `blobs/` (SHA-256 content-addressed files), `snapshots/` (JSON manifests), and
  `receipts/` (`confirm-load` Criterion `(c)` records).
- **Snapshot ("version")** — Immutable, timestamped point-in-time record of a Library or selected
  World(s) with human note, file manifest (SHA-256 + MD5), and parsed `level.dat` metadata (`CL-14`).
- **Content-addressed blob** — File stored once under its SHA-256 digest; immutable LevelDB `.ldb`
  files deduplicate automatically across snapshots (`CL-14`).
- **Include/skip file set** — User-content allowlist/denylist separating safe world data (and opt-in
  screenshots/custom skins) from Smart Switch crash culprits and Marketplace/Mojang proprietary files (`FR-05`).
- **`fuse-bpf` / `ext_data_rw`** — Android 14/15 scoped-storage permission layer governing
  `Android/data/com.mojang.minecraftpe/files/games`; requires rotating old directories, creating new
  folders as `shell`, and setting `g+rwX` so the game can open restored worlds without crashing.
- **`MinimumCompatibleClientVersion`** — Bedrock `level.dat` NBT version tuple indicating the
  oldest game build able to open a world safely (`FR-04`, `FR-13`).
- **`confirm-load` receipt** — Parent-signed (local) verification record listing restored worlds and
  confirming each opened in Minecraft without crashing; required to satisfy Criterion `(c)` (`FR-15`).
- **Parent-owned storage (BYOS)** — Local disk or parent-controlled synced folder (Google Drive,
  iCloud Drive, OneDrive, `rclone`) holding the Vault with zero CombSmith server involvement (`FR-03`).
- **Share-sheet baseline (Tier 1)** — Single-world `.mcworld` ZIP export/import (`FR-09`, `EFR-4`).
- **Power mode** — On-device Android whole-Library backup using Shizuku or embedded `libadb-android`
  (post-gate option tracked in `CL-12`; not published as a mobile APK in `v0.1.0`).
- **Desktop/USB Companion (`v0.1.0`)** — First-class guaranteed tier (`CL-12`) running on a parent's
  computer/Chromebook over USB/Wireless ADB or local/`Files`-mounted folders.
- **Disclaimer (`CL-03`)** — Exact official notice:
  `"NOT AN OFFICIAL MINECRAFT PRODUCT. NOT APPROVED BY OR ASSOCIATED WITH MOJANG OR MICROSOFT."`
  paired with publisher `CombSmith LLC` and direct contact `support@combsmith.com`.
- **Naming rule** — Brand is `WorldChest`; `"Minecraft"` appears **only** as a secondary title
  (`"backup, restore, and version history for Minecraft Bedrock worlds"`), never in the brand,
  domain, handles, or package names.
- **Decider** — Idea owner who signed off `change-list.md` (`2026-12-25`), authorized `v0.1.0`, and
  records build / close / re-park decisions on worldchest Discussion `#6`.
- **Evidence Programme terms:** `Fake door`, `Waitlist sign-up`, `Conversion threshold`,
  `Parent interview`, `Hallway test`, `Non-technical parent`, `Onboarding script`, `Family plan`
  (~$5/mo hypothesis), and `Graduation criteria` (`brief.md §7`).

---

## Part B — Product Functional Requirements (`v0.1.0`, `v0.2.0` & `v0.3.0`)

## 4. Functional Requirements (`FR-01` – `FR-22`)

### `FR-01` — Brand & Usage Guidelines Compliance
All CLI banners/help/version output, Parent Web UI pages, generated reports/receipts, and docs must:
- Use `WorldChest` as the product/package/brand name (`"Minecraft"` only as a secondary descriptor).
- Prominently display: `NOT AN OFFICIAL MINECRAFT PRODUCT. NOT APPROVED BY OR ASSOCIATED WITH MOJANG OR MICROSOFT.`
- Identify `CombSmith LLC` as publisher/responsible party and `support@combsmith.com` as direct
  contact (`CL-03`).
- Avoid Mojang/Minecraft logos, game art, fonts, or endorsement phrasing.

### `FR-02` — Adult Parent/Guardian Consent Ledger (`CL-13`)
- Before executing any scan, backup, `.mcworld` import, `.mcworld` export, or restore action, the Vault
  must record an explicit adult (`18+`) parent/guardian attestation (`guardian_confirmed_adult: true`,
  `guardian_label`, UTC `consented_at`, `policy_version`) persisted in `vault.json`.
- Parents can inspect or revoke consent at any time (`worldchest consent --revoke`, `POST /api/consent`
  with `{"revoke": true}`, or `revoke_consent()` setting `"consent": null`); once revoked,
  operational commands refuse to run until re-confirmed (existing snapshots remain intact on disk).
- Collects **no** child name, DOB, email, or account identifier.

### `FR-03` — Local-First & Parent-Owned Storage Vault (`CL-14`)
- `worldchest init <vault_path>` initializes a self-contained Vault in any local directory or
  parent-synced cloud folder (Google Drive desktop, iCloud Drive, OneDrive, or `rclone` mount).
- Creates `vault.json`, `blobs/`, `snapshots/`, and `receipts/` with explicit schema version and
  zero network calls or uploads to any CombSmith endpoint.
- Safely detects an already-initialized Vault and refuses destructive re-initialization.

### `FR-04` — Bedrock Little-Endian Binary `level.dat` NBT Parser
- Parses Bedrock's little-endian `level.dat` binary format (8-byte header: `uint32` format version +
  `uint32` payload length, followed by little-endian NBT compound tags) using stdlib only.
- Extracts `LevelName`, `MinimumCompatibleClientVersion`, `lastOpenedWithVersion`, `LastPlayed`,
  `GameType`, and experimental gameplay flags (`experiments` compound).
- Cross-checks `LevelName` against sibling `levelname.txt` (UTF-8), surfacing mismatches honestly.
- Handles truncated, malformed, or oversized `level.dat` files without crashing, reporting a
  structured warning and falling back to `levelname.txt` / folder ID when safe.

### `FR-05` — User-Content-Only Include/Skip Filter (`CL-02`, `EFR-5`)
- **Included by default:** `minecraftWorlds/<id>/**` (excluding `db/LOCK`).
- **Opt-in inclusions (off by default, parent-selectable):** `Screenshots/**` and `custom_skins/**`.
- **Always excluded — Smart Switch crash culprits:** `ud*.dat`, `minecraftpe/**`, `archive.zip`,
  `db/LOCK`.
- **Always excluded — EULA/Usage Guidelines Marketplace & Mojang assets:** `*_packs/**`,
  `world_templates/**`, `premium_cache/**`, `persona/**`, `treatments/**`, `*.ent`.
- Every filter decision is deterministic, case-safe, unit-tested, and reported in scan and backup
  previews via `skipped_by_category` telemetry (file counts and byte totals per skip category
  alongside included counts and bytes).

### `FR-06` — Content-Addressed SHA-256 Blob Storage & Dual Hashes (`CL-14`)
- Every backed-up file is streamed and hashed for **both** `SHA-256` (content-address key under
  `blobs/<prefix>/<sha256>`) and `MD5` (legacy compatibility / POC parity verification).
- Identical files — notably immutable LevelDB `.ldb` SSTables across snapshots — are stored **once**
  in `blobs/` with atomic temp-file + rename writes so interrupted runs never leave partial blobs.
- Duplicate concurrent/repeated backups write zero redundant blob bytes.

### `FR-07` — Whole-Library & Selective-World Versioned Snapshots
- Supports creating a snapshot of either the entire Library or a chosen subset of World IDs (via
  optional `world_ids` API/service parameter or repeatable `--world-id` CLI flag), with an optional
  human-readable `--note`.
- Writes an immutable JSON snapshot manifest referencing each included file's relative path, size,
  SHA-256, MD5, and parsed `level.dat` metadata (skipped-category telemetry is computed by the filter
  engine during classification and surfaced in scan/backup preview responses; it is not persisted
  inside `snapshots/<id>.json`).
- Prints/returns a deduplication savings report: logical bytes in snapshot, physical new bytes
  written, reused bytes/percentage, and world count.

### `FR-08` — Snapshot & Vault Cryptographic Integrity Verification (`verify`)
- `worldchest verify` validates one snapshot or the entire vault (`worldchest verify --all`) by
  confirming every referenced blob exists, matches expected byte length, recomputes SHA-256 **and**
  MD5 digests, checks `receipts/*.json` structural integrity, and audits `blobs/` for missing,
  truncated, extra/orphaned, corrupt, or misplaced blobs.
- Returns non-zero exit code (`4`) on any snapshot corruption, receipt defect, or
  corrupt/missing/misplaced blob, with machine-readable JSON findings under `--json`. Valid
  unreferenced `orphaned_blobs` are reported informationally without failing the exit code (`0`).

### `FR-09` — Tier 1 `.mcworld` Share-Sheet Archive Import & Export
- **Import:** Imports a `.mcworld` ZIP archive as a versioned World snapshot inside the Vault.
  Hardened against: Zip-Slip (`..` / absolute paths / drive letters), symlinks, compression bombs
  (max uncompressed size, max file count, max compression ratio guards), and excluded
  crash/Marketplace files (`FR-05`).
- **Export:** Exports any World from any historical snapshot back into a clean, re-importable
  `.mcworld` ZIP archive compatible with Bedrock `>= 26.70` (`CL-04`).

### `FR-10` — Local / Chromebook / iOS `Files`-Mounted `com.mojang` Scan, Backup & Staged Restore
- Scans any local, Chromebook Linux-shared, or iOS `Files`-copied `com.mojang` directory, listing
  worlds with parsed `FR-04` metadata and sizes.
- Creates snapshots via `FR-05`–`FR-07`.
- Restores whole-library or selected worlds **non-destructively**: stages into a temporary sibling
  directory, rotates any pre-existing target directory to a timestamped backup folder (never
  `rm -rf`), verifies copied file counts/digests, and preserves untouched worlds.

### `FR-11` — Android `ADB` Diagnostics (`doctor`) & Wireless Debugging Pairing (`pair`) (`CL-06`, `CL-09`, `CL-12`)
- `doctor`: Inspects host `adb` availability and connected Android device(s) using list-form
  `subprocess` calls (zero `shell=True`), detecting:
  - Device connection state, Android API/OS version, OEM/model (non-PII device descriptor).
  - Samsung **Auto Blocker** / USB debugging restriction hints.
  - `com.mojang.minecraftpe` `versionName`, `ALLOW_BACKUP` flag, and parsed `dataExtractionRules`
    reported directly from `dumpsys package com.mojang.minecraftpe` (`CL-09`).
  - Bedrock `External` (`Android/data/com.mojang.minecraftpe/files/games`) accessibility vs
    inaccessible `Application` storage mode (`CL-06`).
- `pair`: Guides and executes Wireless Debugging 6-digit pairing (`adb pair <host>:<port> <code>`)
  and `adb connect <host>:<port>` with strict input validation (rejecting flag injection / malformed
  endpoints).

### `FR-12` — Android `ADB` Streaming Backup & Android 14/15 `fuse-bpf` Non-Destructive Restore
- **Backup:** Streams `minecraftWorlds/**` (plus opt-in inclusions per `FR-05`) from
  `Android/data/com.mojang.minecraftpe/files/games/com.mojang/` over ADB directly into the
  content-addressed Vault (`FR-06`, `FR-07`).
- **Restore (Android 14/15 `fuse-bpf` / `ext_data_rw` safe sequence):**
  1. Run pre-restore compatibility guard (`FR-13`) and verify Vault snapshot integrity (`FR-08`).
  2. `am force-stop com.mojang.minecraftpe`.
  3. Rotate existing `files/games` non-destructively to `files/games_pre_worldchest_<timestamp>`
     (never delete existing user worlds).
  4. `mkdir -p` destination directories as `shell` so `ext_data_rw` ownership is correct.
  5. Extract/push world folders safely using `--` / `./<world_id>` prefixing so world IDs starting
     with `-` (observed in real Bedrock saves!) cannot be parsed as shell/tar flags.
  6. Apply `chmod -R g+rwX` across restored directories so the game process can read/write saves.
  7. Verify post-restore world inventory count matches expected snapshot world count.

### `FR-13` — Cross-Version `MinimumCompatibleClientVersion` Downgrade Guard (`CL-05`, `#63`)
- Before restoring or exporting `.mcworld` archives where the target Bedrock version is known
  (via `doctor` or explicit `--target-version`), compares each world's parsed
  `MinimumCompatibleClientVersion` against the target client version.
- Blocks accidental newer-to-older restores and exports with a clear parent-friendly error
  explaining which world(s) require a newer Minecraft build, unless the parent passes an explicit
  override flag (`--allow-downgrade`), logging the override in the operation summary.

### `FR-14` — Point-in-Time Rewind & Unused `"My World"` Clutter Analysis
- **Rewind:** Restore either the full Library or a single chosen World ID from any historical
  snapshot (local or ADB destination), rotating the current state first so even a rewind is
  reversible.
- **Clutter analysis:** Read-only 6-flag `analyze_clutter()` engine flagging `default_name`
  (`"My World"` / default placeholders), `blank_name`, `duplicate_name`, `missing_level_dat`,
  `corrupt_level_dat`, and `tiny_save`, plus unreadable world directory inspection reported without
  crashing and sorted deterministically by `world_id` (while `find_prunable_worlds()` sorts
  pruning candidates by byte size, `LastPlayed` timestamp, and `world_id`) — **never auto-deletes**.

### `FR-15` — Criterion `(c)` In-Game Load Verification Receipt (`confirm-load`)
- Generates a structured restore checklist listing every restored World ID, `LevelName`, snapshot
  ID, and integrity status.
- Provides `confirm-load` (CLI & Web UI) allowing the parent to mark each world (or record batch
  verification with crash count) as **opened and loaded in Minecraft without crashing**, persisting a
  dated JSON receipt under `vault/receipts/` containing checksum match status, inventory match
  count, and load-verified status.
- Explicitly distinguishes **checksum verified** from **Criterion `(c)` satisfied** — matching
  hashes alone never report Criterion `(c)` as passed.

### `FR-16` — Dual User Interfaces: Scriptable CLI & Localhost Parent Web Companion
- **CLI (`worldchest`):** Subcommands for `init`, `status`, `consent` (`--adult --guardian <label>` |
  `--revoke`), `scan` (including `"My World"` clutter flags and `skipped_by_category` preview),
  `backup` (`--note`, repeatable `--world-id`), `snapshots`, `verify` (`--all`), `receipts`,
  `import-mcworld`, `export-mcworld` (optional `--target-version`, `--allow-downgrade`), `restore`
  (alias `rewind`, override flag `--allow-downgrade`), `audit` (`FR-17`), `diff` (`FR-18`),
  `doctor`, `pair`, `confirm-load`, and `serve`. Every command supports human-readable output and
  `--json`.
- **Parent Web Companion (`worldchest serve`):** Localhost-only (`127.0.0.1`) HTTP UI requiring no
  external assets/CDNs or runtime dependencies. Exposes plain-language parent workflows for:
  `18+` consent, Vault setup, Scan/Backup (with selective world filter), Snapshots & Rewind (with
  whole-vault verification), `.mcworld` Import/Export, Android ADB `doctor`/`pair`/Backup/Restore,
  Clutter review, Library Readiness Audit (`FR-17`), Snapshot Diff (`FR-18`), and `confirm-load`
  receipt checklist.

### `FR-17` — Read-Only Library Readiness & Bedrock `27.0` Version Audit (`v0.2.0`; `CL-05(c)`, `#63`, `#32`)
- Provides a strictly read-only, zero-network audit via `worldchest audit --folder|--adb|--snapshot [--target-version <ver>]`
  and `POST /api/audit`, automating the `CL-05(c)` / `#63` / `#32` library-readiness inventory
  check (including ahead of Bedrock `27.0` `Compact Block Storage`).
- Reports structured, de-identified aggregate diagnostics:
  - **Size buckets:** `<4_gb`, `4_to_10_gb`, `10_to_25_gb`, and `gt_25_gb`.
  - **Substitute-limit flags:** `exceeds_android_25mb_autobackup`, `exceeds_realms_3_slot_trial`,
    and `exceeds_4gb_cloud_cap`.
  - **Version & risk distributions:** `min_version_distribution`, `last_opened_version_distribution`,
    `experimental_world_ids`, compatibility assessment against optional `--target-version`, and
    6-flag clutter summary (`FR-14`).
- Mutates zero source worlds, sends zero telemetry, and creates zero snapshots; snapshot-backed
  audits obey initialized-vault active-consent gating (`ADR-001`).

### `FR-18` — Read-Only Snapshot Comparison / Rewind Diff (`v0.2.0`; `#38`, `#52`)
- Provides a strictly read-only comparison between two vault snapshots via
  `worldchest diff --from <id> --to <id>` and `GET /api/snapshots/diff?from=<id>&to=<id>`.
- Reports per-world categorization (`added`, `removed`, `modified`, `unchanged`), byte/file/LDB
  deltas, changed file counts computed via SHA-256 content hash comparison, and `LevelName` /
  `MinimumCompatibleClientVersion` changes so parents can verify what changed before rewinding.
- Reads vault manifests strictly under initialized-vault active-consent gating (`ADR-001`) and
  mutates zero files.

### `FR-19` — Guided On-Device Android Wireless Debugging Pairing & Loopback Transport (`v0.3.0`; `CL-12`)
- Provides a standalone Android app (`com.combsmith.worldchest`, Java 17, `minSdk 30`, `targetSdk 36`)
  that pairs directly with the device's own `adbd` over `127.0.0.1` Wireless Debugging using
  `MuntashirAkon/libadb-android:3.1.1` (dual-licensed `GPL-3.0-or-later OR Apache-2.0`, elected
  under `Apache-2.0`; **note transitive `LGPL-3.0` dependency `spake2-android:2.2.1` tracked under
  `#57` before proprietary Play Store distribution**) — **zero external `Shizuku` APK and no
  computer required for daily backups**.
- Uses `AdbMdns` (`adb-tls-pairing` and `adb-tls-connect`), requests the Android 13+ `POST_NOTIFICATIONS`
  runtime permission for the inline 6-digit `RemoteInput` pairing notification, and falls back
  gracefully to manual in-app `host/port/code` fields when notification permission is denied.
- Detects `Application` vs `External` storage mode via `doctor()` and warns parents explicitly
  before changing the setting that Bedrock `1.26.71.1` does **not** move pre-existing `Application`
  worlds (`/data/user/0/com.mojang.minecraftpe/games/...`) into `External` storage.
- Copies worlds only while Minecraft is stopped: if it is running, the app asks the parent to
  Save & Quit and confirm before closing it, waits for the process to exit, and discards the copy
  if the game was reopened during the backup. Every ADB read has a deadline, so a dropped
  connection fails with an error instead of hanging.

### `FR-20` — User-Selected Cloud / Storage Target Configuration (`v0.3.0`; `CL-13`, `CL-14`)
- Lets the parent pick the backup vault destination during setup via a pluggable `StorageTarget`
  interface (Android `ACTION_OPEN_DOCUMENT_TREE` persistent URI permission via `DocumentFile` /
  `ContentResolver`; local directory target for JVM/desktop; future Google Drive `drive.file` and
  iOS `UIDocumentPickerViewController([.folder])` security-scoped bookmark).
- Stores zero world files on CombSmith servers and enforces explicit adult guardian consent before
  scanning, backing up, verifying, exporting, or restoring.

### `FR-21` — Cross-Platform Java/Python `v1` Vault Schema Parity (`v0.3.0`)
- Android Java engine implements byte-compatible `v1` vault schemas (`vault.json`,
  `blobs/<first2>/<sha256>`, `snapshots/<id>.json`, `receipts/<id>.json`) matching Python
  `WorldChest v0.2.0`, so vaults written on Android can be verified, audited, diffed, and restored
  by the Python CLI/Web companion (and vice versa).
- Enforces the same `BrandCompliance` disclosures, `ADR-003` user-content-only filter (skipping
  crash/lock/Mojang proprietary files), bounded little-endian `level.dat` NBT parser, 6-flag
  clutter analysis, `MinimumCompatibleClientVersion` downgrade guard, SHA-256 + MD5 dual hashing,
  and Android 14–16 `fuse-bpf` `games_pre_worldchest_<ts>` non-destructive restore sequence.

### `FR-22` — App `FileProvider` `.mcworld` Export & Restore Helper (`v0.3.0`)
- Declares `<queries><package android:name="com.mojang.minecraftpe" /></queries>` in
  `AndroidManifest.xml` for Android 11+ (`targetSdk=36`) package visibility, and exports a single
  world from any vault snapshot as a sanitized `.mcworld` archive served through
  `androidx.core.content.FileProvider` (`content://com.combsmith.worldchest.fileprovider/exports/<name>.mcworld`)
  with `FLAG_GRANT_READ_URI_PERMISSION`, satisfying Minecraft Bedrock's `PatternMatcher{GLOB: .*\.mcworld}`
  intent filter. The parent picks the snapshot and then the world.
- "Restore Latest Snapshot" never falls back silently: when any snapshot manifest is unreadable, the
  app names the damaged backups. Every restore requires confirmation, and a restore that fails moves
  the original library back.

---

## Part C — Non-Functional Requirements (`NFR-01` – `NFR-10`)

## 5. Non-Functional Requirements

| ID | Category | Requirement |
|---|---|---|
| `NFR-01` | Runtime simplicity | **Zero external runtime dependencies** — pure Python `3.12+` standard library (`argparse`, `hashlib`, `http.server`, `json`, `pathlib`, `struct`, `subprocess`, `tarfile`, `zipfile`, etc.). |
| `NFR-02` | Privacy & zero telemetry | **Zero** child PII, zero analytics beacons, zero phone-home requests, and zero uploads to any CombSmith server inside `v0.1.0`; delegates at-rest encryption to OS full-disk encryption (FileVault, BitLocker, LUKS) or `rclone crypt`. |
| `NFR-03` | Safety & atomicity | Non-destructive atomic file operations everywhere: temp-file + `os.replace` writes; backup rotation (`games_pre_worldchest_<ts>` / `<dir>_pre_worldchest_<ts>`); **never** invoke `rm -rf` or unlink pre-existing user world directories. |
| `NFR-04` | Security & injection defense | Strict defenses against path traversal, Zip-Slip, symlink following, compression bombs, NBT depth/payload bounds, leading-`-` world-ID flag injection (`--` / `./<id>`), and command injection (list-form `subprocess.run`, zero `shell=True`, validated ADB endpoints/serials); MD5 computed strictly via `hashlib.md5(..., usedforsecurity=False)` for legacy/sync parity only. |
| `NFR-05` | Web companion hardening | `worldchest serve` binds **only** to `127.0.0.1` (refuses `0.0.0.0` / non-loopback by default), validates `Host` and `Origin` headers, enforces per-session CSRF tokens on all state-changing `POST` requests, escapes all rendered HTML/JSON, and sets strict `Content-Security-Policy` headers (`default-src 'self'`). |
| `NFR-06` | Accessibility, brand & testability | Parent Web UI conforms to **WCAG 2.1 AA** (semantic landmarks, keyboard navigation, visible focus rings, `>= 4.5:1` contrast, proper `<label>`/`aria-*` bindings), exposes stable `data-testid` attributes for automated DOM/E2E verification, and carries automated brand, disclaimer, publisher, and direct-contact assertions. |
| `NFR-07` | Automated test coverage | `>= 90%` automated branch test coverage across `src/` (enforced once the package lands, per org TDD rule). |
| `NFR-08` | Static & security hygiene | Zero linter (`ruff`), typechecker (`mypy`), Sonar, CodeQL, or Gitleaks findings on commit. |
| `NFR-09` | Offline deterministic tests & streaming dedup | Full unit + integration test suite executes deterministically offline with no network access and no physical phone (using synthetic binary `level.dat` fixtures, synthetic `.mcworld` zips, and mocked ADB runners), verifying bounded-memory streaming hashing and LevelDB `.ldb` deduplication efficiency. |
| `NFR-10` | Usability & exit codes | Plain-language, parent-friendly error messages with actionable next steps (never raw Python tracebacks in normal mode) and stable non-zero exit codes / structured JSON error objects under `--json`. |

---

## Part D — Integrated Post-Gate Architectural & Legal Decisions (`CL-12` – `CL-14`)

## 6. Decisions Accepted Into Product PRD `v2.0` & `architecture.md` (`2026-12-25`)

- **`CL-12` — Device-Access Tier Strategy (`#25`, `#57`):** `v0.1.0` elevates the **Desktop/USB/Wireless-Debugging ADB Companion**, **local/iOS `Files` folder tier**, and **`.mcworld` share-sheet baseline** to first-class guaranteed tiers so families are never dependent solely on `RikkaApps/Shizuku` (dormant since `v13.6.0`, broken on Android 17 `#2180`). Selection between embedded `libadb-android` (Apache-2.0/GPL-3.0+ dual-licensed, unaudited) vs external Shizuku for a future on-device Android app — plus Google Play self-ADB review, Android 17 `ACCESS_LOCAL_NETWORK` permissions, and Google loopback-ADB restriction issue `526109803` — is documented in `architecture.md` and informed by `EFR-3`'s `pairing_complete_at` metric.
- **`CL-13` — Minors' Data & State-Law Compliance Architecture (`#43`):** `v0.1.0` avoids hosted minor-data custody entirely: adult-only `18+` local consent ledger (`FR-02`), parent-owned storage (`FR-03`), and zero server uploads (`NFR-02`). Before any hosted backend or mobile app-store release ships, a mandatory legal/engineering gate must satisfy **COPPA**, **GDPR-K**, **Texas SB 2420** (in effect), and **California AB 1043** (effective `2027-01-01` OS age-signal actual-knowledge rules).
- **`CL-14` — Version Definition & Deduplication Economics (`#52`):** `"A version"` is formally defined as one immutable, content-addressed **snapshot** created on backup, `.mcworld` import, or pre-restore rotation (`FR-06`, `FR-07`). Immutable LevelDB `.ldb` SSTables are deduplicated by SHA-256 across snapshots in parent-owned storage (`Google Drive` / `OneDrive` / `iCloud` / local disk / `rclone`). Benchmarking hosted R2/B2 storage cost against the 232-world archive for a ~$5/mo Family plan stays in the post-gate commercial backlog.

---

## Part E — Active Evidence Programme Requirements (`EFR-1` – `EFR-8`)

## 7. Evidence Programme Requirements (`EFR-1` – `EFR-8`)

*All `v1.0` (`2026-10-21`) Evidence Programme requirements are preserved below with `CL-01`–`CL-11` applied (`2026-12-25`). Current status per item lives in `brief.md §6` and `_bmad-output/evidence/*.md`.*

### `EFR-1` — Fake Door on `https://worldchest.combsmith.com/` *(prev. `FR-1`; `Story #10`; `CL-01`, `CL-03`, `CL-08`)*
The Decider publishes a Fake door for the planned ~$5/mo Family plan at `https://worldchest.combsmith.com/` and measures visitors and adult Waitlist sign-ups (`fake-door.md`).
- **Pre-registration:** Conversion threshold, minimum visitor floor, test window (**late-Dec 2026 / Jan 2027 post-holiday upgrade window**, replacing rejected `CL-16`), analytics provider (`GA4 G-RKM2V4WQ9D`), retention period, privacy wording, and primary `SM-2` `channel` tag are frozen and dated before the first visitor.
- **Copy (`CL-08`):** Frames corruption-free, load-verified whole-library backup & rewind; explains why OS phone-switch / 25 MB Android Auto Backup fail when the old device is lost or broken and why Realms' 3-slot trial doesn't preserve a whole local library.
- **Compliance (`CL-03`):** Passes `brand-checklist.md` — `WorldChest`, secondary-only `"Minecraft"`, full official Disclaimer, publisher `CombSmith LLC`, direct contact `support@combsmith.com`.
- **Adult-only & minimal data:** Required `18+` parent/guardian checkbox *before* email input; children must not submit their email; no payment; stores only email + UTC timestamp (no analytics linkage, no child data); optional anonymous `channel` tag (`direct`, `owner_channel`, `recovery_guide` `#64`).
- **Out of Scope:** Pricing experiments beyond ~$5/mo; paid ads ($0 ceiling).

### `EFR-2` — Parent Interviews *(prev. `FR-2`; `Story #11`; `CL-07`)*
Five adult parents of Bedrock players (~7–15), recruited **incident-blind** from the owner's own network, interviewed in person by the owner, **$0 compensation** (`interviews.md`).
- Five dated offline records; **only aggregated, de-identified counts** published in `interviews.md`.
- Core `SM-1` check: lost-World or device-change incident in the last 12 months (`yes/no`).
- Added fields (`CL-07`): (a) incident cause (`planned upgrade`, `broken/lost device`, `bad update`, `accidental delete`); (b) free substitutes tried (`OS phone-switch`, `Realms 30-day trial`, `manual copy`, `third-party app`, `nothing`); (c) optional `Settings > Storage` read-off (`total worlds`, `worlds that matter`, `<4 / 4–10 / 10–25 / >25 GB`, `Application` vs `External`).
- **Out of Scope:** Interviewing children; surveys; compensation.

### `EFR-3` — Shizuku Hallway Test *(prev. `FR-3`; `Story #12`; `CL-06`)*
Three Non-technical adult parents follow frozen `onboarding-script.md` `v1.0` unaided on their own Android 11+ phone (`hallway.md`).
- **Pinned install source (`CL-06`):** `Google Play Store — Shizuku (Rikka)`; record exact version.
- **Shared pairing metric (`CL-06`):** Record `pairing_complete_at` separately from `"Shizuku is running"` so timing applies to both Shizuku and embedded `libadb-android` (`CL-12`).
- **Supervision & storage (`CL-06`):** Record Google Family Link supervision (run >= 1 attempt on a supervised child device operated by the parent if available) and post-timer Bedrock `File Storage Location` (`Application` vs `External`).
- Record OEM, model, Android version, mode (`computer-free` vs `computer-assisted`), elapsed time, stopped step, and confirmed full device restoration (`Developer options` off, pairing removed, Shizuku uninstalled if newly installed).
- **Strict hands-off (`SM-C3`):** Only unaided `computer-free` completions count toward `SM-3` (`>= 2 of 3`).

### `EFR-4` — Share-Sheet Round Trip & Compatibility Matrix *(prev. `FR-4`; `Story #13`; `CL-04`, `CL-05`, `CL-09`)*
One-working-day spike (`share-sheet.md`); unfinished items recorded as `"not shown"`.
- **Pinned version (`CL-04`):** Minecraft Bedrock **`>= 26.70`** (fixes `MCPE-227874` and save-on-suspend bugs).
- Export & re-import `.mcworld` on Android 15 and household iPad/iPhone; verify imported world loads in-game.
- **Added checks inside 1-day box (`CL-05`):** (a) iOS `Files` (`On My iPad/iPhone > Minecraft > games > com.mojang > minecraftWorlds`) whole-folder copy/restore (`#24`); (b) newer-to-older `.mcworld` cross-version test if builds differ (`#63`); (c) 30-min NBT desk read of `MinimumCompatibleClientVersion` across the 232-world POC archive (`#63`).
- **`ALLOW_BACKUP` desk check (`CL-09`):** 10-min `adb shell dumpsys package com.mojang.minecraftpe` + Google One device-backup check recorded before finalizing `EFR-1` copy.
- **Rejected (`CL-15`):** Dedicated Fire OS → Android 16 Alexa Tablet migration hardware test.

### `EFR-5` — EULA & Usage Guidelines Read *(prev. `FR-5`; `Story #9`; `CL-02`, `CL-03`)*
Dated note in `eula-note.md` quoting verbatim clauses read `2026-12-25`, verdict (`unclear`), paste-ready inquiry to Mojang (`https://help.minecraft.net/` or `https://aka.ms/mc-partnerships`) awaiting owner send, send/reply tracking block, and $0 counsel ceiling.
- **Bounded `unclear` exit rule (`CL-02`):** Because Mojang's Guidelines omit companion backup tools and state Mojang cannot advise on specific projects, an `"unclear"` desk verdict + unanswered written inquiry does **not** deadlock graduation provided: (a) no objection/takedown is received from Mojang, (b) backups copy **only** user-created World save data (enforced by `FR-05`), and (c) full `CL-03` brand/publisher/contact disclosures are applied (`FR-01`, `EFR-6`).

### `EFR-6` — Brand Compliance Carried Forward *(prev. `FR-6`; `Story #8`; `CL-03`)*
Every published page, handle, listing, Discussion comment, social post, CLI/Web surface, and evidence doc passes `brand-checklist.md`: `WorldChest` naming rule, full official Disclaimer, `CombSmith LLC` publisher disclosure, direct contact `support@combsmith.com`, zero Mojang assets, and user-created-world scope.

### `EFR-7` — Mojang Native-Backup & Platform Watch *(prev. `FR-7`; `Story #14`; `CL-10`)*
Time-boxed watch in `mojang-watch.md` (Check #1 completed `2026-12-25`; Check #2 due immediately before Story `#15` decision comment).
- Tracks `feedback.minecraft.net` threads, Bedrock release notes (`26.40`/`26.43` paused Windows 4 GB cloud sync, `26.70`, Preview `27.0.22`), Minecraft Education OneDrive Cloud Update (`1.21.03`/`1.21.93`), cross-platform OS transfer APIs, `RikkaApps/Shizuku` dormancy, `libadb-android` activity, and Google loopback-ADB issue `526109803`.
- Triggers a `"no"` **only** if Mojang ships/announces automatic whole-Library mobile backup with versioned restore (a single-world export button is not a `"no"`).

### `EFR-8` — Results Into Brief & Discussion `#6` *(prev. `FR-8`; `Story #15`)*
Roll all 5 rows into `brief.md §6` and post a summary comment on worldchest Discussion `#6` against Graduation criteria `(a)`, `(b)`, `(c)`, `EFR-5` bounded exit (`CL-02`), and `"say no"` conditions. Criterion `(c)` is now directly testable via `WorldChest v0.1.0` + `confirm-load` (`FR-15`); commercial hosted-plan `build` approval still waits until `(a)`, `(b)`, `(c)`, `EFR-5`, and `EFR-7` Check #2 are explicitly recorded.

---

## Part F — Constraints, Non-Goals, Metrics, Open Questions & Assumptions

## 8. Constraints & Guardrails

- **Privacy:** Zero child data in repo, `v0.1.0`, or Evidence Programme. Fake door collects adult
  email + timestamp only (`EFR-1`). `interviews.md` holds aggregate counts only (`EFR-2`).
- **Device safety:** `EFR-3` modifies nothing inside Minecraft and restores tester phones fully.
  `v0.1.0` never deletes pre-existing user world directories (`NFR-03`).
- **Brand & IP:** Full `CL-03` compliance everywhere (`FR-01`, `EFR-6`). User-created worlds only (`FR-05`).
- **Evidence cost:** $0 ads, $0 compensation, $0 counsel for `EFR-1`–`EFR-7`.

## 9. Explicit Non-Goals (Out of Scope for `v0.1.0` & `v0.2.0`)

- **Hosted CombSmith cloud backend / user accounts / R2 or B2 multi-tenant storage** (gated on
  commercial evidence + `CL-13` COPPA/GDPR-K/TX SB 2420/CA AB 1043 legal review).
- **Payment processing, subscriptions, or billing** (no Family-plan charges).
- **Mobile app-store listings or APK/IPA publication** (Google Play / Apple App Store).
- **On-device Android Shizuku / `libadb-android` background service** (`CL-12` post-gate choice).
- **Copying, unlocking, or redistributing Marketplace content, add-ons, or Mojang binaries** (`FR-05`).
- **Java Edition** and **Minecraft Education classrooms** (`CL-11`, retired `2026-12-25`).
- **Dedicated Fire OS → Android 16 Alexa Tablet migration hardware test** (`CL-15`, rejected `2026-12-25`).
- **Pre-mid-December 2026 Fake Door launch target** (`CL-16`, rejected `2026-12-25`).
- **Automatic deletion of player worlds** (clutter analysis in `FR-14` is strictly read-only).

## 10. Success Metrics & Counter-Metrics

### Product MVP (`v0.1.0`) Metrics
- **PM-1 End-to-end restore integrity:** `100%` of synthetic & local/mocked-ADB restore tests pass
  SHA-256 + MD5 verification, inventory count match, and non-destructive rotation (`FR-06`, `FR-08`, `FR-10`, `FR-12`).
- **PM-2 Deduplication efficiency:** Repeated snapshots with unchanged `.ldb` files write `0` new
  blob bytes for unchanged SSTables (`FR-06`, `FR-07`).
- **PM-3 Security & accessibility bar:** Zero Zip-Slip/bomb/flag-injection/CSRF regressions; WCAG
  2.1 AA audit clean on `worldchest serve`; `>= 90%` test coverage (`NFR-04`–`NFR-08`).
- **PM-4 Criterion `(c)` readiness:** `confirm-load` receipt cleanly distinguishes checksum pass
  from verified in-game load (`FR-15`).

### Evidence Programme Metrics (Primary, Secondary & Counter-Metrics)
- **SM-1 Incident rate in interviews (`EFR-2`):** Target `>= 3 of 5` parents describing a
  lost-World or device-change incident in the last 12 months (`brief.md §7a`).
- **SM-2 Fake-door conversion (`EFR-1`):** Adult Waitlist sign-ups / unique sessions on the
  pre-registered primary `channel` meeting both the pre-set Conversion threshold and minimum
  visitor floor (`brief.md §7a`).
- **SM-3 Shizuku setup feasibility (`EFR-3`):** Target `>= 2 of 3` unaided **`computer-free`**
  completions (`brief.md §7b`). `computer-assisted` reported separately.
- **SM-4 Legal verdict recorded (`EFR-5`, `CL-02`):** Dated `eula-note.md` (`unclear`, `2026-12-25`)
  + Mojang written inquiry sent. Under `CL-02`, `"unclear"` with no Mojang objection satisfies the
  bounded exit gate when `FR-05` user-content-only scope and `CL-03` disclosures are enforced.
  `"Prohibited"` or takedown remains a hard `"no"`.
- **SM-5 Share-sheet round trip (`EFR-4`):** Dated export/re-import/load result on Android 15 and
  iOS (Bedrock `>= 26.70`), plus `CL-05` / `CL-09` checks.
- **SM-6 Programme elapsed time (`EFR-8`):** Working days from first live field test to Story `#15`
  decision comment (target: ~5 working days of human test execution).
- **SM-C1 Waitlist size (counter-metric):** Do not chase raw list size via urgency copy or dark
  patterns; rate vs pre-set threshold governs `SM-2`.
- **SM-C2 Lines of product code written (counter-metric — updated `2026-12-27`):** Historical
  pre-code freeze lifted for the Local-First & Parent-Owned-Storage `v0.1.0` MVP, `v0.2.0`
  hardening/audit/diff release, and `v0.3.0` Epic 9 Android prototype (`com.combsmith.worldchest`,
  authorized `2026-12-27`). Still strictly **0 lines** of hosted cloud backend, telemetry, billing,
  or public app-store submission code until commercial/legal gates close (`CL-13`, `#57`).
- **SM-C3 Participant hand-holding (counter-metric):** Coaching during `EFR-3` invalidates that
  attempt's unaided count.

## 11. Open Questions

1. **Conversion threshold & visitor floor (`EFR-1`):** Must be set and dated in `fake-door.md` before first visitor.
2. **GA4 `G-RKM2V4WQ9D` retention / cookie notice & waitlist provider (`EFR-1`):** Freeze in `fake-door.md` before launch.
3. **Physical `EFR-4` results:** iOS `Files` whole-folder capability (`#24`) and Android 16 vs iOS Bedrock `>= 26.70` cross-version result (`#63`). (`ALLOW_BACKUP` / `dataExtractionRules` check `CL-09` recorded `2026-12-27` in `share-sheet.md`.)
4. **Mojang written inquiry response (`EFR-5`):** Owner sends `eula-note.md` draft; track reply or non-response.
5. **Post-decision incumbent watch (`EFR-7`):** Does watching stop at Story `#15` or continue if re-parked?
6. **Future hosted-plan & store-release decisions (`CL-12`, `CL-13`, `CL-14`):** `libadb-android:3.1.1` security audit + transitive `LGPL-3.0` (`spake2-android:2.2.1`) compliance/replacement + Google Play self-ADB review (`#57`; `ADR-008` selected embedded `libadb-android` with USB/`WebUSB` fallback for the `v0.3.0` Android build); full legal counsel review for COPPA / GDPR-K / TX SB 2420 / CA AB 1043 (`2027-01-01`); hosted R2/B2 unit economics vs BYOS-only forever.
7. **232-world archive `MinimumCompatibleClientVersion` scan (`CL-05(c)`):** Run offline once owner connects the archive to `worldchest audit --folder` (`FR-17`) or `worldchest scan`.

## 12. Assumptions Index

- Parents will pay ~$5/mo for a future hosted Family plan (`brief.md §6 row 1`; untested until `EFR-1`).
- Mojang ships no automatic whole-Library mobile cloud backup within ~18 months (`brief.md §6 row 5`; Check #1 clear as of `2026-12-25`).
- The POC Include/skip file set (`FR-05`) generalizes beyond Galaxy S22 → S24 (n=1 firsthand proof; requires physical multi-device confirmation via `EFR-4` + Criterion `(c)` receipt).
- Android 14/15 `fuse-bpf` `ext_data_rw` rotation + `g+rwX` restore flow works across major OEMs (Pixel, Samsung) when Bedrock uses `External` storage.
- `Non-technical parent` means an adult who has never enabled Developer options or used ADB.
- `Recent incident` in `EFR-2` means within the last 12 months; interviews draw from owner's network ($0 ceiling).
- `Shizuku` wireless-debugging onboarding (`EFR-3`) is reversible with no data risk; Play Store Rikka build pinned (`CL-06`).
- `EFR-1` organic traffic uses owner channels ($0 ad budget); visitor = unique session; no counsel review of adult waitlist email notice.
- `EFR-5` legal gate has a $0 counsel ceiling (desk read + one written inquiry).
- Local-first Python `3.12+` stdlib CLI + `127.0.0.1` web companion runs comfortably on parent Windows/macOS/Linux/Chromebook machines without requiring Docker or Node.
