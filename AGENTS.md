# AGENTS.md

This repository follows the organization-wide development standards defined in
[`combsmith/.github/AGENTS.md`](https://github.com/combsmith/.github/blob/main/AGENTS.md).

Read that file before making changes that touch CI, agent configuration, repo
settings, or labels. Repo-specific deviations, if any, are documented below.

## Project overview

WorldChest backs up, restores, and versions local Minecraft Bedrock worlds for
young players on phones and tablets; parents are the buyer. The brief, the n=1
proof (232 worlds migrated S22 → S24 by hand), and the open legal and platform
questions are in
[combsmith/incubator discussion #5](https://github.com/combsmith/incubator/discussions/5).
The incubation package (brainstorm, market research, brief, OST, PRD) is in
[`_bmad-output/planning-artifacts/`](./_bmad-output/planning-artifacts/), and
validation evidence lives in [`_bmad-output/evidence/`](./_bmad-output/evidence/);
consult them before implementing changes, per the org `AGENTS.md` BMAD rules.

## Architecture

- **Stack:** `STACK=backend-python` (Python 3.12+, zero external runtime dependencies).
- **Storage model:** local-first, parent-owned vault for `v0.3.0` (no CombSmith cloud storage of minor data).
- **Android mobile companion (`android/`):** standalone pure Java 17 + Groovy Gradle `9.9.4` app (`com.combsmith.worldchest`, `minSdk 30`, `targetSdk 36`, zero `.kt`/`.kts`, zero `gradle-wrapper.jar`) embedding `libadb-android:3.1.1` (`Apache-2.0`; transitive `LGPL-3.0` `spake2-android:2.2.1` tracked under `#57`) and user-selected SAF `StorageTarget` vaults matching Python `v1` schemas byte-for-byte.
- **Package layout (`src/worldchest/`):** hexagonal architecture separating pure domain logic from I/O adapters:
  - `src/worldchest/domain/` — world metadata, Include/Skip filtering, `level.dat` compatibility & 6-flag clutter checks, library readiness audit (`audit.py`), snapshot diff (`diff.py`), and invariants
  - `src/worldchest/vault/` — content-addressed local vault storage, LevelDB `.ldb` deduplication, `.vault.lock` consent gating, and POSIX `dir_fd` + `O_NOFOLLOW` helpers (`_dirfd.py`)
  - `src/worldchest/adapters/` — `.mcworld` import/export, local/iOS folder adapter, and ADB transport for Android backup/restore
  - `src/worldchest/app/` — backup, scan, readiness audit, snapshot diff, restore, verify, and version-history use cases
  - `src/worldchest/web/` — localhost (`127.0.0.1`) parent web companion UI (`POST /api/audit`, `GET /api/snapshots/diff`, `POST /api/vault/verify`, and core backup/restore routes)

## Development Standards

- Follow the path-scoped Python rules in
  [`.github/instructions/python.instructions.md`](./.github/instructions/python.instructions.md).
- Practice strict **TDD** (write failing tests before implementation) and keep changes small and cohesive.
- Apply **SOLID/DDD** boundaries: keep domain rules pure and independent of filesystem, subprocess, and HTTP adapters.
- **Fail loud:** raise explicit domain exceptions with context; never swallow errors silently.
- Type annotations are required everywhere (`mypy --strict`).
- Zero inline static-analysis suppression markers anywhere in the repository.

## Local Development Commands

- Install (dev virtualenv): `.venv/bin/pip install -e ".[dev]"`
- Dev run (Parent Web Companion UI on localhost): `.venv/bin/worldchest serve`
- Test: `.venv/bin/pytest`
- Lint: `.venv/bin/ruff check src tests`
- Format check: `.venv/bin/ruff format --check src tests`
- Typecheck: `.venv/bin/mypy --strict src tests`
- Android build, lint & unit tests: `JAVA_HOME=/opt/homebrew/opt/openjdk@21/libexec/openjdk.jdk/Contents/Home ANDROID_HOME=/Users/dj/Library/Android/sdk gradle -p android test lintDebug assembleDebug`

## Required Environment Variables

- None required.
- Optional:
  - `WORLDCHEST_VAULT` — override the default local vault directory path.
  - `ADB_PATH` — override the `adb` binary path for Android device operations.

## Testing

- Tests live in `tests/unit/` and `tests/e2e/` (`e2e` marker for full-stack functional requirement tests).
- CI enforces **>= 90% branch coverage** via `pytest-cov` (`coverage.xml` emitted for SonarCloud).
- Every behavioral change must land with unit tests (and E2E tests for CLI/workflow flows).

## Security & Secrets

- Never commit secrets, credentials, API keys, or minor PII (`gitleaks` runs in CI via `.gitleaks.toml` and push protection).
- The parent web companion UI binds strictly to `127.0.0.1` and requires CSRF token protection on state-changing requests.
- Validate all external paths and archive entries against Zip-Slip/path traversal, unsafe tar extraction, and unsanitized ADB arguments (never invoke `shell=True`).
- Keep local vault artifacts (`.worldchest-vault/`) out of Git.

## Rules specific to this repository

- **Naming (Minecraft Usage Guidelines).** The brand is WorldChest. "Minecraft"
  appears only as a secondary title ("backup for Minecraft worlds"), never in the
  brand, domain, handles or package names. Every listing, site, and user-facing
  surface must carry the NOT AN OFFICIAL MINECRAFT PRODUCT disclaimer.
- **Minors' data.** Storing kids' worlds is COPPA / GDPR-K territory: treat any
  stored world data as a minor's data and design parent-consent flows and data
  handling before any backend stores user content.
- **Language instruction files.** [`.github/instructions/python.instructions.md`](./.github/instructions/python.instructions.md)
  is deployed for `STACK=backend-python` and should remain synchronized with
  `combsmith/.github`.
- **Frameworks are vendored, not installed.** BMAD and other agent frameworks
  come from `combsmith/.github-private` or `software-factory` as `git subtree`;
  never run `npx bmad-method install` here.
- **Stubs are org-managed.** The `.github/workflows/*.yml` thin-caller stubs
  (excluding `ci.yml`, which is explicitly designated a `CUSTOMIZE-PER-STACK`
  workflow per its header), `CODEOWNERS`, `CLAUDE.md`, `.gitleaks.toml` and
  the `.gitignore` secrets baseline are synced by org automation; do not
  hand-edit them.
