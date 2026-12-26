---
artifact: implementation-readiness-report
project: worldchest
version: 0.1.0
date: 2026-12-25
verdict: READY FOR IMPLEMENTATION
---

# Implementation Readiness Report — WorldChest (v0.1.0)

> NOT AN OFFICIAL MINECRAFT PRODUCT. NOT APPROVED BY OR ASSOCIATED WITH MOJANG OR MICROSOFT.

**Secondary title:** WorldChest — backup, restore, and version history for Minecraft Bedrock worlds
**Publisher:** CombSmith LLC · **Direct contact:** `support@combsmith.com` · **Canonical URL:** `https://worldchest.combsmith.com/`

---

## 1. Readiness Verdict

> **VERDICT: `READY FOR IMPLEMENTATION (v0.1.0 Local-First & Parent-Owned Storage MVP)`**

The planning package (`architecture.md`, `ux-design-specification.md`, `epics.md`, and `sprint-status.yaml`) is internally consistent, zero-PII, compliant with Minecraft Usage Guidelines disclosures, and fully traceable across `FR-01`..`FR-16`, `NFR-01`..`NFR-10`, `ADR-001`..`ADR-007`, Epics `1`–`6`, and Stories `1.1`–`6.2`.

No blocker prevents writing and testing the local-first, zero-runtime-dependency Python 3.12 package (`src/worldchest/`). Pending human-only field evidence items (`#9`–`#13`) and post-MVP cloud/APK gates (`#43`, `#52`, `#57`) remain tracked below and block **commercial launch / hosted cloud**, not local-first v0.1.0 implementation.

---

## 2. Functional Requirements Traceability Matrix (`FR-01`..`FR-16`)

| FR | Requirement Summary | ADR(s) | Epic / Story | Target Module(s) | Verification Test Layer |
|---|---|---|---|---|---|
| `FR-01` | Brand compliance, secondary-title rule, full Mojang disclaimer, `CombSmith LLC`, `support@combsmith.com` | `ADR-006`, `ADR-007` | Epic 1 / `1.1` | `src/worldchest/brand.py` | Unit (`test_brand.py`) + E2E (CLI help & Web `official-disclaimer`/`publisher-footer`) |
| `FR-02` | Adult/parent-only guardian consent gate (`vault.json`), zero child PII, encryption mode notice | `ADR-001` | Epic 1 / `1.2` | `src/worldchest/vault/consent.py` | Unit (`test_consent.py`) + E2E (`POST /api/consent` gate before mutations) |
| `FR-03` | Local-first parent-owned Vault: `worldchest init` creates `vault.json`, `blobs/`, `snapshots/`, `receipts/`; refuses destructive re-initialization | `ADR-001`, `ADR-006` | Epic 1 / `1.3` | `src/worldchest/domain/models.py` | Unit (`test_models.py`, schema serialization parity; re-init refusal) |
| `FR-04` | Pure-Python Bedrock little-endian `level.dat` NBT parser (8-byte `<II` header, tags `0..12`, bounds/depth checked) | `ADR-004` | Epic 2 / `2.1` | `src/worldchest/domain/nbt.py` | Unit (`test_nbt.py`, fuzz/truncation/depth-limit fixtures) |
| `FR-05` | Codified user-content-only include/skip filter (POC crash skips + EULA/Marketplace skips + opt-ins) | `ADR-003` | Epic 2 / `2.2` | `src/worldchest/domain/filter.py` | Unit (`test_filter.py`, exhaustive path & traversal matrix) |
| `FR-06` | Content-addressed SHA-256 blob vault (`blobs/<first2>/<digest>`) with atomic writes & `.ldb` dedup | `ADR-001`, `ADR-002` | Epic 3 / `3.1` | `src/worldchest/vault/store.py` | Unit (`test_vault_store.py`, idempotency & atomic replace) |
| `FR-07` | Dual-hash snapshot manifests (SHA-256 + MD5 `usedforsecurity=False`) & dedup telemetry | `ADR-002` | Epic 3 / `3.2` | `src/worldchest/vault/store.py` | Unit (`test_vault_store.py`, repeat-backup dedup ratio) |
| `FR-08` | Full snapshot & blob integrity verification (missing/corrupt/size/hash mismatch detection) | `ADR-002` | Epic 3 / `3.3` | `src/worldchest/vault/store.py` | Unit (`test_vault_store.py`, bit-flip & deletion tests) |
| `FR-09` | Hardened `.mcworld` ZIP import/export (Zip-Slip, symlink, zip-bomb, duplicate entry, EULA filter) | `ADR-003`, `ADR-005` | Epic 4 / `4.1` | `src/worldchest/adapters/mcworld.py` | Unit (`test_mcworld.py`) + E2E (CLI & Web `.mcworld` round trip) |
| `FR-10` | Local / iOS `Files` directory scan & non-destructive staging restore (no symlink escape/overwrite) | `ADR-003`, `ADR-005` | Epic 4 / `4.2` | `src/worldchest/adapters/filesystem.py` | Unit (`test_filesystem_adapter.py`, conflict & leading-`-` IDs) |
| `FR-11` | Android `ADB` USB & Wireless Debugging `doctor()` & 6-digit `pair()` (Samsung/Family Link guidance) | `ADR-005` | Epic 4 / `4.3` | `src/worldchest/adapters/adb.py` | Unit (`test_adb_adapter.py`, injected runner) + E2E (`GET /api/adb/doctor`, `POST /api/adb/pair`) |
| `FR-12` | Android 14/15 `fuse-bpf` `ext_data_rw` pre-created directory dance & safe `./<id>` backup/restore | `ADR-003`, `ADR-005` | Epic 4 / `4.4` | `src/worldchest/adapters/adb.py` | Unit (`test_adb_adapter.py`, call-order & flag-injection assertions) |
| `FR-13` | Pre-restore `MinimumCompatibleClientVersion` compatibility guard (block downgrades unless overridden) | `ADR-004` | Epic 2 / `2.3`, Epic 5 / `5.1` | `src/worldchest/domain/compatibility.py`, `src/worldchest/app/service.py` | Unit (`test_compatibility.py`, `test_service.py`) + E2E (`409` / `compat-warning`) |
| `FR-14` | Point-in-time rewind & `"My World"` clutter review (default/blank/duplicate names, missing/corrupt `level.dat`, tiny saves) | `ADR-004` | Epic 2 / `2.3`, Epic 5 / `5.1` | `src/worldchest/domain/compatibility.py`, `src/worldchest/app/service.py` | Unit (`test_compatibility.py`, `test_service.py`) + E2E (`clutter-review` panel) |
| `FR-15` | Service orchestration, snapshot rewind & durable Criterion `(c)` receipts (`receipts/<id>.json`) | `ADR-001`..`ADR-006` | Epic 5 / `5.1` | `src/worldchest/app/service.py` | Unit (`test_service.py`) + E2E (`confirm-load` state transition) |
| `FR-16` | Parent-facing CLI and hardened localhost Web Companion UI/API (14 endpoints, WCAG 2.1 AA) | `ADR-006`, `ADR-007` | Epic 6 / `6.1`, `6.2` | `src/worldchest/cli.py`, `src/worldchest/__main__.py`, `src/worldchest/web/{server,ui}.py` | Unit (`test_cli.py`, `test_web_security.py`) + E2E (`test_cli_e2e.py`, `test_web_e2e.py`) |

---

## 3. Non-Functional Requirements Traceability Matrix (`NFR-01`..`NFR-10`)

| NFR | Requirement Summary | ADR(s) | Epic / Story | Verification Test Layer |
|---|---|---|---|---|
| `NFR-01` | Zero CombSmith server custody, zero telemetry, zero child PII (COPPA/GDPR-K/TX SB 2420/CA AB 1043) | `ADR-001` | `1.2`, `1.3`, `4.3`, `5.1` | Unit (`test_consent.py`, `test_models.py` schema check) + static audit (no network clients) |
| `NFR-02` | Delegate at-rest encryption (OS FileVault/BitLocker/`rclone crypt`); `md5(..., usedforsecurity=False)` only | `ADR-001`, `ADR-002` | `1.2`, `3.1`–`3.3` | Unit (`test_consent.py`, `test_vault_store.py`) + static security scan |
| `NFR-03` | Python 3.12 zero third-party runtime dependencies | `ADR-006` | `1.1`, `1.3`, `2.1`, `6.1` | Package metadata check (`dependencies = []`) + isolated stdlib import test |
| `NFR-04` | Localhost-only bind (`127.0.0.1`), 32-byte `X-WorldChest-Token` CSRF, `Host`/`Origin` checks, security headers | `ADR-007` | `6.2` | Unit (`test_web_security.py`) + E2E (`403` negative tests & header assertions) |
| `NFR-05` | NBT depth/size bounds, Zip-Slip/symlink/bomb limits, `shell=False` + `--` + `./<id>` safety | `ADR-003`, `ADR-004`, `ADR-005` | `2.1`, `2.2`, `2.3`, `4.1`–`4.4` | Unit adversarial tests across `nbt`, `filter`, `mcworld`, `filesystem`, `adb` |
| `NFR-06` | Atomic writes (`tmp + os.replace`), non-destructive staging, zero source deletions, no silent overwrites | `ADR-002`, `ADR-005` | `1.2`, `3.1`–`3.3`, `4.2`, `4.4`, `5.1` | Unit fault/conflict tests + E2E rewind preservation checks |
| `NFR-07` | WCAG 2.1 AA (landmarks, `>= 4.5:1` contrast, keyboard nav, `:focus-visible`, `aria-live`, plain language) | `ADR-007` | `6.1`, `6.2` | Unit/E2E HTML structure assertions + manual keyboard/contrast check |
| `NFR-08` | Automated brand, disclaimer, publisher, direct-contact & EULA-exclusion assertions | `ADR-003`, `ADR-007` | `1.1`, `2.2`, `4.1`, `6.1`, `6.2` | Unit + E2E assertions on `brand.py`, CLI help, `GET /`, `.mcworld` filter |
| `NFR-09` | Streaming bounded-memory hashing & LevelDB `.ldb` multi-version deduplication efficiency | `ADR-002`, `ADR-005` | `3.1`–`3.3`, `4.4` | Unit (`test_vault_store.py` verifying chunked read + dedup ratio) |
| `NFR-10` | TDD-first testability, deterministic fake `adb` runner, stable `data-testid` contract, clean lint/typecheck/coverage | `ADR-006`, `ADR-007` | `1.3`, `2.3`, `5.1`, `6.1`, `6.2` | CI (`pytest`, coverage, lint, gitleaks, E2E selector checks) |

---

## 4. Cross-Artifact Consistency Verification

- **Naming & Disclaimer:** All 4 planning markdown artifacts (and `sprint-status.yaml` header comment) carry the verbatim Mojang disclaimer, `CombSmith LLC`, `support@combsmith.com`, canonical `https://worldchest.combsmith.com/`, and secondary-title rule. Zero PII appears anywhere.
- **Module Map Parity:** Every module referenced in `epics.md` matches `architecture.md` §4 verbatim (`src/worldchest/{__init__,__main__,brand,cli}.py`, `domain/{models,nbt,filter,compatibility}.py`, `vault/{consent,store}.py`, `adapters/{mcworld,filesystem,adb}.py`, `app/service.py`, `web/{server,ui}.py`, `tests/unit/`, `tests/e2e/`).
- **API & Schema Parity:** All 14 REST endpoints in `architecture.md` §6 map directly to `Story 6.2`, `ux-design-specification.md` Flows 1–5, and the 3 Draft 2020-12 JSON schemas (`vault.json`, `snapshots/<id>.json`, `receipts/<id>.json`).
- **UX Token & Test ID Parity:** Color tokens match `https://worldchest.combsmith.com/` (`#fbfbfa`/`#0f1415`, `#ffffff`/`#161d1e`, `#14191a`/`#eaf0ef`, `#556065`/`#9fb0b1`, `#2563eb`/`#60a5fa`), and all core `data-testid` selectors (`official-disclaimer`, `consent-form`, `device-wizard`, `backup-btn`, `snapshots-list`, `restore-form`, `load-verification-list`, etc.) are documented once and cited consistently.
- **Org Governance:** Zero modifications to org-managed workflow stubs, `CODEOWNERS`, `CLAUDE.md`, `.gitleaks.toml`, or `.gitignore`. No vendored-framework installs.

---

## 5. Pending Human-Only Field Evidence & Post-MVP Gates

These items require human action, real physical devices, or external legal replies. They do **not** block v0.1.0 local-first implementation, but they **must** close before commercial launch, public paid distribution, or hosted cloud work:

| Issue / Ref | Item | Owner | Blocks v0.1.0 Local Code? | Blocks Commercial / Cloud? |
|---|---|---|---|---|
| `#9` (`FR-5`, `CL-02`) | Send written inquiry to Mojang Brand / Partnerships and log reply/non-reply outcome | Decider / Owner | No | Yes (commercial launch gate) |
| `#10` (`FR-1`, `CL-08`) | Set Conversion threshold & publish Fake Door on `https://worldchest.combsmith.com/` | Decider / Owner | No | Yes (demand validation) |
| `#11` (`FR-2`, `CL-07`) | Conduct 5 adult parent interviews (zero child participation, zero PII) | Decider / Owner | No | Yes (demand validation) |
| `#12` (`FR-3`, `CL-06`) | Run 3 unaided Wireless Debugging hallway tests (note `pairing_complete_at`, Family Link, storage mode) | Decider / Owner | No | Yes (onboarding validation) |
| `#13` (`FR-4`, `CL-04`, `CL-05`) | 1-day `.mcworld` + iOS `Files` spike on Bedrock `>= 26.70` + 232-world `MinimumCompatibleClientVersion` read | Decider / Owner | No | Yes (platform validation) |
| Criterion `(c)` | Live fresh-device end-to-end restore with zero crashes and every world opened in-game | Owner + Tester | No (built & fake-E2E tested) | Yes (`brief.md §7` graduation) |
| `#57` / `#52` / `#43` | `libadb-android` APK audit, OAuth `drive.file` sync, hosted cloud COPPA/TX SB 2420/CA AB 1043 legal review | Post-MVP | No | Yes (post-v0.1.0 roadmap) |

---

## 6. Residual Risks & Mitigations

| Risk | Likelihood | Impact | Mitigation in v0.1.0 |
|---|---|---|---|
| Bedrock `27.0` (Q1 2027) raises `MinimumCompatibleClientVersion` or introduces `Compact Block Storage` | High | High | `domain/nbt.py` + `domain/compatibility.py` block unsafe downgrades by default (`409`) |
| Android loopback `adbd` restriction (Google Issue `526109803`) or Android 17 `ACCESS_LOCAL_NETWORK` | Medium | High | USB `adb` + local/iOS `Files` + `.mcworld` adapters remain unaffected |
| Bedrock `File Storage Location` set to `Application` hides worlds from `Android/data` | Medium | High | `device-wizard` explicitly instructs parents to check `Settings > Storage` |
| Unverified real-device `fuse-bpf` OEM quirks (Samsung One UI vs Pixel) | Medium | Medium | `ext_data_rw` pre-created directory dance + `./<id>` prefixing + mandatory live Criterion `(c)` receipt |
| Parent disables OS disk encryption | Low–Medium | High | Consent flow surfaces OS FileVault/BitLocker/`rclone crypt` guidance explicitly |
