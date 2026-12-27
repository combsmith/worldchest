---
artifact: architecture
project: worldchest
version: 0.3.0
status: in-progress
last_updated: 2026-12-27
---

# Architecture Specification — WorldChest (v0.1.0 baseline → v0.2.0 hardening → v0.3.0 Android companion)

> NOT AN OFFICIAL MINECRAFT PRODUCT. NOT APPROVED BY OR ASSOCIATED WITH MOJANG OR MICROSOFT.

**Secondary title:** WorldChest — backup, restore, and version history for Minecraft Bedrock worlds
**Publisher:** CombSmith LLC · **Direct contact:** `support@combsmith.com` · **Canonical URL:** `https://worldchest.combsmith.com/`
**Target runtime:** Python 3.12 (zero third-party runtime dependencies)

---

## 1. Architectural Scope & Design Goals

This architecture specifies the **v0.1.0 Local-First & Parent-Owned Storage MVP** for WorldChest. It implements the technical core validated by the repository's n=1 migration POC (232 Bedrock worlds migrated Galaxy S22 → Galaxy S24 with crash-free, checksum-verified restoration) while eliminating CombSmith server custody of minors' data during pre-commercial validation.

It resolves deferred architecture decisions carried from `_bmad-output/evidence/change-list.md` for local-first v0.1.0:
- **`CL-12` (device access tier):** Supports `.mcworld`, local/iOS `Files` directories, and direct Android `ADB` (USB and Wireless Debugging) without depending on the dormant external `RikkaApps/Shizuku` APK (`v13.6.0`, May 2025).
- **`CL-13` (minors' data & legal posture):** Enforces a local parent-only guardian consent gate and zero CombSmith custody of world files.
- **`CL-14` (storage & versioning engine):** Uses a content-addressed SHA-256 blob vault exploiting Minecraft Bedrock LevelDB immutable `.ldb` SSTables for multi-version deduplication inside parent-owned storage.

Non-goals for v0.1.0 and v0.2.0: CombSmith-hosted cloud storage, telemetry, user accounts/billing, Android/iOS native store apps, automatic background scheduling on mobile, Java Edition worlds, and copying proprietary Mojang/Marketplace assets. (`v0.3.0` adds the local-first Android companion under `ADR-008` while keeping zero CombSmith cloud custody, telemetry, billing, and public Play Store submission gated on `#57` and `CL-13`.)

> **v0.2.0 Hardening, Vault Audit & Migration Readiness Addendum (`2026-12-26`).** Builds on the
> `v0.1.0` baseline shipped `2026-12-26` to close Issue `#69` and deferred PR `#71` review items
> (`PRRT_kwDOVRefZM7JJO6s`, `PRRT_kwDOVRefZM7JJO6b`), complete `FR-05`/`FR-07`/`FR-08`/`FR-11`/`FR-13`/`FR-14`
> parity, and add read-only `FR-17` (Library Readiness Audit) and `FR-18` (Snapshot Comparison /
> Rewind Diff). Zero cloud, telemetry, billing, or third-party runtime dependencies are introduced,
> and no `CL-13` commercial gate is lifted.

---

## 2. Architecture Decision Records (ADRs)

### ADR-001: Local-First & Parent-Owned Vault Storage

- **Status:** Accepted (`2026-12-25`)
- **Context:** Kids' Minecraft Bedrock world saves may contain user-generated text, signs, books, coordinates, player names, or screenshots treated as minors' data under COPPA, GDPR-K, Texas SB 2420, and California AB 1043 (effective `2027-01-01`). Storing world saves on CombSmith-operated servers triggers verifiable parental consent, age-signal handling, data-residency, and breach-liability obligations before product-market fit is proven. Custom cryptographic schemes also introduce severe key-loss and implementation risk for non-technical parents.
- **Decision:**
  1. WorldChest v0.1.0 operates **100% locally** on a parent-controlled computer, writing vaults solely to a local directory chosen by the parent (which the parent may optionally sync to their own drive or encrypted backup target).
  2. **Zero CombSmith server custody:** WorldChest makes no outbound network calls, ships no telemetry/analytics SDKs, and never transmits world files or child identifiers to CombSmith LLC.
  3. **Parent-only guardian consent model & initialized-vault read gating:** A versioned adult acknowledgement (`consent` in `vault.json`) records `guardian_confirmed_adult`, `guardian_label`, UTC `consented_at`, and `policy_version` — zero child names, ages, emails, or account identifiers. Every mutating or data-accessing operation (`scan`, `backup`, `import-mcworld`, `export-mcworld`, `restore`/`rewind`, and snapshot-backed `audit`/`diff`) fails closed with `ConsentRequiredError` (HTTP `403`) until valid adult consent exists. For vault reads:
     - **Uninitialized empty vaults** return `[]` for snapshot and receipt list reads.
     - **Initialized vaults** gate `list_snapshots`, `get_snapshot`, `verify_snapshot_integrity`, `verify_vault_integrity`, `list_restore_receipts`, and `get_restore_receipt` behind active consent (raising `ConsentRequiredError` / HTTP `403` when unconsented or revoked).
     - **`storage_summary`** exposes aggregate integer counts only (no world titles, IDs, or manifest details) when unconsented or revoked.
     - **Post-mutation receipt durability:** After a restore passes its pre-restore consent check and mutates the target, receipt persistence uses an internal `_consent_verified=True` handoff so a concurrent revocation mid-restore cannot strand an already-executed restore without a durable receipt.
     - **Concurrency serialization (`.vault.lock`):** A process-local `threading.RLock` combined with POSIX `fcntl.flock` on `.vault.lock` serializes `initialize`, `record_consent`, `revoke_consent`, and `confirm_worlds_loaded_in_game` against lost updates and consent/receipt races.
     - Parents may revoke consent at any time (`revoke_consent()`, CLI `worldchest consent --revoke`, Web `POST /api/consent` with `{"revoke": true}`), setting `"consent": null` while leaving existing snapshots intact.
  4. **Delegate at-rest encryption:** WorldChest does **not** implement custom encryption algorithms. Documentation directs parents to enable OS-level full-disk encryption (macOS FileVault, Windows BitLocker, Linux LUKS) or `rclone crypt` when syncing vault folders off-device.
- **Consequences:** Eliminates cloud hosting cost and server-side minor-data custody for v0.1.0 while keeping an explicit consent gate tested end-to-end. Off-device sync and automated cloud retention are deferred to parent-owned OAuth (`#52`) or post-gate hosted cloud (`#43`).
- **Alternatives Considered:** Hosted S3/R2/B2 backend (deferred pending `#43` legal/COPPA review); custom AES/Fernet vault encryption with parent passphrase (rejected: password recovery traps cause permanent world loss).

### ADR-002: Content-Addressed SHA-256 Vault with Dual-Hash Manifests

- **Status:** Accepted (`2026-12-25`)
- **Context:** Full Bedrock libraries routinely span 4–25+ GB across 100–300+ worlds. Minecraft Bedrock stores chunks in LevelDB, where completed SSTable files (`*.ldb`) are immutable once compacted; repeated whole-library snapshots re-read mostly identical bytes. Additionally, Google Drive and `rclone` commonly verify objects with MD5 checksums, whereas SHA-256 is required for collision-resistant content addressing.
- **Decision:**
  1. Store unique file payloads under `blobs/<first2>/<sha256>` (two-hex-character fan-out directory to avoid huge flat directories).
  2. Write blobs idempotently via a sibling temporary file, flush, and atomic `os.replace()` into place; skip copying if the target digest already exists and matches size. On POSIX hosts, anchor vault blob reads/writes through `dir_fd` + `O_NOFOLLOW` helpers in `vault/_dirfd.py` to eliminate the `_store_blobs` TOCTOU symlink-swap race.
  3. Record both `sha256` (canonical identity & integrity) and `md5` (computed strictly via `hashlib.md5(..., usedforsecurity=False)` for Google Drive / `rclone` parity) in every `snapshots/<id>.json` manifest entry.
  4. Track `total_bytes` (logical bytes in the snapshot), `newly_stored_bytes` (bytes of blobs newly added by this snapshot), and `deduplicated_bytes` (bytes reused from existing blobs) so parents see concrete LevelDB deduplication savings.
  5. **Single-manifest binding, streaming & selective snapshots (`v0.2.0`):** Load the snapshot manifest once and bind integrity verification and materialization to that same in-memory manifest (eliminating verify-vs-restore TOCTOU). Support chunked, path-backed streaming ingestion via `create_snapshot_from_paths` so multi-GB local libraries do not buffer full world payloads in memory, plus optional `world_ids` filtering for selective-world backups (`FR-07`).
  6. **Whole-vault integrity audit (`verify_vault_integrity()`, `FR-08`):** Beyond single-snapshot checks, verify all snapshots, validate `receipts/*.json` structure, and scan `blobs/` to flag missing, truncated, corrupt, orphaned, or misplaced blobs (`worldchest verify --all`).
- **Consequences:** Repeated snapshots store only changed SSTables, `MANIFEST-*`, `CURRENT`, `level.dat`, and metadata — keeping multi-version rewind compact. Both local bit-rot checks and external cloud sync parity work deterministically.
- **Alternatives Considered:** Per-snapshot ZIP archives (rejected: zero cross-version dedup, poor rewind economics); chunk-level CDC/rolling hashes (rejected for v0.1.0: unnecessary complexity when LevelDB `.ldb` files are already immutable).

### ADR-003: Codified User-Content-Only Include/Skip Policy

- **Status:** Accepted (`2026-12-25`)
- **Context:** Two independent constraints define the exact safe file set:
  1. **Technical crash prevention (232-world POC):** Copying device-specific or transient lock/cache files caused game crashes or corrupt restores in the S22 → S24 Smart Switch baseline. Specifically, `ud*.dat`, `minecraftpe/`, `archive.zip`, and `db/LOCK` must never be backed up or restored.
  2. **EULA & Usage Guidelines compliance (`eula-note.md`):** Mojang forbids commercializing or redistributing *"anything we've made"* including Marketplace content, add-ons, updates, and proprietary assets. WorldChest may back up **only** user-created local world save data (*"Your Content remains Your Content"*).
- **Decision:** Codify one pure deterministic filter module (`domain/filter.py`) shared by every adapter (`.mcworld`, filesystem, `adb`):
  - **Always skip (crash/transient):** `ud*.dat` (case-insensitive basename glob), `minecraftpe/` (any path segment), `archive.zip`, `db/LOCK` (and stray `LOCK` directly under `db/`).
  - **Always skip (EULA/proprietary):** `resource_packs/`, `behavior_packs/`, `skin_packs/`, `world_templates/`, `premium_cache/`, `persona/`, `treatments/`, and any `*.ent` entitlement file.
  - **Opt-in (default off, parent toggles explicitly):** `Screenshots/` and `custom_skins/`.
  - **Included (user save data):** `level.dat`, `level.dat_old`, `levelname.txt`, `world_icon.jpeg`, `world_behavior_packs.json`, `world_resource_packs.json` (lightweight user world-save reference metadata only; pack directories themselves are always excluded), and `db/` contents except `db/LOCK` (e.g., `*.ldb`, `*.log`, `CURRENT`, `MANIFEST-*`).
  - **Path normalization & safety:** Reject empty paths, NUL bytes, Windows drive prefixes, absolute paths, and `..` traversal segments prior to rule matching; normalize separators to POSIX `/`.
- **Consequences:** Single source of truth guarantees EULA safety and crash-free restores across all adapters. Each filter decision carries a structured category/reason (e.g., `crash_account_file`, `crash_settings_dir`, `excluded_archive`, `excluded_entitlement`, `excluded_mojang_asset`, `excluded_lock_file`, `unrecognized_path`) without bloating `snapshots/<id>.json`.
- **Alternatives Considered:** Adapter-specific exclude lists (rejected: drift risks accidentally backing up `*.ent` or restoring `db/LOCK`).

### ADR-004: Pure-Python Bedrock Little-Endian `level.dat` NBT Parser & Compatibility Guard

- **Status:** Accepted (`2026-12-25`)
- **Context:** Inspecting world titles (for `"My World"` clutter review) and client version compatibility (especially ahead of Bedrock 27.0 `Compact Block Storage` in Q1 2027) must not require native C extensions, JVM tools, or executing untrusted game binaries.
- **Decision:**
  1. Implement `domain/nbt.py` as a pure-Python Bedrock little-endian NBT parser handling:
     - 8-byte little-endian header: `struct.unpack_from("<II", data, 0)` yielding `(storage_version, declared_payload_length)`. Validate `len(data) >= 8` and `declared_payload_length <= len(data) - 8` (strict bounds check).
     - Tags `0..12`: `TAG_End (0)`, `TAG_Byte (1)`, `TAG_Short (2)`, `TAG_Int (3)`, `TAG_Long (4)`, `TAG_Float (5)`, `TAG_Double (6)`, `TAG_Byte_Array (7)`, `TAG_String (8)`, `TAG_List (9)`, `TAG_Compound (10)`, `TAG_Int_Array (11)`, `TAG_Long_Array (12)`.
     - Hard limits against malformed inputs: `MAX_PAYLOAD_BYTES` (16 MiB), `MAX_DEPTH` (64), `MAX_COLLECTION_LEN` (1,000,000 elements), UTF-8 decode with explicit error surfacing.
  2. Extract typed metadata (`LevelName` cross-checked against sibling `levelname.txt` with safe fallback when `level.dat` is missing/corrupt, `MinimumCompatibleClientVersion`, `lastOpenedWithVersion`, `LastPlayed`, `GameType`, `StorageVersion`, and experimental gameplay flags from the `experiments` compound exposed as `has_experimental_flags`).
  3. Implement `domain/compatibility.py` comparing `MinimumCompatibleClientVersion` integer tuples (e.g., `(27, 0, 22, 0, 0)`) against target Bedrock version tuples, returning `compatible`, `incompatible` (downgrade blocked unless parent explicitly acknowledges risk), or `unknown` (missing version data — soft warning). Reuse this guard before `.mcworld` export when `--target-version` is provided (blocked unless `--allow-downgrade`, `FR-13`).
  4. Implement the 6-flag `analyze_clutter()` analyzer (`default_name`, `blank_name`, `duplicate_name`, `missing_level_dat`, `corrupt_level_dat`, `tiny_save`) plus safe reporting of unreadable world directories so parents can review messy saves before backup or restore without auto-deletion (`FR-14`).
  5. Add two pure, zero-I/O read-only analysis modules (`v0.2.0`):
     - `domain/audit.py` (`FR-17`, `CL-05(c)`, `#63`, `#32`): computes size buckets (`<4_gb`, `4_to_10_gb`, `10_to_25_gb`, `gt_25_gb`), substitute caps (`exceeds_android_25mb_autobackup`, `exceeds_realms_3_slot_trial`, `exceeds_4gb_cloud_cap`), `min_version_distribution`, `last_opened_version_distribution`, `experimental_world_ids`, compatibility assessment, and clutter summary.
     - `domain/diff.py` (`FR-18`, `#38`, `#52`): compares two `SnapshotManifest` objects to emit added/removed/modified/unchanged worlds, byte/file/LDB deltas, changed file counts via SHA-256 content hash, and title / `MinimumCompatibleClientVersion` changes.
- **Consequences:** Zero external dependencies, deterministic fuzz/edge-case testability, and upfront protection against silent downgrade corruption across Bedrock releases.
- **Alternatives Considered:** Shelling out to a third-party NBT package (rejected: violates zero-runtime-dependency posture); parsing only `levelname.txt` (rejected: lacks `MinimumCompatibleClientVersion` and lags behind `level.dat` edits).

### ADR-005: Multi-Tier Adapters (`.mcworld`, Filesystem/iOS `Files`, Android `ADB`)

- **Status:** Accepted (`2026-12-25`)
- **Context:** Families operate across mixed Android, iOS, and desktop setups. Meanwhile `RikkaApps/Shizuku` has been dormant since `v13.6.0` (May 2025) with open Android 17 issues (`#2180`), and Android 14/15 `fuse-bpf` scoped storage imposes directory-creation quirks inside `Android/data/com.mojang.minecraftpe`. World folder IDs generated by Bedrock can also begin with `-` (e.g., `-abc123==`), which breaks naive shell commands via option injection.
- **Decision:** Provide three interchangeable adapter tiers behind clean Python protocols:
  1. **`.mcworld` ZIP Baseline (`adapters/mcworld.py`):** Single-world import/export hardened against Zip-Slip (`..`/absolute paths), symlink entries (`S_ISLNK` via `external_attr >> 16`), duplicate normalized entries, zip bombs (max entry count, max single-file bytes, max uncompressed total bytes, max compression ratio), and ADR-003 filtering.
  2. **Local / iOS `Files` Directory Adapter (`adapters/filesystem.py`):** Scans any local `minecraftWorlds/` path (including folders copied via iOS `Files > On My iPad/iPhone > Minecraft > games > com.mojang > minecraftWorlds` or a USB drive) via streaming folder inspection (`inspect_com_mojang_dir`) producing path-backed entries and `skipped_by_category` telemetry (counts and bytes per skip category) without buffering multi-GB libraries in RAM. Rejects symlinks escaping the root and surfaces unreadable world directories safely. Restores stage into a temporary sibling directory, verify copied files, rotate any pre-existing worlds directory non-destructively to `<dir>_pre_worldchest_<timestamp>` (never overwrite in place, never `rm -rf`), promote the staged directory atomically, record `staged_backup_path` in the receipt, and clean up staging artifacts on error.
  3. **Android `ADB` USB & Wireless Debugging Adapter (`adapters/adb.py`):** Avoids the dormant external Shizuku APK entirely. Uses `subprocess.run([...], shell=False)` with an injectable command runner for deterministic offline tests:
     - `doctor()` inspects `adb` availability, connected device state/model/Android release, `com.mojang.minecraftpe` package presence, `ALLOW_BACKUP`, and parsed `dataExtractionRules` from `dumpsys package com.mojang.minecraftpe` (exposed on `DeviceDiagnosis.data_extraction_rules`), and surfaces plain-English guidance for Samsung `Auto Blocker` and Google Family Link restrictions.
     - `pair(host_port, pairing_code)` wraps `adb pair` for 6-digit Wireless Debugging pairing (with validation on `host:port` and 6-digit numeric code).
     - **Android 14/15 `fuse-bpf` `ext_data_rw` safe restore sequence:** When restoring into `Android/data/com.mojang.minecraftpe/files/games`, WorldChest executes: (a) `am force-stop com.mojang.minecraftpe`, (b) non-destructively rotate any existing `files/games` to `files/games_pre_worldchest_<timestamp>`, (c) `mkdir -p` destination directories via `adb shell` (running under the `ext_data_rw` GID), (d) extract/transfer world directories safely using `--` / `./<world_id>` prefixing, (e) apply `chmod -R g+rwX` so the game process can read/write saves, (f) verify restored world inventory count, and (g) record `staged_backup_path` in the receipt.
     - **Safe `./<id>` handling:** Every world-relative path passed to remote `adb shell` tools or local operations prefixes leading-`-` IDs with `./` and passes `--` before positional paths so Bedrock IDs like `-9AbCdEf=` are never interpreted as flags.
- **Consequences:** Works immediately on desktop via USB or Wireless Debugging without external helper APKs, retains universal `.mcworld` fallback for iOS/unsupported devices, and stays resilient to `fuse-bpf` quirks and leading-`-` IDs.
- **Alternatives Considered:** Depending on external Shizuku APK (rejected: upstream dormancy + Android 17 breakage + extra parent setup step); destructive `rm -rf` + bulk `adb push` (rejected: risks partial data loss and `fuse-bpf` directory creation failures).

### ADR-006: Python 3.12 Zero-Runtime-Dependency Package with Hexagonal/DDD Layering

- **Status:** Accepted (`2026-12-25`)
- **Context:** Parents and auditors benefit from an easy-to-inspect, offline-capable codebase with minimal supply-chain surface and crisp separation between Bedrock domain rules, vault storage, device adapters, and user interfaces.
- **Decision:** Package WorldChest under `src/worldchest/` targeting Python `>=3.12` using **standard library only** at runtime. Enforce strict unidirectional dependencies:
  - `domain/` depends on stdlib only (pure functions & immutable data models).
  - `vault/` depends on `domain/` + stdlib.
  - `adapters/` depends on `domain/` + stdlib.
  - `app/service.py` orchestrates `domain/`, `vault/`, and `adapters/`.
  - `cli.py` and `web/` are thin driving adapters calling `app/service.py` and `brand.py`.
  - Dev-only test/lint tools (`pytest`, `pytest-cov`, `ruff`, `mypy`) stay strictly in optional dev dependencies.
- **Consequences:** Zero transitive runtime CVEs, straightforward unit testing via pure domain calls and injected fakes for `adb`, and clean future extraction of core logic or alternate UIs.
- **Alternatives Considered:** FastAPI/Flask + Pydantic runtime stack (rejected: unnecessary transitive dependencies for a local companion API); Electron desktop app (rejected: heavy bundle and Chromium attack surface for v0.1.0).

### ADR-007: Localhost Web Companion Security Hardening

- **Status:** Accepted (`2026-12-25`)
- **Context:** A local HTTP companion exposes filesystem and `adb` actions to the browser. Without strict controls, malicious websites visited in the same browser could mount CSRF or DNS-rebinding attacks against `localhost`, or clickjack the UI.
- **Decision:** Implement `web/server.py` over stdlib `http.server.ThreadingHTTPServer` with mandatory hardening:
  1. **Loopback bind only:** Bind strictly to `127.0.0.1` (or `localhost`; non-loopback and IPv6 bind addresses are refused — v0.1.0 rejects `0.0.0.0` / `::1` / LAN IPs).
  2. **Per-process CSRF token:** Generate a 32-byte CSPRNG token (`secrets.token_urlsafe(32)`) per server process, embed it in the rendered HTML bootstrap / meta tag on `GET /`, and require exact constant-time match (`hmac.compare_digest`) via `X-WorldChest-Token` on all mutating endpoints (`POST`).
  3. **Strict `Host` and `Origin` validation:** Allow only `127.0.0.1:<port>` (and `localhost:<port>` matching the bound port) in `Host`, rejecting unknown hosts (blocks DNS rebinding) and rejecting cross-origin `Origin` headers on mutating requests (`403 Forbidden`).
  4. **Security response headers on every response:**
     - `Content-Security-Policy: default-src 'self'; script-src 'self' 'nonce-<per-response>'` *(or inline script strictly with CSP nonce, no external CDNs, no `unsafe-inline` for scripts)*; `style-src 'self' 'unsafe-inline'` *(or nonce)*; `img-src 'self' data:`; `connect-src 'self'`; `frame-ancestors 'none'`; `base-uri 'none'`; `form-action 'self'`
     - `X-Content-Type-Options: nosniff`
     - `X-Frame-Options: DENY`
     - `Cache-Control: no-store`
     - `Referrer-Policy: no-referrer`
  5. **Request body size cap:** Reject oversized JSON bodies (`413 Payload Too Large`) and enforce upload cap on `.mcworld` imports.
  6. **Brand compliance enforcement:** `web/ui.py` renders constants from `src/worldchest/brand.py` so the official disclaimer, `CombSmith LLC`, and `support@combsmith.com` are permanently present and unit-tested.
- **Consequences:** Defends localhost users against CSRF, DNS rebinding, framing, caching leakage, and missing disclaimers with zero third-party middleware.
- **Alternatives Considered:** Unauthenticated `localhost` JSON API (rejected: trivially exploitable via browser CSRF/DNS rebinding); wildcard CORS headers (rejected: violates same-origin defense).

---

## 3. System Diagrams

### 3.1 Component Architecture (`flowchart LR`)

```mermaid
flowchart LR
  subgraph Interfaces["Driving Interfaces"]
    CLI["CLI (src/worldchest/cli.py)"]
    WebUI["Parent Browser UI (127.0.0.1)"]
    WebSrv["Hardened HTTP Server (web/server.py + CSRF/Host/Origin)"]
  end

  subgraph App["Application Layer"]
    Brand["Brand Constants (brand.py)"]
    Service["WorldChestService (app/service.py)"]
  end

  subgraph Domain["Domain Layer (Pure Python / Zero I/O)"]
    Models["Models & Contracts (domain/models.py)"]
    NBT["Bedrock LE level.dat Parser (domain/nbt.py)"]
    Filter["Include/Skip EULA Filter (domain/filter.py)"]
    Compat["Clutter & Version Guard (domain/compatibility.py)"]
    Audit["Readiness Audit Engine (domain/audit.py)"]
    Diff["Snapshot Rewind Diff (domain/diff.py)"]
  end

  subgraph Driven["Driven Adapters & Vault"]
    Consent["Adult Consent Gate & Lock (vault/consent.py)"]
    DirFD["POSIX dir_fd + O_NOFOLLOW (vault/_dirfd.py)"]
    Store["SHA-256 Blob Vault & Dual-Hash Manifests (vault/store.py)"]
    Mcworld[".mcworld Hardened ZIP Adapter (adapters/mcworld.py)"]
    FS["Local / iOS Files Adapter (adapters/filesystem.py)"]
    ADB["Android ADB USB/Wireless Adapter (adapters/adb.py)"]
  end

  subgraph Host["Parent-Owned Environment (Zero CombSmith Cloud)"]
    Disk["Encrypted OS Disk (FileVault / BitLocker / rclone crypt)"]
    Android["Android 11-15 Device (fuse-bpf / ext_data_rw)"]
    Archive["Local / iOS Files & .mcworld Archives"]
  end

  CLI --> Service
  CLI --> Brand
  WebUI -->|"HTTPS-less 127.0.0.1 + X-WorldChest-Token"| WebSrv
  WebSrv --> Service
  WebSrv --> Brand
  Service --> Consent
  Service --> Store
  Service --> Mcworld
  Service --> FS
  Service --> ADB
  Service --> Compat
  Service --> Audit
  Service --> Diff
  Service --> NBT
  Service --> Filter
  Store --> DirFD
  Store --> Models
  Store --> Disk
  Consent --> Disk
  Mcworld --> Filter
  Mcworld --> Archive
  FS --> Filter
  FS --> Archive
  ADB --> Filter
  ADB --> Android
```

### 3.2 Android 15 Safe Restore Sequence (`sequenceDiagram`)

```mermaid
sequenceDiagram
  autonumber
  actor Parent as Parent / Guardian
  participant UI as Web UI / CLI
  participant Svc as WorldChestService
  participant Vault as Consent & Blob Vault
  participant Guard as Compatibility Guard
  participant ADB as ADB Adapter (USB/Wireless)
  participant Dev as Android 15 (fuse-bpf)

  Parent->>UI: Select snapshot, target device & Bedrock version
  UI->>Svc: POST /api/restore (with X-WorldChest-Token)
  Svc->>Vault: Assert valid adult consent record
  Vault-->>Svc: Consent OK (version + timestamp)
  Svc->>Vault: Load snapshot manifest & verify blob hashes
  Vault-->>Svc: SHA-256 + MD5 OK
  Svc->>Guard: Check MinimumCompatibleClientVersion vs target
  alt Incompatible downgrade without override
    Guard-->>Svc: Status INCOMPATIBLE
    Svc-->>UI: 409 Conflict (plain-language warning)
    UI-->>Parent: Show blocked world(s) & require explicit override
  else Compatible or explicit override
    Guard-->>Svc: Proceed (record warnings)
    Note over ADB,Dev: Android 14/15 fuse-bpf safe rotation & ext_data_rw restore sequence
    Svc->>ADB: restore_worlds_android15_safe(serial, files, timestamp_tag)
    ADB->>Dev: adb shell am force-stop com.mojang.minecraftpe
    ADB->>Dev: Rotate files/games -> files/games_pre_worldchest_<timestamp>
    ADB->>Dev: adb shell mkdir -p (ext_data_rw context)
    ADB->>Dev: Extract/transfer tar with -- / ./<world_id> (safe for "-abc123=")
    ADB->>Dev: adb shell chmod -R g+rwX files/games
    ADB->>Dev: Remove temp tar & verify restored world count
    Dev-->>ADB: Inventory matches snapshot
    ADB-->>Svc: staged_backup_path
    Svc->>Vault: Write atomic receipts/<id>.json (verified_world_ids: [])
    Vault-->>Svc: Receipt persisted (Criterion c pending)
    Svc-->>UI: 200 OK with Receipt & Load Checklist
    UI-->>Parent: Prompt to open each world in Minecraft Bedrock
    Parent->>UI: Confirm loaded worlds in-game (Criterion c)
    UI->>Svc: POST /api/receipts/<id>/confirm-load
    Svc->>Vault: Update receipts/<id>.json (verified_world_ids)
    Vault-->>UI: Receipt updated (Criterion c verified when all world_ids confirmed)
  end
```

---

## 4. Exact Module Map

```text
src/worldchest/
├── __init__.py               # Package version & public metadata
├── __main__.py               # `python -m worldchest` entry point
├── brand.py                  # Canonical brand, secondary title, full disclaimer, publisher, email
├── cli.py                    # Argument parsing & parent-friendly CLI subcommands
├── domain/
│   ├── __init__.py
│   ├── models.py             # Immutable dataclasses/enums for worlds, manifests, consent, receipts
│   ├── nbt.py                # Pure-Python Bedrock LE level.dat NBT parser (8-byte <II header, tags 0..12)
│   ├── filter.py             # Codified include/skip policy (POC crash + EULA exclusions + opt-ins)
│   ├── compatibility.py      # MinimumCompatibleClientVersion guard & 6-flag clutter analyzer
│   ├── audit.py              # Read-only Library Readiness & Bedrock 27.0 Version Audit (FR-17)
│   └── diff.py               # Read-only Snapshot Comparison / Rewind Diff engine (FR-18)
├── vault/
│   ├── __init__.py
│   ├── _dirfd.py             # POSIX dir_fd + O_NOFOLLOW anchoring helpers (TOCTOU symlink defense)
│   ├── consent.py            # Adult guardian consent, .vault.lock (RLock+flock) & vault.json persistence
│   └── store.py              # Content-addressed SHA-256 blobs, streaming ingest, manifests & vault verify
├── adapters/
│   ├── __init__.py
│   ├── mcworld.py            # Hardened .mcworld ZIP import/export (Zip-Slip, symlink, bomb checks)
│   ├── filesystem.py         # Local / iOS Files directory scan & non-destructive staging restore
│   └── adb.py                # ADB USB/Wireless doctor, pair, fuse-bpf ext_data_rw backup/restore
├── app/
│   ├── __init__.py
│   └── service.py            # WorldChestService orchestration, rewind & Criterion (c) receipts
└── web/
    ├── __init__.py
    ├── server.py             # 127.0.0.1 HTTP server, CSRF token, Host/Origin checks, REST API
    └── ui.py                 # Self-contained WCAG 2.1 AA HTML/CSS/JS parent companion UI

tests/
├── unit/                     # Pure unit tests (brand, consent, models, nbt, filter, compatibility,
│                             #   vault store, mcworld, filesystem, adb w/ fake runner, service, security)
└── e2e/                      # End-to-end CLI workflow tests + live localhost HTTP API/UI contract tests
```

---

## 5. On-Disk Vault Layout & JSON Schemas

```text
<vault_root>/
├── vault.json                # Vault metadata, schema version & adult consent record
├── blobs/
│   └── <first2>/
│       └── <sha256>          # Immutable content-addressed file payload (e.g. LevelDB .ldb)
├── snapshots/
│   └── <snapshot_id>.json    # Immutable dual-hash snapshot manifest + dedup stats
└── receipts/
    └── <receipt_id>.json     # Restore/rewind inventory diff, checksum result & Criterion (c) checklist
```

### 5.1 `vault.json` Schema (JSON Schema Draft 2020-12)

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "https://worldchest.combsmith.com/schemas/vault.v1.json",
  "title": "WorldChestVault",
  "type": "object",
  "additionalProperties": false,
  "required": [
    "schema_version",
    "brand",
    "publisher",
    "support_email",
    "disclaimer",
    "created_at",
    "consent"
  ],
  "properties": {
    "schema_version": { "const": 1 },
    "brand": { "const": "WorldChest" },
    "publisher": { "const": "CombSmith LLC" },
    "support_email": { "const": "support@combsmith.com" },
    "disclaimer": { "type": "string", "minLength": 1 },
    "created_at": { "type": "string", "format": "date-time" },
    "consent": {
      "type": ["object", "null"],
      "additionalProperties": false,
      "required": ["guardian_confirmed_adult", "guardian_label", "consented_at", "policy_version"],
      "properties": {
        "guardian_confirmed_adult": { "type": "boolean" },
        "guardian_label": { "type": "string", "minLength": 1 },
        "consented_at": { "type": "string", "format": "date-time" },
        "policy_version": { "type": "string", "minLength": 1 }
      }
    }
  }
}
```

### 5.2 `snapshots/<id>.json` Schema

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "https://worldchest.combsmith.com/schemas/snapshot.v1.json",
  "title": "WorldChestSnapshot",
  "type": "object",
  "additionalProperties": false,
  "required": [
    "schema_version",
    "snapshot_id",
    "created_at",
    "source_kind",
    "source_label",
    "source_game_version",
    "note",
    "worlds",
    "files",
    "total_bytes",
    "newly_stored_bytes",
    "deduplicated_bytes"
  ],
  "properties": {
    "schema_version": { "const": 1 },
    "snapshot_id": { "type": "string", "pattern": "^[A-Za-z0-9][A-Za-z0-9._-]{2,80}$" },
    "created_at": { "type": "string", "format": "date-time" },
    "source_kind": { "type": "string", "enum": ["folder", "adb", "mcworld"] },
    "source_label": { "type": "string", "maxLength": 200 },
    "source_game_version": {
      "type": ["array", "null"],
      "items": { "type": "integer", "minimum": 0 }
    },
    "note": { "type": "string", "maxLength": 500 },
    "total_bytes": { "type": "integer", "minimum": 0 },
    "newly_stored_bytes": { "type": "integer", "minimum": 0 },
    "deduplicated_bytes": { "type": "integer", "minimum": 0 },
    "worlds": {
      "type": "array",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": [
          "world_id",
          "level_name",
          "min_compatible_version",
          "last_opened_version",
          "last_played_epoch",
          "game_mode",
          "total_bytes",
          "file_count",
          "ldb_file_count",
          "is_default_my_world",
          "has_experimental_flags"
        ],
        "properties": {
          "world_id": { "type": "string", "minLength": 1 },
          "level_name": { "type": "string" },
          "min_compatible_version": {
            "type": ["array", "null"],
            "items": { "type": "integer", "minimum": 0 }
          },
          "last_opened_version": {
            "type": ["array", "null"],
            "items": { "type": "integer", "minimum": 0 }
          },
          "last_played_epoch": { "type": ["integer", "null"] },
          "game_mode": { "type": "integer" },
          "total_bytes": { "type": "integer", "minimum": 0 },
          "file_count": { "type": "integer", "minimum": 0 },
          "ldb_file_count": { "type": "integer", "minimum": 0 },
          "is_default_my_world": { "type": "boolean" },
          "has_experimental_flags": { "type": "boolean" }
        }
      }
    },
    "files": {
      "type": "array",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": ["relative_path", "content_hash", "md5_digest", "size_bytes", "is_immutable_ldb"],
        "properties": {
          "relative_path": { "type": "string", "minLength": 1 },
          "content_hash": { "type": "string", "pattern": "^[0-9a-f]{64}$" },
          "md5_digest": { "type": "string", "pattern": "^[0-9a-f]{32}$" },
          "size_bytes": { "type": "integer", "minimum": 0 },
          "is_immutable_ldb": { "type": "boolean" }
        }
      }
    }
  }
}
```

### 5.3 `receipts/<id>.json` Schema

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "https://worldchest.combsmith.com/schemas/receipt.v1.json",
  "title": "WorldChestRestoreReceipt",
  "type": "object",
  "additionalProperties": false,
  "required": [
    "schema_version",
    "receipt_id",
    "restored_at",
    "snapshot_id",
    "target_kind",
    "target_label",
    "target_game_version",
    "world_ids",
    "staged_backup_path",
    "verified_world_ids"
  ],
  "properties": {
    "schema_version": { "const": 1 },
    "receipt_id": { "type": "string", "pattern": "^[A-Za-z0-9][A-Za-z0-9._-]{2,80}$" },
    "restored_at": { "type": "string", "format": "date-time" },
    "snapshot_id": { "type": "string", "minLength": 1 },
    "target_kind": { "type": "string", "enum": ["folder", "adb"] },
    "target_label": { "type": "string", "maxLength": 200 },
    "target_game_version": {
      "type": ["array", "null"],
      "items": { "type": "integer", "minimum": 0 }
    },
    "world_ids": {
      "type": "array",
      "items": { "type": "string", "minLength": 1 }
    },
    "staged_backup_path": { "type": ["string", "null"] },
    "verified_world_ids": {
      "type": "array",
      "items": { "type": "string", "minLength": 1 }
    }
  }
}
```

*Criterion `(c)` semantics:* A receipt starts with `"verified_world_ids": []` (checksums alone never populate `verified_world_ids`). Criterion `(c)` is satisfied only once the parent confirms every restored world opened in-game without crashing so `set(world_ids) <= set(verified_world_ids)`.

---

## 6. Localhost REST API Specification

Base URL: `http://127.0.0.1:<port>` (bound strictly to `127.0.0.1`).
All `POST` endpoints require `X-WorldChest-Token: <process-token>` and a valid same-origin `Origin` (if sent) and `Host` header.
Standard error envelope: `{ "error": "<plain_language_message>", "error_type": "<error_type>", "disclaimer": "<OFFICIAL_DISCLAIMER>" }` (every JSON response also includes `"disclaimer"`).

| Method | Path | CSRF | Purpose | Key Request / Query | Response (`200`) & Error Codes |
|---|---|---|---|---|---|
| `GET` | `/` | No | Serve parent Web Companion UI with embedded CSRF token and security headers | — | `200 text/html` (`official-disclaimer`, tokens, UI) |
| `GET` | `/api/status` | No | Return brand metadata, vault path, initialization & consent state, and storage metrics | — | `200` `{ brand, tagline, disclaimer, publisher, support_email, site_url, vault_dir, vault_initialized, consent, storage }` |
| `POST` | `/api/consent` | Yes | Record or revoke adult parent/guardian consent in `vault.json` | `{ "guardian_confirmed_adult": true, "guardian_label": "..." }` or `{ "revoke": true }` | `200` `{ revoked, consent }`; `403` missing/unconfirmed consent or bad CSRF/Origin |
| `GET` | `/api/adb/doctor` | No | Run read-only `adb` diagnostics (devices, Android ver, Bedrock package, `ALLOW_BACKUP`, Family Link/Auto Blocker tips) | Optional `?serial=<serial>` | `200` `{ devices: [...] }` |
| `POST` | `/api/adb/pair` | Yes | Pair Android 11+ device via Wireless Debugging 6-digit code | `{ "host_port": "192.168.1.20:37123", "pairing_code": "123456", "connect_host_port": "..." }` | `200` pairing result; `422` invalid code/host; `502` adb failure |
| `POST` | `/api/scan` | Yes | Scan source directory or Android device and return world list, 6-flag clutter flags, and `skipped_by_category` counts/bytes | `{ "source_kind": "folder"\|"adb", "source_path_or_serial": "..." }` | `200` scan result; `403` no consent / bad CSRF |
| `POST` | `/api/backup` | Yes | Execute filtered content-addressed backup into vault (optional selective `world_ids`) and return new snapshot manifest summary | `{ "source_kind": "folder"\|"adb", "source_path_or_serial": "...", "note": "", "include_media": false, "source_version": [26,70,0,0,0], "world_ids": [...] }` | `200` `{ snapshot }`; `403` no consent; `400` invalid source |
| `POST` | `/api/audit` | Yes | Run read-only Library Readiness & Bedrock `27.0` Version Audit (`FR-17`) over folder, ADB device, or snapshot | `{ "source_kind": "folder"\|"adb"\|"snapshot", "source_path_or_serial_or_id": "...", "target_version": [27,0,0,0,0] }` | `200` audit report (buckets, caps, distributions, experimental IDs, compat, clutter); `403` no consent / bad CSRF |
| `GET` | `/api/snapshots` | No | List vault snapshots newest-first with world counts, byte totals, and dedup metrics (returns `[]` if uninitialized; `403` if initialized & unconsented/revoked) | — | `200` `{ snapshots: [...] }`; `403` initialized vault without active consent |
| `GET` | `/api/snapshots/diff` | No | Compare two snapshots (`FR-18`) — added/removed/modified/unchanged worlds, byte/file/LDB deltas, hash-changed file counts, title/min-version changes | `?from=<snapshot_id>&to=<snapshot_id>` | `200` diff report; `403` no consent; `404` missing snapshot |
| `POST` | `/api/snapshots/{id}/verify` | Yes | Re-read and verify SHA-256 + MD5 of every blob referenced by snapshot `{id}` | — | `200` `{ snapshot_id, ok, errors }`; `403` no consent; `404` missing snapshot |
| `POST` | `/api/vault/verify` | Yes | Audit all snapshots, receipts, and sharded blobs across the entire vault (`FR-08`, CLI `worldchest verify --all`) | — | `200` `{ ok, snapshot_count, verified_snapshots, snapshot_errors, receipt_count, receipt_errors, blob_count, orphaned_blobs, corrupt_blobs, misplaced_blobs }`; `403` no consent |
| `POST` | `/api/mcworld/import` | Yes | Import a single `.mcworld` file (raw `application/octet-stream` or JSON `archive_base64`) into a new snapshot using hardened ZIP checks | Raw bytes (`?filename=&world_id=&note=`) or `{ "filename", "archive_base64", "world_id", "note" }` | `200` `{ snapshot }`; `422` unsafe archive / zip bomb / invalid payload; `403` no consent |
| `GET` | `/api/snapshots/{id}/worlds/{world_id}/mcworld` | No | Stream a single world from snapshot `{id}` as a sanitized `.mcworld` ZIP download (optional downgrade guard) | Path params `id`, `world_id` (URL-encoded for leading `-` / `=`); optional `target_version`, `allow_version_override` (alias: `allow_downgrade`) | `200 application/octet-stream` (`Content-Disposition: attachment`); `409` incompatible downgrade; `404` missing |
| `POST` | `/api/restore` | Yes | Non-destructively restore or rewind selected worlds (or full snapshot) with `MinimumCompatibleClientVersion` guard and receipt creation | `{ "snapshot_id": "...", "target_kind": "folder"\|"adb", "target_path_or_serial": "...", "world_ids": [...], "target_version": [26,70,0,0,0], "allow_version_override": false }` | `200` `{ receipt }`; `409` incompatible downgrade without override; `403` no consent |
| `GET` | `/api/receipts` | No | List all restore/rewind verification receipts and `verified_world_ids` (returns `[]` if uninitialized; `403` if initialized & unconsented/revoked) | — | `200` `{ receipts: [...] }`; `403` initialized vault without active consent |
| `POST` | `/api/receipts/{id}/confirm-load` | Yes | Record parent confirmation of restored worlds that opened in-game without crashing | `{ "verified_world_ids": ["..."], "replace": false }` (optional `"replace": true` replaces saved set) | `200` `{ receipt }`; `404` missing receipt; `422`/`400` invalid world IDs |

---

## 7. Security & Threat Model Summary

| Threat | Control | Enforcing Module |
|---|---|---|
| Browser CSRF against local API | Per-process 32-byte CSPRNG `X-WorldChest-Token` + `Origin` validation | `web/server.py` |
| DNS rebinding | Strict `Host` allowlist (`127.0.0.1:<port>`, `localhost:<port>`) + loopback-only bind | `web/server.py` |
| Clickjacking / XSS / MIME sniffing | `CSP`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Cache-Control: no-store`, HTML escaping | `web/server.py`, `web/ui.py` |
| Zip-Slip, symlinks, zip bombs | Path normalization, `S_ISLNK` rejection, max entries/bytes/ratio caps | `adapters/mcworld.py`, `adapters/filesystem.py` |
| Option / shell injection via world IDs (`-abc123=`) | `subprocess.run([...], shell=False)` + `--` + `./<id>` prefixing | `adapters/adb.py`, `adapters/filesystem.py` |
| Malformed `level.dat` DoS | Strict header length check, `MAX_DEPTH=64`, `MAX_PAYLOAD_BYTES=16 MiB`, collection caps | `domain/nbt.py` |
| Silent restore overwrite / data loss | Non-destructive staging, timestamped backup-folder rotation (`*_pre_worldchest_<timestamp>`), never deletes source worlds, atomic writes | `adapters/filesystem.py`, `adapters/adb.py`, `vault/store.py` |
| Marketplace / EULA redistribution | Single codified filter blocking packs, templates, `premium_cache`, `persona`, `treatments`, `*.ent` | `domain/filter.py` |
| Minors' data exposure | Zero server custody, zero telemetry, zero child PII fields, adult-only consent gate, initialized-vault read gating (`storage_summary` returns aggregate counts only when revoked) | `vault/consent.py`, `vault/store.py`, `app/service.py` |
| `_store_blobs` TOCTOU symlink-swap race | POSIX `dir_fd` + `O_NOFOLLOW` anchoring across vault blob operations | `vault/_dirfd.py`, `vault/store.py` |
| Verify-to-materialize TOCTOU | Single-manifest binding between integrity check and restore materialization | `vault/store.py`, `app/service.py` |
| Concurrent vault/consent/receipt races | `.vault.lock` process `threading.RLock` + POSIX `flock` + internal `_consent_verified=True` post-mutation receipt durability | `vault/consent.py`, `vault/store.py`, `app/service.py` |

---

## 8. `ADR-008`: On-Device Android App & User-Selected Cloud Storage (`v0.3.0`)

- **Status:** Accepted (`2026-12-27`, Decider answers `3.1` & `3.2`)
- **Context:** Live Galaxy S22 testing (`Android 16`, `SDK 36`, Bedrock `1.26.71.1`) proved on
  `2026-12-27` that:
  1. Switching `Application` → `External` does **not** migrate pre-existing worlds (`/data/user/0/com.mojang.minecraftpe/games/...`).
  2. `ACTION_OPEN_DOCUMENT_TREE` blocks `Android/data` and hides `data`/`obb`.
  3. Even privileged `DocumentsUI` `Copy to...` produces empty folders (`FileSystemProvider: Queried directory ... is hidden`).
  4. Only `shell` UID `2000` (`ext_data_rw`) via ADB (USB or on-device loopback Wireless Debugging) reads and non-destructively restores whole External-storage Bedrock libraries on unrooted Android 14–16.
- **Decision:**
  1. Add a native **Java 17 Android app** under `android/` (`com.combsmith.worldchest`, `minSdk 30`, `targetSdk 36`, Groovy Gradle build files, zero Kotlin/`.kts` so org `codeql-reusable.yml` runs buildless `java-kotlin` analysis cleanly while `ci.yml` compiles and runs JUnit + Android Lint + APK assembly on `ubuntu-latest`).
  2. Embed **`com.github.MuntashirAkon:libadb-android:3.1.1`** (dual-licensed `GPL-3.0-or-later OR Apache-2.0`, elected under `Apache-2.0`, paired with `conscrypt-android` and BouncyCastle RSA-2048 X.509 cert generation stored inside app-private `filesDir`; pin via Gradle dependency verification checksums and vendor or mirror the artifact for release builds rather than relying on JitPack alone) for guided on-device `127.0.0.1` Wireless Debugging pairing (`AdbMdns` + inline notification `RemoteInput`) with zero external `Shizuku` APK dependency. **Licensing note (`#57`):** `libadb-android:3.1.1` pulls a mandatory transitive `LGPL-3.0` dependency (`com.github.MuntashirAkon.spake2-java:spake2-android:2.2.1`, native JNI + Java SPAKE2 pairing); commercial Play Store distribution must satisfy `LGPL-3.0` notice/source-offer/relinking obligations or replace it with a permissive SPAKE2 implementation. Keep USB / `WebUSB` desktop companion as the resilient fallback against Google Issue `526109803` (proposed loopback `adbd` restriction).
  3. Route all vault I/O through a pluggable **`StorageTarget`** interface (`FileStorageTarget` for JVM tests; `SafTreeStorageTarget` backed by Android `ACTION_OPEN_DOCUMENT_TREE` persistent URI grants and `DocumentFile` / `ContentResolver`) so parents choose their own local or cloud-synced storage destination during setup (`zero CombSmith custody`, `CL-13`). **SAF non-POSIX rules:** Because `DocumentFile.createFile()` creates duplicate suffixes (`"vault (1).json"`) instead of overwriting, `DocumentsContract.renameDocument()` fails when the target name exists, and `findFile()` is $O(N)$ per call, `SafTreeStorageTarget` must maintain a per-directory child-URI cache, write mutable files (`vault.json`, `receipts/<id>.json`) with a **recoverable commit protocol** (SAF has no atomic replace, and `openOutputStream(uri, "wt")` truncates before the new bytes are durable): (a) write the complete new content plus a SHA-256 to a sibling `<name>.next` document (reused via `"wt"`; creating only when absent) and read it back to verify; (b) copy the last valid primary to `<name>.bak`; (c) only then rewrite the primary via `"wt"`, then verify it; (d) on every read, if the primary is empty, truncated, or fails parse/checksum, recover from the newest valid of `<name>.next` or `<name>.bak` and repair the primary, failing loud (never silently reinitializing) only when no copy is valid, and write immutable blobs/snapshots once after checking the cached index.
  4. Mirror Python `v0.2.0`'s exact `v1` vault JSON schemas (`vault.json`, `blobs/<2>/<sha256>`, `snapshots/<id>.json`, `receipts/<id>.json`), `ADR-003` filter, NBT parser, 6-flag clutter/compatibility engine, and `fuse-bpf` `games_pre_worldchest_<ts>` restore script byte-for-byte.
  5. Serve single-world `.mcworld` exports via `androidx.core.content.FileProvider` (`content://com.combsmith.worldchest.fileprovider/exports/<name>.mcworld`) with `FLAG_GRANT_READ_URI_PERMISSION`.
  6. **Planned in Story `9.4`:** `sonar-project.properties` will add `android/**` to `sonar.exclusions` because the org-managed Python `sonarcloud.yml` workflow does not emit Java `.class` binaries; Android static hygiene will run via `gradle -p android test lintDebug assembleDebug` in `ci.yml` and CodeQL `java-kotlin`.
- **iOS Gate (`3.3`):** Physical iPad/iPhone run (`share-sheet.md §1–§2`, `UIDocumentPickerViewController([.folder])` security-scoped bookmark check) determines the iOS tier architecture.

## 9. Future Post-MVP Roadmap Notes

1. **Google Play self-ADB policy review, `libadb-android` security audit & `LGPL-3.0` SPAKE2 gate (`#57`, `CL-12`):** Complete third-party security review of embedded loopback ADB, resolve `spake2-android:2.2.1` (`LGPL-3.0`) relinking/notice obligations or swap to a permissive SPAKE2 implementation, and monitor Google Issue `526109803` and Android 17 `ACCESS_LOCAL_NETWORK` permissions before public Play Store submission.
2. **Direct Google Drive `drive.file` & iCloud Drive adapters (`#52`, `CL-14`):** Implement OAuth cloud providers behind `StorageTarget` so parents who prefer in-app cloud sign-in over SAF folder selection get zero-friction setup — still zero CombSmith storage custody.
3. **Hosted cloud legal, COPPA & age-signal gates (`#43`, `CL-13`):** Before any CombSmith-operated server stores user worlds, complete formal legal review covering COPPA Verifiable Parental Consent, GDPR-K, Texas SB 2420, and California AB 1043 (effective `2027-01-01` OS age-signal actual-knowledge rules), plus retention/deletion SLAs and Mojang EULA outcome (`#9`).
