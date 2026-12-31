# WorldChest

Local-first backup, restore, and version history for Minecraft Bedrock worlds, so
a kid's worlds survive a new phone, a cracked screen, or a bad update, and can
be rewound to an earlier save on parent-owned storage.

> NOT AN OFFICIAL MINECRAFT PRODUCT. NOT APPROVED BY OR ASSOCIATED WITH MOJANG
> OR MICROSOFT. "Minecraft" is used only as a secondary title, never in the
> brand, domain, handles, or package names, per the Minecraft Usage Guidelines.

**Status:** `v0.4.0` (`STACK=backend-python`, Python 3.12+ zero runtime dependencies, plus standalone pure Java 17 Android companion under `android/`).
Published by **CombSmith LLC** (`support@combsmith.com`) at
[worldchest.combsmith.com](https://worldchest.combsmith.com/).
Planning artifacts (brainstorm, market research, decision brief, OST, and PRD) live in
[`_bmad-output/planning-artifacts/`](./_bmad-output/planning-artifacts/), and
validation evidence lives in [`_bmad-output/evidence/`](./_bmad-output/evidence/)
(seeded from [combsmith/incubator discussion #5](https://github.com/combsmith/incubator/discussions/5)).

## Features

- **Local-first vault:** content-addressed backup storage owned entirely by the parent on local disk (`.worldchest-vault/` or `WORLDCHEST_VAULT`).
- **LevelDB `.ldb` deduplication:** shares immutable `.ldb` chunks across snapshots so repeated backups stay fast and compact.
- **Crash-safe Include/Skip filter:** excludes transient/locked files that break naive file-copy migrations.
- **`level.dat` `MinimumCompatibleClientVersion` guard:** warns before restoring worlds whose saved client version is incompatible with the target device.
- **Android 14/15 `fuse-bpf` `ext_data_rw` restore:** supports safe ADB restore paths compatible with scoped Android storage permissions.
- **`.mcworld` import/export:** portable archive backup and restore with Zip-Slip path validation.
- **Library readiness audit (`worldchest audit`):** read-only size-bucket, substitute-cap (`25 MB` Android Auto Backup, `3-slot` Realms trial, `4 GB` cloud cap), Bedrock version-distribution, experimental-world, compatibility, and 6-flag clutter report across folders, ADB devices, and snapshots.
- **Snapshot diff (`worldchest diff`):** side-by-side comparison of two snapshots showing added, removed, modified, and unchanged worlds, byte/file/LDB deltas, hash-changed file counts, renames, and `MinimumCompatibleClientVersion` shifts.
- **Whole-vault integrity audit & selective backup:** `verify --all`, streaming `backup --world-id`, `skipped_by_category` telemetry, Android `dataExtractionRules` diagnostics, and optional `export-mcworld --target-version` downgrade guard.
- **Parent Web Companion UI:** localhost (`127.0.0.1`) dashboard served by `worldchest serve` with CSRF protection for reviewing worlds, readiness audits, snapshot diffs, snapshots, and restores.
- **On-Device Android Companion (`android/`):** standalone Java 17 app (`minSdk 30`, `targetSdk 36`) embedding loopback Wireless Debugging (`libadb-android:3.1.1` under `Apache-2.0`; transitive `LGPL-3.0` `spake2-android:2.2.1` tracked under `#57` before Play Store distribution) and user-selected SAF `StorageTarget` vaults with recoverable `.next`/`.bak` commit protection and byte-compatible `v1` schemas. Note: Google Drive and OneDrive Android apps omit SAF directory-tree picking (direct OAuth adapter tracked under `#52`).

## Installation

Requires Python 3.12+.

```bash
python3.12 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

## CLI Quickstart

```bash
# Inspect available commands
.venv/bin/worldchest --help

# Initialize the local vault and record adult parent/guardian consent
.venv/bin/worldchest init
.venv/bin/worldchest consent --adult --guardian "Parent"

# Back up a local com.mojang folder (or --adb <serial>) into the vault (repeatable --world-id)
.venv/bin/worldchest backup --folder /path/to/com.mojang

# Run a read-only readiness & Bedrock 27.0 compatibility audit (no snapshot created)
.venv/bin/worldchest audit --folder /path/to/com.mojang --target-version 27.0

# List stored snapshots and compare any two snapshots
.venv/bin/worldchest snapshots
.venv/bin/worldchest diff --from <snapshot-a> --to <snapshot-b>

# Verify one snapshot or the entire vault (manifests, receipts, and sharded blobs)
.venv/bin/worldchest verify --snapshot <snapshot-id>
.venv/bin/worldchest verify --all

# Export a single world to .mcworld with optional target-version downgrade protection
.venv/bin/worldchest export-mcworld --snapshot <snapshot-id> --world-id <world-id> \
  --output world.mcworld --target-version 26.70

# Restore a snapshot (add --world-id <id> to rewind selectively while keeping sibling worlds)
.venv/bin/worldchest restore --snapshot <snapshot-id> --folder /path/to/destination

# Confirm restored worlds opened cleanly in-game
.venv/bin/worldchest confirm-load --receipt <receipt-id> --world-id <world-id>
```

Set `WORLDCHEST_VAULT` to choose a custom vault directory, or `ADB_PATH` to specify a custom `adb` binary when working with Android devices.

## Parent Web Companion UI

Start the local web interface:

```bash
.venv/bin/worldchest serve
```

The server binds exclusively to `127.0.0.1` so world data stays on the parent's machine, and enforces CSRF tokens on state-changing requests.

## Privacy (COPPA / GDPR-K)

WorldChest `v0.4.0` is strictly local-first and parent-owned: no CombSmith cloud backend, no telemetry, and no transmission of player worlds or minor personal data to CombSmith servers. Parents choose their own backup folder during setup. Any future hosted cloud-storage tier requires parent-consent flows and minor-data handling safeguards before storing user content. See [`CHANGELOG.md`](./CHANGELOG.md) for release history.

## Working here

Read [`AGENTS.md`](./AGENTS.md) first for development standards, testing requirements (`>= 90%` branch coverage), and security rules. Frameworks such as BMAD are vendored from `combsmith/.github-private` or `software-factory`, never installed per repo.

---

## 💼 Commercial Support & Enterprise Services

This project is open source and free for the community. For enterprise deployments, proprietary integration, and priority service, commercial support and custom engineering are provided through [CombSmith LLC](https://combsmith.com):

- **Standard SLA & Priority Support:** $199/month per organization
  - Guaranteed 24-hour issue triage
  - Dedicated private communications channel
  - Upstream bug-fix and security patch prioritization
- **Custom MCP Development & Architecture Advisory:** $250/hour
  - Custom tool, prompt, and resource connector implementation
  - Security audit and containerized deployment assistance
  - Tailored agentic workflow integration

For commercial invoicing, custom service agreements, or enterprise purchase orders, contact **support@combsmith.com** or visit [combsmith.com](https://combsmith.com).
