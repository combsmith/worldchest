# Mojang Native-Backup & Platform Watch — WorldChest Evidence Programme

> NOT AN OFFICIAL MINECRAFT PRODUCT. NOT APPROVED BY OR ASSOCIATED WITH MOJANG OR MICROSOFT.

- **Story:** [`#14`](https://github.com/combsmith/worldchest/issues/14) (`EFR-7`, prev. `FR-7`)
- **Scope:** Time-boxed incumbent & access-layer watch (Check #1 during programme + Check #2 immediately before the Story `#15` decision comment). No standing monitor beyond the decision date unless the Decider revises `prd.md §11 #5`.
- **No-condition rule (`AC #3`):** A native feature triggers a `"no"` only if it closes the core gap (**automatic whole-Library mobile backup with versioned restore**). A one-World native export button is the `EFR-4` baseline, not a `"no"`.

---

## Check #1 — 2026-12-25

### 1. Mojang Feedback Threads (Mobile Export & Cloud Saves)

| Thread | URL | Status as of `2026-12-25` |
|---|---|---|
| World Save Manager for Minecraft Bedrock Mobile | `https://feedback.minecraft.net/hc/en-us/community/posts/41434704802061-World-Save-Manager-for-Minecraft-Bedrock-Mobile` | Automated CLI fetch blocked (`HTTP 403` Cloudflare); no announced/released mobile rollout cited in 2026 changelogs. Verify vote count in signed-in browser at Check #2. |
| Add an In-Game Export World Button for Mobile Devices | `https://feedback.minecraft.net/hc/en-us/community/posts/46820338260877-Add-an-In-Game-Export-World-Button-for-Mobile-Devices` | Automated CLI fetch blocked (`HTTP 403`); verify live status/votes at Check #2. |
| Import/Export or Storage Location for Minecraft Bedrock (esp Android) | `https://feedback.minecraft.net/hc/en-us/community/posts/48218526108429-Import-Export-or-Storage-Location-for-Minecraft-Bedrock-esp-Android` | Automated CLI fetch blocked (`HTTP 403`); verify live status/votes at Check #2. |
| 2026 Android transfer / multi-world export threads (`48357169179917`, `48592311964045`, `47928857228685`) | Referenced in Discussions `#33`, `#53` | Community requests remained active through 2026 with no native mobile whole-library transfer shipped. Verify live status in browser at Check #2. |

### 2. Bedrock Release Notes & Wiki Changelogs (`2026-08` – `2026-12-25`)

*Cross-checked against the primary URLs cited in Discussions `#31`, `#38`, `#58`, and `#63` (live re-fetch to refresh at Check #2).*

| Release | Date | URL | Finding | Closes Core Mobile Gap? |
|---|---|---|---|---|
| **Bedrock 26.40** | 2026-08-04 | `https://minecraft.wiki/w/Bedrock_Edition_26.40` | Added account-linked cloud storage **on Windows only**, capped at **4 GB per player**. | No (Windows-only, 4 GB cap, no mobile support) |
| **Bedrock 26.43** | 2026-08-07 | `https://minecraft.wiki/w/Bedrock_Edition_26.43` | Temporarily disabled Windows cloud storage after `MCPE-241385` locked players out of worlds. | No (disabled 3 days after launch) |
| **Bedrock 26.70** | 2026-12-08 | `https://minecraft.wiki/w/Bedrock_Edition_26.70` | Fixed `MCPE-227874` (`.mcworld` import while game open) and world save-on-suspend bugs. No mobile cloud save or re-enabled Windows cloud sync noted. | No (`EFR-4` baseline fix only) |
| **Bedrock Preview 27.0.22** | 2026-12-09 | `https://minecraft.wiki/w/Bedrock_Edition_Preview_27.0.22` | Added experimental `Compact Block Storage` chunk format ahead of Q1 2027 `27.0`; watch `MinimumCompatibleClientVersion` impact (`#63`). | No |

### 3. Adjacent First-Party & Access-Layer Signals (`CL-10`)

| Signal | Source / Date | Key Status | Relevance |
|---|---|---|---|
| **Minecraft Education Cloud Update (`1.21.03` / `1.21.93`)** | `https://education.minecraft.net/en-us/blog/cloud-update` (Discussion `#51`) | Live OneDrive world backup + version history on Education accounts. | Leading indicator of Mojang's cloud-backup design; supports retiring classroom segment (`CL-11`). |
| **Minecraft Realms tiers** | `https://www.minecraft.net/en-us/realms`, `https://minecraft.wiki/w/Realms` (Discussions `#32`, `#53`) | Core $3.99/mo (5 GB), Plus $7.99/mo (10 GB), new Pro $29.99/mo (25 GB, 50 players), 30-day free trial (3 world slots, manual one-world-at-a-time). | Realms covers single-world multiplayer + manual migration, not automatic whole-library local backup. |
| **Cross-platform OS transfer APIs** | Discussion `#46` (read 2026-12-04) | iOS 26.3 / Android 16 QPR2+ cross-platform transfer APIs exist; Android cloud Auto Backup capped at **25 MB/app**. No Mojang adoption confirmed. | Check `ALLOW_BACKUP` / `dataExtractionRules` (`CL-09`) and watch for Mojang opt-in. |
| **`RikkaApps/Shizuku` upstream health** | `https://github.com/RikkaApps/Shizuku` (Discussions `#37`, `#57`, read 2026-12-18) | Dormant since `v13.6.0` (2025-05-25; last push 2025-06-18; 589 open issues). Android 17 authorization broken (`#2180`, unmerged PRs `#2797`, `#2843`). | High dependency risk for Power mode if relying on external Shizuku APK. |
| **`MuntashirAkon/libadb-android` health** | `https://github.com/MuntashirAkon/libadb-android` (Discussion `#57`, read 2026-12-18) | Actively maintained (commits 2026-12-14); unaudited; dual-licensed Apache-2.0 / GPL-3.0+. | Candidate replacement to eliminate external Shizuku APK (`CL-12`). |
| **Google loopback-ADB restriction** | Google Issue Tracker `526109803` (Discussions `#25`, `#57`) | Proposal to restrict `adbd` away from `127.0.0.1` loopback after `CVE-2026-0073`; undecided as of 2026-12-18. | Threatens both Shizuku and embedded `libadb-android`; Desktop USB Companion hedges it. |

### Check #1 Classification (`AC #3`)

- **Core-gap `"no"` condition triggered as of `2026-12-25`?** **No.**
  Mojang has **not** shipped or announced automatic whole-library mobile backup with versioned restore on Android or iOS. Windows-only 4 GB cloud storage remains paused since August 2026. *(Owner: verify `feedback.minecraft.net` live vote/status tags in a browser at Check #2 and update `brief.md §6` row 5 once Check #2 completes.)*

---

## Check #2 — Pre-Decision Check (Complete Immediately Before Story `#15`)

| Check Item | Date Checked | Finding / Delta vs Check #1 | Triggers `"no"` condition? |
|---|---|---|---|
| `feedback.minecraft.net` threads (signed-in browser; votes + status tags) | `[PENDING]` | `[PENDING]` | `[ ]` yes / no |
| Latest Bedrock stable + preview release notes (post-`26.70` / `27.0`) | `[PENDING]` | `[PENDING]` | `[ ]` yes / no |
| Windows cloud storage (`26.43` pause status) & any mobile announcement | `[PENDING]` | `[PENDING]` | `[ ]` yes / no |
| Minecraft Education Cloud Update changes | `[PENDING]` | `[PENDING]` | `[ ]` yes / no |
| `RikkaApps/Shizuku`, `libadb-android`, Google Issue `526109803` | `[PENDING]` | `[PENDING]` | N/A (access risk) |
| `brief.md §6` row 5 updated with dated Result | `[PENDING]` | `[PENDING]` | — |
