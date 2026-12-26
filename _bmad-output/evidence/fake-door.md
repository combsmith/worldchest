# Fake-Door Pre-Registration & Results — WorldChest Evidence Programme

> NOT AN OFFICIAL MINECRAFT PRODUCT. NOT APPROVED BY OR ASSOCIATED WITH MOJANG OR MICROSOFT.

- **Story:** [`#10`](https://github.com/combsmith/worldchest/issues/10) (`EFR-1`, prev. `FR-1`; `SM-2`, `SM-C1`)
- **Status:** Protocol & recording template ready — human field execution pending as of 2026-12-25
- **Target URL:** `https://worldchest.combsmith.com/` (standardized 2026-12-23, PR [`#62`](https://github.com/combsmith/worldchest/pull/62))
- **Publisher & direct contact:** `CombSmith LLC` (`support@combsmith.com`)
- **Target launch window (`CL-08`):** Late-December 2026 / January 2027 post-holiday device-upgrade window *(replaces passed pre-December 2026 proposal rejected in `CL-16`)*

> **Public-repo privacy rule:** Never commit waitlist email addresses, IP logs, or personal identifiers here. Store adult waitlist submissions offline in the designated provider only, and record **only** aggregate visitor and sign-up counts in Section 5.

---

## 1. Pre-Registration Block (Freeze & Date *Before* First Visitor)

All fields below **must** be filled in and dated by the Decider before `https://worldchest.combsmith.com/` accepts its first Fake-Door visitor (`EFR-1`, `SM-2`):

| Parameter | Pre-Registered Value | Date Frozen |
|---|---|---|
| Conversion threshold (`SM-2` pass bar) | `[PENDING HUMAN LAUNCH — set % sign-ups / unique sessions]` | `[PENDING]` |
| Minimum visitor floor (below this, `SM-2` is inconclusive) | `[PENDING HUMAN LAUNCH — set N unique sessions]` | `[PENDING]` |
| Test window (`start` – `end`) | `[PENDING HUMAN LAUNCH — late-Dec 2026 / Jan 2027]` | `[PENDING]` |
| Primary `SM-2` channel tag (`CL-08`) | `[PENDING HUMAN LAUNCH — e.g., owner_channel; secondary guide #64 reported separately]` | `[PENDING]` |
| Analytics provider & Measurement ID | Google Analytics 4 (`G-RKM2V4WQ9D`) — confirm event-only / minimal anonymous session config before launch | `[PENDING]` |
| Analytics retention period | `[PENDING HUMAN LAUNCH — e.g., 2 months / 14 months GA4 setting]` | `[PENDING]` |
| Waitlist storage destination & deletion date | `[PENDING HUMAN LAUNCH — adult email + timestamp only; no payment]` | `[PENDING]` |
| Privacy notice / consent wording URL or text | `[PENDING HUMAN LAUNCH — confirm notice covers anonymous session + adult email]` | `[PENDING]` |
| Ad spend ceiling | `$0` (owner's own organic channels only; no paid acquisition) | `2026-12-25` |

---

## 2. Positioning & Brand-Compliant Copy Draft (`CL-03`, `CL-08`)

Draft copy prepared to pass [`brand-checklist.md`](./brand-checklist.md):

- **Page `<title>` / `<h1>`:** `WorldChest` — *Backup, restore, and version history for Minecraft Bedrock worlds*
- **Hero / value proposition (`CL-08`):**
  > Keep every Minecraft Bedrock world your child has built across a new phone, cracked screen, or bad update — and rewind to an earlier save without technical guesswork.
  >
  > - **Whole-library, load-verified backups:** Built around the safe file set so restored worlds actually open without crashing.
  > - **Why built-in phone backups fall short:** Device-to-device switch tools (like Smart Switch) need the old phone working and can leave corrupt saves, while Android's cloud Auto Backup caps apps at 25 MB.
  > - **Why Realms doesn't cover a whole library:** Realms' free trial holds 3 world slots at a time and moves worlds one by one — it doesn't archive an entire local library with automatic version history.
- **Tested pricing disclosure (`EFR-1`):**
  > **Family plan — ~$5/month** *(planned; join the waitlist to hear when it opens — no payment is taken today and no product is delivered on this page).*
- **Adult-only gate (required *before* email input field):**
  > `[ ]` **I confirm I am an adult parent or legal guardian (18+).** Children must **not** submit their own email address. No child name, age, or world data is collected on this page.
  >
  > Email address input remains disabled / rejected until this checkbox is checked.
- **Required footer disclosures (`CL-03`):**
  > **NOT AN OFFICIAL MINECRAFT PRODUCT. NOT APPROVED BY OR ASSOCIATED WITH MOJANG OR MICROSOFT.**
  >
  > Published by **CombSmith LLC** (`https://combsmith.com/`). WorldChest backs up only a player's own user-created local world save data and never copies, unlocks, or redistributes Marketplace items, add-ons, or Mojang files. Questions? Email **support@combsmith.com**.

---

## 3. Analytics, Anonymous Channel Tagging & Privacy Guardrails (`CL-08`)

- **Waitlist submission payload:** adult email address + UTC submission timestamp + confirmation boolean (`adult_18_plus: true`). **No** name, **no** child data, **no** payment details, **no** link to analytics session ID.
- **Session analytics (`GA4 G-RKM2V4WQ9D`):**
  - Record an anonymous session identifier, page-view timestamp, and optional coarse `channel` tag (e.g., `owner_channel`, `recovery_guide` `#64`, `direct`).
  - Disable Google Signals / ad personalization / email-to-session linkage before launch.
  - Pre-register in Section 1 which `channel` value(s) count toward `SM-2` so publishing an optional post-loss recovery guide page (`#64`) cannot skew conversion silently.
  - Verify whether cookie/consent banners are required for the target audience geography before enabling `G-RKM2V4WQ9D`.
- **Anti-gaming counter-metric (`SM-C1`):** No countdown timers, fake scarcity, urgency banners, or dark patterns. Rate against the pre-set threshold — not raw list size — decides `SM-2`.

---

## 4. Pre-Publish `brand-checklist.md` Verification

| Check | Requirement | Status |
|---|---|---|
| Naming rule | `WorldChest` brand; `"Minecraft"` strictly secondary title | `[PENDING HUMAN LAUNCH]` |
| Official Disclaimer | Full Usage Guidelines notice prominently displayed | `[PENDING HUMAN LAUNCH]` |
| Publisher & direct contact (`CL-03`) | `CombSmith LLC` (not `Comb Smith`) + visible `support@combsmith.com` (decode check vs Cloudflare obfuscation) | `[PENDING HUMAN LAUNCH]` |
| User-content scope & no Mojang assets | No official logos/art; states user-created worlds only | `[PENDING HUMAN LAUNCH]` |
| Adult 18+ gate before email field | Required checkbox enforced; zero child data collected | `[PENDING HUMAN LAUNCH]` |
| Zero payment / no urgency copy (`SM-C1`) | Waitlist only, ~$5/mo Family plan clearly labeled planned | `[PENDING HUMAN LAUNCH]` |

---

## 5. Results Table (Aggregate Counts Only)

*No live Fake-Door campaign has launched as of `2026-12-25`. Do not fill in estimates or placeholder counts.*

| Channel | Date Range | Unique Sessions (`Visitors`) | Adult Waitlist Sign-Ups | Conversion Rate (`Sign-Ups / Visitors`) | Meets Floor? | Meets Threshold? |
|---|---|---|---|---|---|---|
| Primary (`SM-2` channel) | `[PENDING HUMAN LAUNCH]` | `[PENDING HUMAN LAUNCH]` | `[PENDING HUMAN LAUNCH]` | `[PENDING HUMAN LAUNCH]` | `[PENDING HUMAN LAUNCH]` | `[PENDING HUMAN LAUNCH]` |
| Optional recovery guide (`#64`, secondary) | `[PENDING HUMAN LAUNCH]` | `[PENDING HUMAN LAUNCH]` | `[PENDING HUMAN LAUNCH]` | `[PENDING HUMAN LAUNCH]` | N/A | N/A |
| **Total (informational only)** | `[PENDING HUMAN LAUNCH]` | `[PENDING HUMAN LAUNCH]` | `[PENDING HUMAN LAUNCH]` | `[PENDING HUMAN LAUNCH]` | — | — |
