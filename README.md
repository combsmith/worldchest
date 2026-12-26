# WorldChest

Local-first backup, restore, and version history for Minecraft Bedrock worlds, so
a kid's worlds survive a new phone, a cracked screen, or a bad update, and can
be rewound to an earlier save on parent-owned storage.

> NOT AN OFFICIAL MINECRAFT PRODUCT. NOT APPROVED BY OR ASSOCIATED WITH MOJANG
> OR MICROSOFT. "Minecraft" is used only as a secondary title, never in the
> brand, domain, handles, or package names, per the Minecraft Usage Guidelines.

**Status:** MVP `v0.1.0` (`STACK=backend-python`, Python 3.12+, zero external runtime dependencies).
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
- **Parent Web Companion UI:** localhost (`127.0.0.1`) dashboard served by `worldchest serve` with CSRF protection for reviewing worlds, snapshots, and restores.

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

# Back up a local com.mojang folder (or --adb <serial>) into the vault
.venv/bin/worldchest backup --folder /path/to/com.mojang

# List stored snapshots
.venv/bin/worldchest snapshots

# Verify snapshot blob integrity
.venv/bin/worldchest verify --snapshot <snapshot-id>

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

WorldChest `v0.1.0` is strictly local-first and parent-owned: no cloud backend, no telemetry, and no transmission of player worlds or minor personal data off the parent's device. Any future cloud-storage tier requires parent-consent flows and minor-data handling safeguards before storing user content.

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
