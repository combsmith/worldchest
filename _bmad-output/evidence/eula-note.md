# EULA and Usage Guidelines Note — WorldChest Legal Gate

> NOT AN OFFICIAL MINECRAFT PRODUCT. NOT APPROVED BY OR ASSOCIATED WITH MOJANG OR MICROSOFT.

- **Story:** [`#9`](https://github.com/combsmith/worldchest/issues/9) (`EFR-5`, prev. `FR-5`, `SM-4`)
- **Date read:** 2026-12-25 (cross-checked against Discussion [`#41`](https://github.com/combsmith/worldchest/discussions/41) research dated 2026-11-27)
- **Status:** Desk read complete — awaiting owner send of written question to Mojang (`AC #3`) and `brief.md §6` row 4 update (`AC #4`)
- **Cost guardrail:** $0 counsel / legal fees (desk read + one written inquiry only)

---

## 1. Primary Sources Read & Verbatim Clauses (`AC #1`)

### Minecraft End User License Agreement (EULA)
- **URL:** `https://www.minecraft.net/en-us/eula` (fetched and read `2026-12-25`)
- **Commercial-use rule:**
  > *"Do not distribute or make commercial use of anything we've made without our permission."*
- **Definition of "what we've made":**
  > *"It also includes updates, patches, downloadable or Marketplace content, add-ons, or modified versions of a game, part of those things, merchandise, audio-visual content, or anything else we've made."*
- **User-owned content:**
  > *"The Microsoft Services Agreement says “Your Content remains Your Content”, and that applies to Minecraft. We don't own the original stuff that you create."*
- **Third-party tools & services:**
  > *"It's also important for us that 3rd party tools/services don't seem "official" as we can't guarantee their quality. It's part of the responsibility we have to the customers of Minecraft. Make sure that you read through our Minecraft Usage Guidelines"*

### Minecraft Usage Guidelines
- **URL:** `https://www.minecraft.net/en-us/usage-guidelines` (fetched and read `2026-12-25`)
- **Commercial-use rule:**
  > *"Do not make commercial use or commercially exploit anything that we have made unless these guidelines say it’s okay"*
- **Non-advisory policy & unlisted categories:**
  > *"We are not able to give advice about whether a specific project does or does not comply with these guidelines. If you are unsure, you should speak to an attorney for help."*
  - *Category gap:* The Guidelines address servers, mods, videos/streams, books, and hand-crafted items, **but contain no dedicated permission section for standalone companion backup apps or utilities.** The only app example governs naming: *"“Minecraft – the ultimate help app” (we’re not cool with this)"*.
  - *Cross-check from Discussion `#41` (2026-11-27 read, not re-extracted verbatim in the 2026-12-25 spot check):* Discussion `#41` also quotes the Guidelines' general catch-all stating that things not covered and not otherwise approved should not be done without written permission, and notes the Realms reference to `"your Content (e.g., the worlds that you create)"`. Re-verify both paragraphs in a browser before citing them externally.
- **Mandatory disclosures & exact disclaimer wording (`AC #5`):**
  > *"Who the publisher, manufacturer, seller, organizer and/or owner are"*
  > *"Whom to contact about the product, service, or any related purchases and the contact method (chat and forum links are not acceptable methods)"*
  > *"Prominently include the disclaimer similar to the following: “NOT AN OFFICIAL MINECRAFT [PRODUCT/SERVICE/EVENT/etc.]. NOT APPROVED BY OR ASSOCIATED WITH MOJANG OR MICROSOFT” on your product, listing, description, website/webpage, and all other related materials."*
  - Reflected in [`brand-checklist.md`](./brand-checklist.md) Sections 2–3.

## 2. Market Precedent (Context Only — Not Permission)

`Backup for Minecraft PE (Backup Chest)` (`com.ferrarini.android.backup`) has operated on Google Play with in-app purchases (~3.8M installs per AppGoblin citations in Discussion `#41` and `#26`). Long-running commercial presence signals practical tolerance for user-world backup utilities, **not** formal Mojang permission or immunity from enforcement.

## 3. Verdict & What Would Change It (`AC #2`)

- **Verdict:** **`unclear`**
  - Not explicitly `permitted`, because the Usage Guidelines have no permission clause for paid standalone companion/backup utilities.
  - Not clearly `prohibited`, because the EULA protects user-created content (*"Your Content remains Your Content"*), and WorldChest intends to store only a player's own local world saves—never Mojang game binaries, updates, Marketplace items, or add-ons—while following the secondary-title Naming Rule and full Disclaimer.
- **What would change the verdict to `permitted`:**
  1. Written permission or explicit no-objection from Mojang Brand / Partnerships, **or**
  2. An updated Usage Guidelines section authorizing paid third-party backup tools for user-created saves, **or**
  3. Formal opinion from IP counsel confirming that user-initiated storage of `"Your Content"` with zero Mojang assets and nominative secondary-title reference falls outside *"commercial use of anything we've made"*.
- **What would change the verdict to `prohibited`:**
  1. Written objection, cease-and-desist, or store takedown from Mojang / Microsoft, **or**
  2. Expanding product scope to copy, unlock, or redistribute Mojang game files, licensed/encrypted Marketplace content, or add-ons across accounts.
- **Interaction with `SM-4` (`change-list.md` row `CL-02`):** Without a bounded exit rule, `"unclear"` would block approval indefinitely—and because Mojang states it cannot advise on individual projects, a written inquiry may yield no substantive ruling. Row `CL-02` in [`change-list.md`](./change-list.md) (accepted `2026-12-25`) and `prd.md §10 SM-4` now carry a risk-bounded exit rule (user-created world saves only + full `CL-03` disclosures + no Mojang objection).

---

## 4. Written Inquiry to Mojang (`AC #3` — Owner Action Required)

**Official channels listed on `minecraft.net/en-us/usage-guidelines` (verified `2026-12-25`):**
1. Minecraft Help Center form: `https://help.minecraft.net/`
2. Minecraft Partnerships / Brand portal: `https://www.minecraft.net/en-us/partner` (shortlink `https://aka.ms/mc-partnerships`)

**Paste-ready draft (do not send automatically — owner sends):**

> Subject: Question on Usage Guidelines — independent backup utility for user-created Minecraft Bedrock worlds (WorldChest)
>
> Hello Mojang Brand / Partnerships team,
>
> CombSmith LLC is evaluating **WorldChest** (`https://worldchest.combsmith.com/`), an independent, parent-run, local-first backup and version-history utility (the parent owns the storage; nothing is uploaded to any CombSmith endpoint) designed so families do not lose their own locally stored Minecraft Bedrock worlds when switching or losing a phone or tablet.
>
> To ensure compliance with the Minecraft EULA and Usage Guidelines:
> - WorldChest backs up **only** a player's own user-created local world save data. It does not bundle, modify, unlock, or redistribute Minecraft game binaries, updates, Marketplace content, or add-ons.
> - "Minecraft" appears only as a secondary descriptor ("backup for Minecraft Bedrock worlds"), never in our brand, domain, handles, or package names.
> - Every page and listing prominently carries the disclaimer: `"NOT AN OFFICIAL MINECRAFT PRODUCT. NOT APPROVED BY OR ASSOCIATED WITH MOJANG OR MICROSOFT."` along with CombSmith LLC as publisher and `support@combsmith.com` as direct support contact.
>
> Before building a commercial product, could you confirm whether Mojang has any brand or EULA objection to this use case, or whether a formal partnership request is required?
>
> Thank you,
> Don Petry — CombSmith LLC (`support@combsmith.com`)

### Send & Reply Tracking Block

| Field | Value |
|---|---|
| Send channel | `[PENDING — owner chooses Help form or Partnerships portal]` |
| Send date | `[PENDING]` |
| Ticket / reference ID | `[PENDING]` |
| Reply date / outcome | `[PENDING — or "no reply as of YYYY-MM-DD"]` |
| `brief.md §6` row 4 updated | `[PENDING]` |
