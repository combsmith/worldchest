---
artifact: architecture
project: worldchest
version: 0.1.0
status: ready-for-implementation
last_updated: 2026-12-25
---

# Architecture Specification — WorldChest (v0.1.0)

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

Non-goals for v0.1.0: CombSmith-hosted cloud storage, user accounts/billing, Android/iOS native store apps, automatic background scheduling on mobile, Java Edition worlds, and copying proprietary Mojang/Marketplace assets.

---

## 2. Architecture Decision Records (ADRs)

### ADR-001: Local-First & Parent-Owned Vault Storage

- **Status:** Accepted (`2026-12-25`)
- **Context:** Kids' Minecraft Bedrock world saves may contain user-generated text, signs, books, coordinates, player names, or screenshots treated as minors' data under COPPA, GDPR-K, Texas SB 2420, and California AB 1043 (effective `2027-01-01`). Storing world saves on CombSmith-operated servers triggers verifiable parental consent, age-signal handling, data-residency, and breach-liability obligations before product-market fit is proven. Custom cryptographic schemes also introduce severe key-loss and implementation risk for non-technical parents.
- **Decision:**
  1. WorldChest v0.1.0 operates **100% locally** on a parent-controlled computer, writing vaults solely to a local directory chosen by the parent (which the parent may optionally sync to their own drive or encrypted backup target).
  2. **Zero CombSmith server custody:** WorldChest makes no outbound network calls, ships no telemetry/analytics SDKs, and never transmits world files or child identifiers to CombSmith LLC.
  3. **Parent-only guardian consent model:** A versioned adult acknowledgement (`consent` in `vault.json`) records only an adult confirmation flag, consent schema version, and UTC timestamp — zero child names, ages, emails, or account identifiers. Mutating operations (`scan` optional; `backup`, `import`, `restore` mandatory) fail closed until valid adult consent exists.
  4. **Delegate at-rest encryption:** WorldChest does **not** implement custom encryption algorithms. Documentation directs parents to enable OS-level full-disk encryption (macOS FileVault, Windows BitLocker, Linux LUKS) or `rclone crypt` when syncing vault folders off-device.
- **Consequences:** Eliminates cloud hosting cost and server-side minor-data custody for v0.1.0 while keeping an explicit consent gate tested end-to-end. Off-device sync and automated cloud retention are deferred to parent-owned OAuth (`#52`) or post-gate hosted cloud (`#43`).
- **Alternatives Considered:** Hosted S3/R2/B2 backend (deferred pending `#43` legal/COPPA review); custom AES/Fernet vault encryption with parent passphrase (rejected: password recovery traps cause permanent world loss).

### ADR-002: Content-Addressed SHA-256 Vault with Dual-Hash Manifests

- **Status:** Accepted (`2026-12-25`)
- **Context:** Full Bedrock libraries routinely span 4–25+ GB across 100–300+ worlds. Minecraft Bedrock stores chunks in LevelDB, where completed SSTable files (`*.ldb`) are immutable once compacted; repeated whole-library snapshots re-read mostly identical bytes. Additionally, Google Drive and `rclone` commonly verify objects with MD5 checksums, whereas SHA-256 is required for collision-resistant content addressing.
- **Decision:**
  1. Store unique file payloads under `blobs/<first2>/<sha256>` (two-hex-character fan-out directory to avoid huge flat directories).
  2. Write blobs idempotently via a sibling temporary file, flush, and atomic `os.replace()` into place; skip copying if the target digest already exists and matches size.
  3. Record both `sha256` (canonical identity & integrity) and `md5` (computed strictly via `hashlib.md5(..., usedforsecurity=False)` for Google Drive / `rclone` parity) in every `snapshots/<id>.json` manifest entry.
  4. Track `raw_bytes`, `new_blob_bytes` (bytes of blobs newly added by this snapshot), and `unique_bytes` (bytes of unique digests referenced within the snapshot) so parents see concrete LevelDB deduplication savings.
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
- **Consequences:** Single source of truth guarantees EULA safety and crash-free restores across all adapters. Parents receive transparent skipped-file counts grouped by reason (`crash_risk`, `proprietary_eula`, `opt_in_excluded`).
- **Alternatives Considered:** Adapter-specific exclude lists (rejected: drift risks accidentally backing up `*.ent` or restoring `db/LOCK`).

### ADR-004: Pure-Python Bedrock Little-Endian `level.dat` NBT Parser & Compatibility Guard

- **Status:** Accepted (`2026-12-25`)
- **Context:** Inspecting world titles (for `"My World"` clutter review) and client version compatibility (especially ahead of Bedrock 27.0 `Compact Block Storage` in Q1 2027) must not require native C extensions, JVM tools, or executing untrusted game binaries.
- **Decision:**
  1. Implement `domain/nbt.py` as a pure-Python Bedrock little-endian NBT parser handling:
     - 8-byte little-endian header: `struct.unpack_from("<II", data, 0)` yielding `(storage_version, declared_payload_length)`. Validate `len(data) >= 8` and `declared_payload_length <= len(data) - 8` (strict bounds check).
     - Tags `0..12`: `TAG_End (0)`, `TAG_Byte (1)`, `TAG_Short (2)`, `TAG_Int (3)`, `TAG_Long (4)`, `TAG_Float (5)`, `TAG_Double (6)`, `TAG_Byte_Array (7)`, `TAG_String (8)`, `TAG_List (9)`, `TAG_Compound (10)`, `TAG_Int_Array (11)`, `TAG_Long_Array (12)`.
     - Hard limits against malformed inputs: `MAX_PAYLOAD_BYTES` (16 MiB), `MAX_DEPTH` (64), `MAX_COLLECTION_LEN` (1,000,000 elements), UTF-8 decode with explicit error surfacing.
  2. Extract typed metadata (`LevelName`, `MinimumCompatibleClientVersion`, `lastOpenedWithVersion`, `LastPlayed`, `GameType`, `StorageVersion`).
  3. Implement `domain/compatibility.py` comparing `MinimumCompatibleClientVersion` integer tuples (e.g., `(27, 0, 22, 0, 0)`) against target Bedrock version tuples, returning `compatible`, `incompatible` (downgrade blocked unless parent explicitly acknowledges risk), or `unknown` (missing version data — soft warning).
  4. Detect `"My World"` clutter (default `"My World"` title, blank title, duplicate `LevelName` across distinct folder IDs, missing/corrupt `level.dat`, tiny save size threshold) so parents can review before restore.
- **Consequences:** Zero external dependencies, deterministic fuzz/edge-case testability, and upfront protection against silent downgrade corruption across Bedrock releases.
- **Alternatives Considered:** Shelling out to a third-party NBT package (rejected: violates zero-runtime-dependency posture); parsing only `levelname.txt` (rejected: lacks `MinimumCompatibleClientVersion` and lags behind `level.dat` edits).

### ADR-005: Multi-Tier Adapters (`.mcworld`, Filesystem/iOS `Files`, Android `ADB`)

- **Status:** Accepted (`2026-12-25`)
- **Context:** Families operate across mixed Android, iOS, and desktop setups. Meanwhile `RikkaApps/Shizuku` has been dormant since `v13.6.0` (May 2025) with open Android 17 issues (`#2180`), and Android 14/15 `fuse-bpf` scoped storage imposes directory-creation quirks inside `Android/data/com.mojang.minecraftpe`. World folder IDs generated by Bedrock can also begin with `-` (e.g., `-abc123==`), which breaks naive shell commands via option injection.
- **Decision:** Provide three interchangeable adapter tiers behind clean Python protocols:
  1. **`.mcworld` ZIP Baseline (`adapters/mcworld.py`):** Single-world import/export hardened against Zip-Slip (`..`/absolute paths), symlink entries (`S_ISLNK` via `external_attr >> 16`), duplicate normalized entries, zip bombs (max entry count, max single-file bytes, max uncompressed total bytes, max compression ratio), and ADR-003 filtering.
  2. **Local / iOS `Files` Directory Adapter (`adapters/filesystem.py`):** Scans any local `minecraftWorlds/` path (including folders copied via iOS `Files > On My iPad/iPhone > Minecraft > games > com.mojang > minecraftWorlds` or a USB drive). Rejects symlinks escaping the root. Restores stage into a sibling `.worldchest-stage-<nonce>` directory first, apply atomic directory promotion, refuse to overwrite existing world IDs (non-destructive), and remove staging artifacts on error.
  3. **Android `ADB` USB & Wireless Debugging Adapter (`adapters/adb.py`):** Avoids the dormant external Shizuku APK entirely. Uses `subprocess.run([...], shell=False)` with an injectable command runner for deterministic offline tests:
     - `doctor()` inspects `adb` availability, connected device state/model/Android release, `com.mojang.minecraftpe` package presence, `ALLOW_BACKUP` / `dataExtractionRules` (`dumpsys package`), and surfaces plain-English guidance for Samsung `Auto Blocker` and Google Family Link restrictions.
     - `pair(host_port, pairing_code)` wraps `adb pair` for 6-digit Wireless Debugging pairing (with validation on `host:port` and 6-digit numeric code).
     - **Android 14/15 `fuse-bpf` `ext_data_rw` pre-created directory dance:** When restoring into `Android/data/com.mojang.minecraftpe/files/games/com.mojang/minecraftWorlds`, WorldChest first verifies the target world ID does not already exist, creates the directory hierarchy (`<world_id>/db`) via `adb shell` (running under the `ext_data_rw` GID) before transferring files into those pre-created directories, and validates file listing plus post-restore hashes.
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
  1. **Loopback bind only:** Bind strictly to `127.0.0.1` (default port ephemeral or configured local port; refuse non-loopback bind addresses unless explicitly disallowed — v0.1.0 rejects `0.0.0.0` / LAN IPs).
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
  end

  subgraph Driven["Driven Adapters & Vault"]
    Consent["Adult Consent Gate (vault/consent.py)"]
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
  Service --> NBT
  Service --> Filter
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
    Svc->>ADB: Check target minecraftWorlds inventory
    ADB->>Dev: adb shell ls -1 -- minecraftWorlds
    Dev-->>ADB: Existing world IDs
    ADB-->>Svc: Conflict map (non-destructive)
    loop Each selected world (e.g. leading-dash ID "-abc123=")
      Note over ADB,Dev: Android 14/15 fuse-bpf ext_data_rw pre-created directory dance
      Svc->>ADB: Restore world "./-abc123=" to non-conflicting target ID
      ADB->>Dev: adb shell mkdir -p -- "./-abc123=/db"
      Dev-->>ADB: Directories created with ext_data_rw context
      ADB->>Dev: Transfer filtered files into pre-created directories
      Dev-->>ADB: Transfer complete
      ADB->>Dev: Compute/verify post-transfer size & dual hashes
      Dev-->>ADB: Hashes match manifest
    end
    Svc->>Vault: Write atomic receipts/<id>.json (criterion_c_status: pending_in_game_check)
    Vault-->>Svc: Receipt persisted
    Svc-->>UI: 200 OK with Receipt & Load Checklist
    UI-->>Parent: Prompt to open each world in Minecraft Bedrock
    Parent->>UI: Confirm world loads in-game (Criterion c)
    UI->>Svc: POST /api/receipts/<id>/confirm-load
    Svc->>Vault: Update receipts/<id>.json (criterion_c_status: verified)
    Vault-->>UI: Receipt updated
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
│   └── compatibility.py      # MinimumCompatibleClientVersion guard & "My World" clutter analyzer
├── vault/
│   ├── __init__.py
│   ├── consent.py            # Adult guardian consent validation & vault.json persistence
│   └── store.py              # Content-addressed SHA-256 blobs, dual-hash manifests, dedup stats & verify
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
  "required": ["schema_version", "vault_id", "created_at", "product", "encryption_mode", "consent"],
  "properties": {
    "schema_version": { "const": 1 },
    "vault_id": { "type": "string", "minLength": 1 },
    "created_at": { "type": "string", "format": "date-time" },
    "product": {
      "type": "object",
      "additionalProperties": false,
      "required": ["name", "publisher", "contact"],
      "properties": {
        "name": { "const": "WorldChest" },
        "publisher": { "const": "CombSmith LLC" },
        "contact": { "const": "support@combsmith.com" }
      }
    },
    "encryption_mode": {
      "type": "string",
      "enum": ["os_managed", "rclone_crypt", "unencrypted_acknowledged"]
    },
    "consent": {
      "type": ["object", "null"],
      "additionalProperties": false,
      "required": ["adult_guardian_confirmed", "consent_version", "accepted_at", "local_only_acknowledged"],
      "properties": {
        "adult_guardian_confirmed": { "type": "boolean" },
        "consent_version": { "type": "string", "minLength": 1 },
        "accepted_at": { "type": "string", "format": "date-time" },
        "local_only_acknowledged": { "type": "boolean" }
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
    "opt_ins",
    "stats",
    "skipped_summary",
    "worlds"
  ],
  "properties": {
    "schema_version": { "const": 1 },
    "snapshot_id": { "type": "string", "pattern": "^[A-Za-z0-9][A-Za-z0-9._-]{2,80}$" },
    "created_at": { "type": "string", "format": "date-time" },
    "source_kind": { "type": "string", "enum": ["filesystem", "adb", "mcworld"] },
    "source_label": { "type": "string", "maxLength": 200 },
    "opt_ins": {
      "type": "object",
      "additionalProperties": false,
      "required": ["screenshots", "custom_skins"],
      "properties": {
        "screenshots": { "type": "boolean" },
        "custom_skins": { "type": "boolean" }
      }
    },
    "stats": {
      "type": "object",
      "additionalProperties": false,
      "required": ["world_count", "file_count", "raw_bytes", "new_blob_bytes", "unique_bytes", "dedup_ratio"],
      "properties": {
        "world_count": { "type": "integer", "minimum": 0 },
        "file_count": { "type": "integer", "minimum": 0 },
        "raw_bytes": { "type": "integer", "minimum": 0 },
        "new_blob_bytes": { "type": "integer", "minimum": 0 },
        "unique_bytes": { "type": "integer", "minimum": 0 },
        "dedup_ratio": { "type": "number", "minimum": 0, "maximum": 1 }
      }
    },
    "skipped_summary": {
      "type": "object",
      "additionalProperties": false,
      "required": ["crash_risk", "proprietary_eula", "opt_in_excluded"],
      "properties": {
        "crash_risk": { "type": "integer", "minimum": 0 },
        "proprietary_eula": { "type": "integer", "minimum": 0 },
        "opt_in_excluded": { "type": "integer", "minimum": 0 }
      }
    },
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
          "last_played",
          "clutter_flags",
          "raw_bytes",
          "files"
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
          "last_played": { "type": ["integer", "null"] },
          "clutter_flags": {
            "type": "array",
            "items": {
              "type": "string",
              "enum": ["default_name", "blank_name", "duplicate_name", "missing_level_dat", "corrupt_level_dat", "tiny_save"]
            }
          },
          "raw_bytes": { "type": "integer", "minimum": 0 },
          "files": {
            "type": "array",
            "items": {
              "type": "object",
              "additionalProperties": false,
              "required": ["rel_path", "size", "sha256", "md5"],
              "properties": {
                "rel_path": { "type": "string", "minLength": 1 },
                "size": { "type": "integer", "minimum": 0 },
                "sha256": { "type": "string", "pattern": "^[0-9a-f]{64}$" },
                "md5": { "type": "string", "pattern": "^[0-9a-f]{32}$" }
              }
            }
          }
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
    "snapshot_id",
    "created_at",
    "target_kind",
    "target_label",
    "target_bedrock_version",
    "checksum_verified",
    "inventory_match",
    "criterion_c_status",
    "warnings",
    "worlds"
  ],
  "properties": {
    "schema_version": { "const": 1 },
    "receipt_id": { "type": "string", "pattern": "^[A-Za-z0-9][A-Za-z0-9._-]{2,80}$" },
    "snapshot_id": { "type": "string", "minLength": 1 },
    "created_at": { "type": "string", "format": "date-time" },
    "target_kind": { "type": "string", "enum": ["filesystem", "adb"] },
    "target_label": { "type": "string", "maxLength": 200 },
    "target_bedrock_version": {
      "type": ["array", "null"],
      "items": { "type": "integer", "minimum": 0 }
    },
    "checksum_verified": { "type": "boolean" },
    "inventory_match": { "type": "boolean" },
    "criterion_c_status": {
      "type": "string",
      "enum": ["pending_in_game_check", "verified", "failed"]
    },
    "warnings": { "type": "array", "items": { "type": "string" } },
    "worlds": {
      "type": "array",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": [
          "source_world_id",
          "restored_world_id",
          "level_name",
          "compatibility_status",
          "override_applied",
          "checksum_status",
          "load_status",
          "confirmed_at",
          "note"
        ],
        "properties": {
          "source_world_id": { "type": "string", "minLength": 1 },
          "restored_world_id": { "type": "string", "minLength": 1 },
          "level_name": { "type": "string" },
          "compatibility_status": { "type": "string", "enum": ["compatible", "incompatible", "unknown"] },
          "override_applied": { "type": "boolean" },
          "checksum_status": { "type": "string", "enum": ["ok", "failed"] },
          "load_status": { "type": "string", "enum": ["pending", "loaded_ok", "failed"] },
          "confirmed_at": { "type": ["string", "null"], "format": "date-time" },
          "note": { "type": "string", "maxLength": 500 }
        }
      }
    }
  }
}
```

---

## 6. Localhost REST API Specification

Base URL: `http://127.0.0.1:<port>` (bound strictly to `127.0.0.1`).
All `POST` endpoints require `X-WorldChest-Token: <process-token>` and a valid same-origin `Origin` (if sent) and `Host` header.
Standard error envelope: `{ "error": { "code": "<machine_code>", "message": "<plain_language_message>" } }`.

| Method | Path | CSRF | Purpose | Key Request / Query | Response (`200` / `201`) & Error Codes |
|---|---|---|---|---|---|
| `GET` | `/` | No | Serve parent Web Companion UI with embedded CSRF token and security headers | — | `200 text/html` (`official-disclaimer`, tokens, UI) |
| `GET` | `/api/status` | No | Return brand metadata, vault path, consent state, snapshot/receipt counts, encryption guidance | — | `200` `{ brand, consent, vault, counts }` |
| `POST` | `/api/consent` | Yes | Record adult parent/guardian consent in `vault.json` | `{ "adult_guardian_confirmed": true, "local_only_acknowledged": true, "encryption_mode": "os_managed" }` | `200` `{ consent }`; `400` if not confirmed; `403` bad CSRF/Origin |
| `GET` | `/api/adb/doctor` | No | Run read-only `adb` diagnostics (devices, Android ver, Bedrock package, `ALLOW_BACKUP`, Family Link/Auto Blocker tips) | — | `200` `{ adb_available, devices, guidance }` |
| `POST` | `/api/adb/pair` | Yes | Pair Android 11+ device via Wireless Debugging 6-digit code | `{ "host_port": "192.168.1.20:37123", "code": "123456" }` | `200` `{ paired, message }`; `400` invalid code/host; `502` adb failure |
| `POST` | `/api/scan` | Yes | Scan source directory or Android device and return world list, clutter flags, and include/skip counts | `{ "source_kind": "filesystem"\|"adb", "path": "...", "serial": "...", "opt_ins": { ... } }` | `200` `{ worlds, skipped_summary, clutter_count }`; `403` no consent / bad CSRF |
| `POST` | `/api/backup` | Yes | Execute filtered content-addressed backup into vault and return new snapshot manifest summary | `{ "source_kind": "filesystem"\|"adb", "path": "...", "serial": "...", "source_label": "...", "opt_ins": { ... } }` | `201` `{ snapshot }`; `403` no consent; `400` invalid source |
| `GET` | `/api/snapshots` | No | List vault snapshots newest-first with world counts, byte totals, and dedup ratios | — | `200` `{ snapshots: [...] }` |
| `POST` | `/api/snapshots/{id}/verify` | Yes | Re-read and verify SHA-256 + MD5 of every blob referenced by snapshot `{id}` | — | `200` `{ snapshot_id, ok, checked_files, errors }`; `404` missing snapshot |
| `POST` | `/api/mcworld/import` | Yes | Import a single `.mcworld` file (multipart or JSON local path) into a new snapshot using hardened ZIP checks | `{ "path": "..." }` or `application/octet-stream` | `201` `{ snapshot }`; `400` unsafe archive / zip bomb; `403` no consent |
| `GET` | `/api/snapshots/{id}/worlds/{world_id}/mcworld` | No | Stream a single world from snapshot `{id}` as a sanitized `.mcworld` ZIP download | Path params `id`, `world_id` (URL-encoded for leading `-` / `=`) | `200 application/octet-stream` (`Content-Disposition: attachment`); `404` missing |
| `POST` | `/api/restore` | Yes | Non-destructively restore or rewind selected worlds (or full snapshot) with `MinimumCompatibleClientVersion` guard and receipt creation | `{ "snapshot_id": "...", "target_kind": "filesystem"\|"adb", "target_path": "...", "serial": "...", "world_ids": [...], "target_bedrock_version": [26,70,0,0,0], "allow_incompatible": false }` | `200` `{ receipt }`; `409` incompatible downgrade without override; `403` no consent |
| `GET` | `/api/receipts` | No | List all restore/rewind verification receipts and Criterion `(c)` statuses | — | `200` `{ receipts: [...] }` |
| `POST` | `/api/receipts/{id}/confirm-load` | Yes | Record parent's in-game load result for one or more restored worlds (`loaded_ok` / `failed`) | `{ "results": [{ "restored_world_id": "...", "load_status": "loaded_ok", "note": "" }] }` | `200` `{ receipt }`; `404` missing receipt/world; `400` invalid status |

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
| Silent restore overwrite / data loss | Non-destructive staging, conflict ID detection, never deletes source worlds, atomic writes | `adapters/filesystem.py`, `adapters/adb.py`, `vault/store.py` |
| Marketplace / EULA redistribution | Single codified filter blocking packs, templates, `premium_cache`, `persona`, `treatments`, `*.ent` | `domain/filter.py` |
| Minors' data exposure | Zero server custody, zero telemetry, zero child PII fields, adult-only consent gate | `vault/consent.py`, `app/service.py` |

---

## 8. Future Post-MVP Roadmap Notes

1. **Embedded `libadb-android` Android APK evaluation (`#57`, `CL-12`):** Evaluate replacing desktop-tethered `adb` with an on-device companion using `MuntashirAkon/libadb-android` (dual-licensed Apache-2.0 / GPL-3.0+, unaudited) to eliminate the dormant external Shizuku APK — **contingent on** Google Play self-ADB review, security audit, and monitoring Google Issue `526109803` (proposed loopback `adbd` restriction following `CVE-2026-0073`) and Android 17 `ACCESS_LOCAL_NETWORK` permissions.
2. **Parent-owned cloud sync via OAuth `drive.file` (`#52`, `CL-14`):** Reuse ADR-002's dual SHA-256/MD5 blob layout to sync encrypted blobs (`rclone crypt`-compatible or parent-owned envelope) directly into the parent's own Google Drive (`drive.file` narrow scope), OneDrive, or iCloud Drive — zero CombSmith storage custody.
3. **Hosted cloud legal, COPPA & age-signal gates (`#43`, `CL-13`):** Before any CombSmith-operated server stores user worlds, complete formal legal review covering COPPA Verifiable Parental Consent, GDPR-K, Texas SB 2420, and California AB 1043 (effective `2027-01-01` OS age-signal actual-knowledge rules), plus retention/deletion SLAs and Mojang EULA outcome (`#9`).
