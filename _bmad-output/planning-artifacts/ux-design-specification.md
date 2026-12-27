---
artifact: ux-design-specification
project: worldchest
version: 0.3.0
status: in-progress
last_updated: 2026-12-27
---

# UX Design Specification — WorldChest (v0.1.0 baseline → v0.2.0 hardening → v0.3.0 Android companion)

> NOT AN OFFICIAL MINECRAFT PRODUCT. NOT APPROVED BY OR ASSOCIATED WITH MOJANG OR MICROSOFT.

**Secondary title:** WorldChest — backup, restore, and version history for Minecraft Bedrock worlds
**Publisher:** CombSmith LLC · **Direct contact:** `support@combsmith.com` · **Canonical URL:** `https://worldchest.combsmith.com/`

---

## 1. Audience & UX Principles

**Primary user / buyer:** Non-technical parent or guardian protecting a child's Minecraft Bedrock worlds on phones and tablets. Children are never asked to configure WorldChest, submit data, or run setup steps.

1. **Plain English over protocol jargon:** Translate `MinimumCompatibleClientVersion`, `fuse-bpf`, LevelDB `.ldb`, and `adb` states into clear parent sentences (*"Your phone needs Wireless debugging turned on once"*, *"This world was saved in a newer version of Minecraft"*). Keep technical details inside collapsible `<details>` disclosures when needed for troubleshooting.
2. **Honest verification (Criterion c):** Never show a green "Restored!" checkmark for checksum verification alone. Separate **"Files copied & checksums verified"** from **"Confirmed opens in Minecraft"** until the parent checks off each world in-game.
3. **Zero silent overwrites or surprises:** Always preview what will be backed up, skipped (and why: crash-risk vs Marketplace/EULA vs opt-in), flagged as clutter, or blocked by version mismatch before mutating anything.
4. **Reversible and calm:** No countdowns, urgency copy, upsells, or dark patterns (`SM-C1`). Destructive wording is absent because restores are non-destructive by design.
5. **Single-surface brand continuity:** Match the calm, editorial visual palette and clarity of `https://worldchest.combsmith.com/` with automatic light/dark adaptation.

---

## 2. Visual Design Tokens

Tokens mirror `https://worldchest.combsmith.com/` directly, ensuring seamless continuity between the public site and the localhost Web Companion.

### 2.1 Color Palette (`prefers-color-scheme`)

| Token | Light Mode (default) | Dark Mode | Usage |
|---|---|---|---|
| `--bg` | `#fbfbfa` | `#0f1415` | Page canvas background |
| `--panel` | `#ffffff` | `#161d1e` | Cards, forms, modals, header/footer surfaces |
| `--ink` | `#14191a` | `#eaf0ef` | Primary headings & body copy |
| `--muted` | `#556065` | `#9fb0b1` | Secondary labels, helper captions, skipped counts |
| `--accent` | `#2563eb` | `#60a5fa` | Primary CTA buttons, active tab indicators, links |
| `--accent-ink` | `#ffffff` | `#0b1220` | Text placed directly on `--accent` buttons |
| `--border` | `#dde2e4` | `#273234` | Hairline card borders & table dividers |
| `--ok-bg` / `--ok-ink` | `#ecfdf5` / `#065f46` | `#052e23` / `#6ee7b7` | Verified / compatible badges |
| `--warn-bg` / `--warn-ink` | `#fffbeb` / `#92400e` | `#3a2605` / `#fcd34d` | Clutter flags, unknown version, pending in-game check |
| `--err-bg` / `--err-ink` | `#fef2f2` / `#991b1b` | `#3b1212` / `#fca5a5` | Blocked downgrade, failed checksum, error alerts |
| `--focus` | `#2563eb` | `#93c5fd` | `3px solid` `:focus-visible` outline (`outline-offset: 2px`) |

**Contrast check:**
- Light: `#14191a` on `#fbfbfa` (> 16:1), `#556065` on `#ffffff` (~6.4:1), `#ffffff` on `#2563eb` (~5.1:1).
- Dark: `#eaf0ef` on `#0f1415` (> 15:1), `#9fb0b1` on `#161d1e` (~7.5:1), `#0b1220` on `#60a5fa` (~7.3:1).
- All body and button pairs exceed WCAG 2.1 AA (`4.5:1`).

### 2.2 Typography, Spacing & Layout

- **Font stack:** System sans-serif (`system-ui, -apple-system, "Segoe UI", Roboto, sans-serif`); monospace (`ui-monospace, SFMono-Regular, Menlo, monospace`) only for pairing codes, world IDs, snapshot IDs, and short checksum prefixes.
- **Scale:** Base `16px` (`line-height: 1.55`), `h1` `clamp(1.6rem, 2.5vw, 2.1rem)`, `h2` `1.25rem`, minimum text `14px` (except uppercase disclaimer micro-label at `>= 12px` bold with `>= 4.5:1` contrast).
- **Spacing:** 4px grid (`4, 8, 12, 16, 24, 32px`), max container width `1040px`, generous card padding (`20px–24px`), minimum interactive target height `44px`.
- **Responsive breakpoints:** Single-column stack below `768px`; 2-column summary/action grids at `768px+`; sticky minimal section nav on `1024px+` without obscuring content on zoom up to `200%`.
- **Reduced motion:** Wrap any transition in `@media (prefers-reduced-motion: no-preference)`.

---

## 3. Permanent Brand Disclaimer & Publisher Placement

Required on **every** view and state (setup gate, active workspace, empty states, error pages, printed/saved reports, CLI header/help):

1. **Top compliance banner (`data-testid="official-disclaimer"`):** Persistent, visible without scrolling on initial load (`>= 12px`, high contrast, not dismissible):
   > `NOT AN OFFICIAL MINECRAFT PRODUCT. NOT APPROVED BY OR ASSOCIATED WITH MOJANG OR MICROSOFT.`
2. **Header title:** `WorldChest` followed by secondary descriptor `backup, restore, and version history for Minecraft Bedrock worlds` (never `"Minecraft WorldChest"`).
3. **Footer block (`data-testid="publisher-footer"`):** Always displays publisher **`CombSmith LLC`**, direct email link **`support@combsmith.com`** (never chat/forum-only), canonical URL `https://worldchest.combsmith.com/`, and a reminder that WorldChest copies only user-created local world saves.
4. **CLI parity:** `worldchest --help` and status/summary commands print the disclaimer sentence, publisher, and `support@combsmith.com`.

---

## 4. Core User Flows

### Flow 1: Adult Consent & Vault Setup

**Goal:** Ensure an adult parent/guardian explicitly acknowledges local-only storage, encryption responsibility, and parent-only operation before any world data is accessed.

1. Parent launches `worldchest serve` (opens `http://127.0.0.1:<port>`) and sees the permanent disclaimer banner, brand header, and the **Adult Setup & Vault** card (`data-testid="consent-form"`).
2. Reassurance bullets state plainly: *"Your worlds stay on this computer"*, *"CombSmith never receives your files or any child's information"*, *"Backups leave out Marketplace/add-on files and crash-prone cache files"*.
3. OS encryption guidance card prompts parent to confirm their storage choice:
   - `os_managed` (recommended): macOS FileVault, Windows BitLocker, or Linux LUKS enabled.
   - `rclone_crypt`: encrypted sync folder managed by the parent.
   - `unencrypted_acknowledged`: local folder without encryption (shows gentle caution note).
4. Parent checks two required boxes:
   - *"I am an adult parent or guardian (not a child)."*
   - *"I understand WorldChest stores backups locally in the folder I choose and sends nothing to CombSmith."*
5. Parent clicks **Save & Continue** (`data-testid="grant-consent-btn"`, `POST /api/consent`), or can later click **Revoke Consent** (`data-testid="revoke-consent-btn"`, `POST /api/consent` with `{"revoke": true}`). Inline confirmation appears in an `aria-live="polite"` status region, and the main Backup, Devices, Snapshots, Audit, Diff, and Receipts tabs unlock. On refresh, `refreshAll()` checks `statusRes.data.consent` before calling `/api/snapshots` or `/api/receipts` and clears DOM inventories cleanly when unconsented or revoked (matching initialized-vault read gating in `ADR-001`). Attempting to trigger `/api/scan`, `/api/backup`, `/api/audit`, `/api/snapshots/diff`, `/api/mcworld/import`, `/api/snapshots/{id}/worlds/{world_id}/mcworld`, or `/api/restore` (or reading `/api/snapshots` / `/api/receipts` on an initialized revoked vault) before step 5 or after revoking consent fails cleanly with `403` and an accessible prompt focusing the consent card.

### Flow 2: Guided Device Diagnostics & Wireless Pairing

**Goal:** Help a non-technical parent connect an Android phone/tablet (USB or Wi-Fi) without Shizuku or terminal commands.

1. Parent opens **Device Setup** (`data-testid="device-wizard"`), which runs `GET /api/adb/doctor` automatically on load and on **Re-check Device** click.
2. Diagnostic cards translate raw status into plain actions:
   - **Computer helper (`adb`):** Found / Not found (shows calm OS install note if missing).
   - **Connected phone/tablet:** Device model & Android version, or *"No device connected yet"*.
   - **Minecraft app check:** Installed / Not detected; surfaces Bedrock `ALLOW_BACKUP` and parsed `dataExtractionRules` findings from `dumpsys package com.mojang.minecraftpe` (`FR-11`), and reminds parent that Minecraft `File Storage Location` must be `External` for whole-library access.
3. **OEM & supervision callouts (always visible inside collapsible helper cards):**
   - **Samsung `Auto Blocker`:** *"On Samsung Galaxy phones, Auto Blocker blocks USB and Wireless setup. Open Settings → Security and privacy → Auto Blocker to turn it off temporarily while backing up, then turn it back on."*
   - **Google Family Link:** *"If Developer options are greyed out or say 'Blocked by admin', the child's device is supervised by Family Link. A parent must enable Developer options temporarily from the Family Link app on their own phone."*
4. **Wireless Debugging 6-digit pairing sub-flow:**
   - Guided 3-step visual checklist (Wi-Fi on → tap Build number 7 times → open Wireless debugging → *Pair device with pairing code*).
   - Form fields: `IP address & port` (example `192.168.1.20:37123`) and `6-digit pairing code` (`inputmode="numeric"`, `maxlength="6"`, `autocomplete="one-time-code"`).
   - **Pair Phone** calls `POST /api/adb/pair`, showing success or specific remediation (wrong port/expired code/different Wi-Fi network).
5. Parent also sees **Alternative options** right below: *"Use a folder copied from your phone or iPad/iPhone Files app"* and *"Import a single `.mcworld` file"*.

### Flow 3: Backup, LevelDB Dedup Savings & `"My World"` Clutter Review

**Goal:** Scan a library, explain what is kept vs skipped, flag messy/duplicate saves, create a deduplicated snapshot, and celebrate real storage savings.

1. Parent picks a source (`Android device` or `Local / iOS Files folder`), leaves opt-ins (`Screenshots/`, `custom_skins/`) unchecked by default (plain checkboxes to include), and optionally fills a selective-world filter inside `#backup-form` (`FR-07`, defaulting to all worlds), then clicks **Scan Worlds** (`POST /api/scan`).
2. **Pre-backup summary card** shows:
   - Total worlds found and estimated size.
   - **Safety Filter Breakdown (`skipped_by_category`):** file counts **and** byte totals skipped per category — **Skipped for stability** (`ud*.dat`, `minecraftpe/`, `archive.zip`, `db/LOCK`) and **Skipped to protect licensed/Marketplace items** (`resource_packs/`, `behavior_packs/`, `premium_cache/`, `*.ent`, etc.), plus opt-in excluded counts/bytes.
3. **`"My World"` Clutter Review Panel** (`#clutter-review`, `data-testid="clutter-review"`):
   - Surfaces the `skipped_by_category` safety-filter breakdown alongside all 6 clutter warning pills (`FR-14`): `default_name` (`Default name ("My World")`), `blank_name` (`Blank name`), `duplicate_name` (`Duplicate name`), `missing_level_dat` (`Missing level.dat`), `corrupt_level_dat` (`Corrupt level.dat`), and `tiny_save` (`Tiny save`), plus safe warnings for unreadable world directories.
   - Parent can expand each row to inspect folder ID, last played date, and world size — helping them spot junk copies without deleting anything automatically.
4. Parent clicks **Create Backup** (`data-testid="backup-btn"`, `POST /api/backup`, sending optional `world_ids` when selective-world filtering is active). Progress text announces via `aria-live="polite"`.
5. **Completion & Dedup Savings banner:**
   - Displays **Raw world size**, **New data stored** (tiny on repeat backups thanks to immutable LevelDB `.ldb` deduplication!), and **Space saved (`XX%`)**.
   - Lists the new snapshot in **Snapshots** (`#snapshots`, `data-testid="snapshots-list"`) with per-snapshot **Verify Integrity** (`POST /api/snapshots/{id}/verify`) and a **Verify Entire Vault** control (`data-testid="verify-vault-btn"`, `POST /api/vault/verify`, auditing all snapshots, receipts, and orphaned/corrupt/misplaced blobs per `FR-08`).

### Flow 4: Safe Non-Destructive Restore & `MinimumCompatibleClientVersion` Guard

**Goal:** Restore selected worlds (or a whole snapshot) onto a new device/folder without crashes, overwrites, or silent downgrade corruption.

1. Parent opens **Restore** (`data-testid="restore-form"`), selects a snapshot from `snapshots-list`, chooses destination (`Android device` or `Local / iOS Files folder`), and optionally selects specific worlds (defaults to all worlds).
2. Parent enters or confirms the **Target Minecraft version** (e.g., `26.70`).
3. WorldChest checks each world's parsed `MinimumCompatibleClientVersion` and displays clear status pills per world:
   - **Compatible** (`--ok-bg`): safe for target Minecraft version.
   - **Unknown version** (`--warn-bg`): missing metadata; advises checking after restore.
   - **Blocked — newer Minecraft needed** (`--err-bg`): e.g., world saved in `27.0` cannot safely load on `26.70`.
4. Clicking **Restore Selected Worlds** calls `POST /api/restore`. If any selected world is `incompatible` and override is unchecked, server returns `409 Conflict`, and UI presents a calm warning dialog explaining why the world was held back with two options:
   - **Skip incompatible world(s) and restore the rest** (recommended default).
   - **Explicitly override risk** (checkbox with clear *"This world may crash or fail to open on an older version"* text).
5. All restores are **non-destructive**: any pre-existing worlds directory is rotated to a timestamped backup folder (`<dir>_pre_worldchest_<timestamp>` locally, or `files/games_pre_worldchest_<timestamp>` over ADB) and recorded as `staged_backup_path` in the receipt; existing data is never deleted (`rm -rf`), and Android 14/15 `am force-stop`, `fuse-bpf` directory creation, safe `./<world_id>` extraction, and `chmod -R g+rwX` run invisibly behind the scenes. Each world also exposes a **Download `.mcworld`** link for single-world fallback (`GET /api/snapshots/{id}/worlds/{world_id}/mcworld`).

### Flow 5: Rewind & Criterion `(c)` In-Game Load Confirmation Checklist

**Goal:** Let parents rewind to an earlier snapshot when a bad update or grief breaks a world, then complete the real-world load verification required by `brief.md §7` Criterion `(c)`.

1. Parent picks an older snapshot from **Snapshots** (`data-testid="snapshots-list"`), compares its date and world list, and clicks **Rewind to This Snapshot** (pre-fills Flow 4 with that snapshot selected).
2. After restore completes, the UI scrolls smoothly (if motion allowed) to **Restore Receipts & Load Check** (`data-testid="load-verification-list"`).
3. Receipt header distinctly separates two facts:
   - Badge 1: **Checksums & inventory match** (`SHA-256 + MD5 OK`) — does *not* complete verification.
   - Badge 2: **In-game check status:** `Waiting for you to open worlds in Minecraft` (`verified_world_ids` incomplete) → changes to `All worlds confirmed loading` only when every restored `world_id` is checked and saved in `verified_world_ids`.
4. Checklist table lists every restored world (`world_id`) and `staged_backup_path`, with accessible per-world confirmation checkboxes (`Loaded OK`).
5. Parent clicks **Save Load Check** (`data-testid="confirm-load-btn"`, `POST /api/receipts/{id}/confirm-load` with `{"verified_world_ids": [...]}`), persisting the durable receipt (`receipts/<id>.json`). If any world fails to open, leave it unchecked, rewind to an earlier snapshot, or contact `support@combsmith.com`.

### Flow 6: Read-Only Library Readiness & Bedrock `27.0` Version Audit (`v0.2.0`, `FR-17`)

**Goal:** Let parents preview whether a local library, Android device, or snapshot is ready for migration or Bedrock `27.0` without creating backups or touching source files.

1. Parent opens **Readiness Audit** (`data-testid="audit-form"`), selects source (`Local / iOS Files folder`, `Android device`, or `Existing snapshot`), optionally enters a target Minecraft version (e.g., `27.0`), and clicks **Run Readiness Audit** (`data-testid="audit-submit-btn"`, `POST /api/audit`).
2. Read-only results render inside `data-testid="audit-results"` with plain-language badges (never color alone):
   - **Library size bucket:** `<4_gb`, `4_to_10_gb`, `10_to_25_gb`, or `gt_25_gb`.
   - **Substitute-limit flags:** warns when library exceeds Android 25 MB Auto Backup (`exceeds_android_25mb_autobackup`), Realms 3-slot trial (`exceeds_realms_3_slot_trial`), or paused 4 GB cloud cap (`exceeds_4gb_cloud_cap`).
   - **Version & risk distributions:** `min_version_distribution`, `last_opened_version_distribution`, `experimental_world_ids`, compatibility summary against the optional target version, and 6-flag clutter counts.
3. Explicitly notes that the audit is strictly read-only and sends zero data off-device.

### Flow 7: Read-Only Snapshot Comparison / Rewind Diff (`v0.2.0`, `FR-18`)

**Goal:** Let parents compare two historical snapshots before rewinding so they know exactly which worlds and saves changed.

1. Parent opens **Compare Snapshots** (`data-testid="diff-form"`), picks **From snapshot** and **To snapshot**, and clicks **Compare** (`data-testid="diff-submit-btn"`, `GET /api/snapshots/diff?from=<id>&to=<id>`).
2. Read-only diff summary renders inside `data-testid="diff-results"`:
   - Counts and grouped rows for **Added**, **Removed**, **Modified**, and **Unchanged** worlds.
   - Per-world byte delta, file-count delta, LevelDB `.ldb` delta, content-hash changed file count, and `LevelName` / `MinimumCompatibleClientVersion` changes.
3. Leaves all snapshots and local worlds untouched; parents can navigate back to Flow 5 to rewind once satisfied.

---

## 5. WCAG 2.1 AA Accessibility Requirements

- **Landmarks & structure:** `<header>`, `<nav aria-label="Main navigation">`, `<main id="main-content">`, `<footer>`, plus a visually hidden **Skip to main content** link first in tab order. Exactly one `<h1>` per page and logical `<h2>`/`<h3>` nesting.
- **Color & contrast:** Minimum `4.5:1` for normal text, `3:1` for large text and UI boundaries; never rely on color alone — pair every status color with text labels and explicit icons/symbols (`[OK]`, `[!]`, `[X]`).
- **Keyboard operation:** All tabs, accordions (`<details>`/`<summary>`), checkboxes, pairing inputs, dialogs, and checklist controls work with `Tab`, `Shift+Tab`, `Enter`, `Space`, and `Escape` without keyboard traps.
- **Focus management:** Visible `3px solid var(--focus)` outline (`outline-offset: 2px`) on every focusable element. Move focus to inline error summaries on failed submit and back to the trigger on dialog close.
- **Screen-reader semantics:**
  - Every input has a programmatic `<label for="...">` and error text linked via `aria-describedby` + `aria-invalid="true"`.
  - Dynamic operation progress/results render inside `role="status" aria-live="polite"`; blocking errors use `role="alert" aria-live="assertive"`.
  - Buttons show unambiguous accessible names (e.g., `Verify integrity of snapshot 2026-12-25` rather than repeated bare `Verify`).
- **Zoom & reflow:** No horizontal scrolling at `320px` CSS width or `200%` browser zoom; tabular layouts stack into labeled cards on narrow viewports.
- **Touch/pointer size:** Minimum `44×44px` hit area on primary controls, checkboxes, and nav buttons.

---

## 6. E2E `data-testid` Catalog

Every E2E test selector below is a stable contract shared between `src/worldchest/web/ui.py` and `tests/e2e/`:

| `data-testid` | Surface / Element | Purpose |
|---|---|---|
| `official-disclaimer` | Persistent top compliance banner | Verifies full Mojang disclaimer text is rendered on every load |
| `publisher-footer` | Persistent footer element | Verifies `CombSmith LLC` and `support@combsmith.com` are visible |
| `status-live-region` | `aria-live="polite"` status banner | Announces scan, backup, verify, restore, and save confirmations |
| `status-summary` | Vault & consent summary card | Displays initialization status, consent state, and storage metrics |
| `consent-form` | Adult consent & vault setup form | Drives Flow 1 adult confirmation & revocation |
| `guardian-label-input` | Text input inside `consent-form` | Adult parent/guardian label (`guardian_label`) |
| `adult-confirm-checkbox` | Checkbox inside `consent-form` | Adult parent/guardian confirmation toggle (`guardian_confirmed_adult`) |
| `consent-local-checkbox` | Checkbox inside `consent-form` | Local-only zero-custody acknowledgement toggle |
| `grant-consent-btn` | Primary button inside `consent-form` | Calls `POST /api/consent` to record consent |
| `revoke-consent-btn` | Secondary button inside `consent-form` | Calls `POST /api/consent` with `{"revoke": true}` |
| `device-wizard` | Device diagnostics & Wireless Pairing section | Displays `adb` doctor state, Samsung `Auto Blocker` & Family Link help |
| `adb-doctor-refresh-btn` | Button inside `device-wizard` | Re-runs `GET /api/adb/doctor` |
| `adb-pair-form` | Wireless Debugging pairing form | Submits `host_port` and 6-digit `pairing_code` to `POST /api/adb/pair` |
| `backup-form` | Source scan & backup form | Selects source kind, path/serial, note, and opt-in media toggle |
| `scan-btn` | Source scan trigger button | Calls `POST /api/scan` to preview worlds & safety filter counts |
| `clutter-review` | `"My World"` clutter review panel | Lists default/blank/duplicate/corrupt/tiny world flags |
| `backup-btn` | Create Backup primary button | Calls `POST /api/backup` and triggers dedup summary |
| `dedup-savings` | Snapshot dedup summary banner | Displays total bytes, newly stored bytes, and deduplicated bytes |
| `mcworld-import-form` | `.mcworld` single-world import form | Calls `POST /api/mcworld/import` |
| `snapshots-list` | Vault snapshots list container | Lists snapshots with verify, rewind, and `.mcworld` export actions |
| `restore-form` | Safe non-destructive restore & rewind form | Selects snapshot, destination, target version, override checkbox |
| `compat-warning` | Downgrade incompatibility alert | Shown when `MinimumCompatibleClientVersion` blocks a restore (`409`) |
| `restore-submit-btn` | Submit button inside `restore-form` | Calls `POST /api/restore` |
| `load-verification-list` | Restore receipts & Criterion `(c)` checklist | Shows staged backup path and per-world load checkboxes |
| `confirm-load-btn` | Save Load Check button | Calls `POST /api/receipts/{id}/confirm-load` |
| `selective-world-ids-input` | Optional world-ID filter inside `#backup-form` *(additive `v0.2.0`)* | Passes optional `world_ids` for selective-world backup (`FR-07`) |
| `verify-vault-btn` | `"Verify Entire Vault"` control inside `#snapshots` *(additive `v0.2.0`)* | Triggers whole-vault integrity verification across snapshots, receipts & blobs (`FR-08`) |
| `audit-form` | Read-only Library Readiness Audit form *(additive `v0.2.0`)* | Submits folder/ADB/snapshot + optional target version to `POST /api/audit` (`FR-17`) |
| `audit-submit-btn` | Run Readiness Audit button *(additive `v0.2.0`)* | Triggers read-only `POST /api/audit` |
| `audit-results` | Readiness Audit results panel *(additive `v0.2.0`)* | Renders size buckets, substitute caps, version distributions, experimental IDs & clutter |
| `diff-form` | Snapshot Comparison / Rewind Diff form *(additive `v0.2.0`)* | Selects `from` and `to` snapshot IDs for `GET /api/snapshots/diff` (`FR-18`) |
| `diff-submit-btn` | Compare Snapshots button *(additive `v0.2.0`)* | Triggers read-only `GET /api/snapshots/diff?from=<id>&to=<id>` |
| `diff-results` | Snapshot Diff results panel *(additive `v0.2.0`)* | Displays added/removed/modified/unchanged worlds, deltas, hash changes & version shifts |

---

## 7. Mobile App Companion Flow (`v0.3.0`, Android `com.combsmith.worldchest`)

Four sequential, plain-language steps inside one scrollable parent screen carrying the official Minecraft disclaimer, `CombSmith LLC`, and `support@combsmith.com`:

1. **Step 1 — Adult Guardian Consent:** Requires both the explicit `18+` checkbox and `consent-local-checkbox` (local-only, zero-custody acknowledgement, matching Flow 1), guardian label input, and Save/Revoke Consent buttons. Zero child identifiers requested.
2. **Step 2 — Choose Cloud or Device Backup Folder:** Launches Android `ACTION_OPEN_DOCUMENT_TREE` so the parent selects their preferred folder (local device, SD card, USB drive, or a locally synced cloud folder) with persistent URI access. Note that Google Drive and OneDrive do not support `ACTION_OPEN_DOCUMENT_TREE` directory selection directly; direct OAuth cloud adapters follow under `#52`.
3. **Step 3 — Connect On-Device Wireless Debugging:** Guides one-time pairing without a PC or separate Shizuku install (`Open Developer Options`, `Start Pairing Notification` with inline 6-digit `RemoteInput`, manual `Port + 6-Digit Code` fallback, `Connect + Run Doctor`). Clearly warns when Minecraft is set to `Application` storage that switching to `External` does not move older worlds.
4. **Step 4 — Scan, Back Up, Verify, Export, Restore & Confirm Load:** Plain-language buttons for `Scan Worlds`, `Back Up Worlds`, `Verify Vault`, `Export .mcworld` (via `FileProvider`), non-destructive `Restore Latest Snapshot` (rotating prior `games/` first), and Criterion `(c)` `Confirm Load` receipt recording (`FR-15`, `receipts/<id>.json`).
