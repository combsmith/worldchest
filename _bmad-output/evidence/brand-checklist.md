# Brand-Compliance Checklist — WorldChest Evidence Programme

> NOT AN OFFICIAL MINECRAFT PRODUCT. NOT APPROVED BY OR ASSOCIATED WITH MOJANG OR MICROSOFT.

- **Story:** [`#8`](https://github.com/combsmith/worldchest/issues/8) (`EFR-6`, prev. `FR-6`)
- **Status:** Draft — ready to freeze before `EFR-1` Fake Door launch (`#10`)
- **Date drafted:** 2026-12-25
- **Canonical domain:** `https://worldchest.combsmith.com/` (standardized 2026-12-23, PR [`#62`](https://github.com/combsmith/worldchest/pull/62))
- **Sources:** [`../../AGENTS.md`](../../AGENTS.md), [`../planning-artifacts/prd.md`](../planning-artifacts/prd.md) (`EFR-6`, `§3 Glossary`), [`eula-note.md`](./eula-note.md) (`EFR-5`), [Minecraft Usage Guidelines](https://www.minecraft.net/en-us/usage-guidelines) (verified 2026-12-25)

Every public page, handle, listing, Discussion comment, recruitment post, and evidence note published under the WorldChest evidence programme must pass this checklist **before** going live.

---

## 1. Naming Rule (`Story #8 AC #1`)

Verbatim rule from `AGENTS.md` and `prd.md §3`:

- **Brand:** `WorldChest`
- **Rule:** `"Minecraft"` appears **only** as a secondary title (e.g., `"backup for Minecraft worlds"`), **never** in the brand, domain, handles, or package names.

| Surface | Compliant example | Prohibited example |
|---|---|---|
| Page title / tagline | `WorldChest — backup for Minecraft Bedrock worlds` | `Minecraft WorldChest` or `WorldChest for Minecraft®` |
| Domain | `worldchest.combsmith.com` | `minecraftworldchest.com` or `mcbackup.com` |
| Social handles | `@worldchest` | `@minecraftbackup` or `@mcworldchest` |
| Repo / packages | `combsmith/worldchest`, `worldchest` (PyPI/npm) | `minecraft-world-backup`, `com.combsmith.mcworlds` |

## 2. Official Disclaimer (`Story #8 AC #2`)

Short form carried in this repo and programme:

> NOT AN OFFICIAL MINECRAFT PRODUCT. NOT APPROVED BY OR ASSOCIATED WITH MOJANG OR MICROSOFT.

**Usage Guidelines check (`2026-12-25`):** A direct read of `https://www.minecraft.net/en-us/usage-guidelines` confirmed Mojang's exact required template:

> *"Prominently include the disclaimer similar to the following: “NOT AN OFFICIAL MINECRAFT [PRODUCT/SERVICE/EVENT/etc.]. NOT APPROVED BY OR ASSOCIATED WITH MOJANG OR MICROSOFT” on your product, listing, description, website/webpage, and all other related materials."*

Using `PRODUCT` (or `SERVICE` when referring solely to a hosted service) matches the official wording requirement.

## 3. Responsible Party & Direct Contact (`CL-03` — Usage Guidelines Clause)

In addition to the disclaimer sentence above, the Usage Guidelines (`2026-12-25`) require every public product page and listing to clearly state:

- **Responsibility & Publisher:** `CombSmith LLC` (not Mojang or Microsoft) is the publisher and owner responsible for WorldChest.
- **Direct Contact Method:** `support@combsmith.com` (Mojang explicitly specifies: *"chat and forum links are not acceptable methods"*).

> Apply this disclosure on the `EFR-1` Fake Door page (`#10`) and any future app-store listing; accepted by the Decider on `2026-12-25` (`CL-03` in [`change-list.md`](./change-list.md)) and active in `prd.md` `v2.0`.

## 4. Asset & Content Scope Guardrails

- [ ] No official Minecraft logos, Mojang logos, Creeper/grass-block art, game fonts, audio, or screenshots implying endorsement.
- [ ] No suggestion that WorldChest is endorsed, verified, or supported by Mojang or Microsoft.
- [ ] Product descriptions scope backups strictly to the player's **own user-created local worlds** — never claiming to copy, unlock, or redistribute Marketplace content, add-ons, or Mojang game files (see [`eula-note.md`](./eula-note.md)).
- [ ] No urgency copy, countdowns, or dark patterns (`SM-C1`).

## 5. Surface-by-Surface Pre-Publish Checklist (`Story #8 AC #3, #4`)

| Surface | Story | Naming rule passes? | Disclaimer shown? | Publisher + direct email (`CL-03`)? | No Mojang assets / Marketplace claims? | Sign-off date |
|---|---|---|---|---|---|---|
| Fake-door page (`https://worldchest.combsmith.com/`) | `#10` (`EFR-1`) | `[ ]` | `[ ]` | `[ ]` | `[ ]` | Pending launch |
| Optional post-loss recovery guide page (`#64`) | `#10` (`EFR-1`) | `[ ]` | `[ ]` | `[ ]` | `[ ]` | If published |
| Domain, handles & package placeholders (`worldchest.combsmith.com`, PyPI/npm `worldchest`) | `#8` (`EFR-6`) | `[ ]` | N/A (link to site) | `[ ]` | `[ ]` | Pending check |
| GitHub Discussion comments describing WorldChest (incl. Discussion `#6` decision summary) | `#15` (`EFR-8`) | `[ ]` | `[ ]` | N/A | `[ ]` | Pending post |
| Parent interview / hallway recruitment posts or social posts | `#11` (`EFR-2`), `#12` (`EFR-3`) | `[ ]` | `[ ]` (when describing product) | `[ ]` | `[ ]` | Pending posts |
| Public repo evidence notes (`_bmad-output/evidence/*.md`) | `#8`–`#15` | `[ ]` | `[ ]` | N/A | `[ ]` | `2026-12-25` (drafts) |

## 6. Baseline Check of Live `https://worldchest.combsmith.com/` (`2026-12-25`)

Verified via HTTP fetch of the currently deployed `brand-ops-site` placeholder page on `2026-12-25`:

- **Naming rule:** Pass — `<title>WorldChest — backup for Minecraft Bedrock worlds</title>`, `<h1>WorldChest</h1>`, secondary-title tagline.
- **Disclaimer:** Pass — displays `"NOT AN OFFICIAL MINECRAFT PRODUCT. NOT APPROVED BY OR ASSOCIATED WITH MOJANG OR MICROSOFT."` plus the secondary-title explanation.
- **Publisher / responsible party:** Partial — footer displays `Comb Smith` linking to `https://combsmith.com/`; standardize to `CombSmith LLC` (matching `README.md`) when publishing the `EFR-1` Fake Door.
- **Direct contact:** Pass (with verification note) — footer carries a Cloudflare-obfuscated mailto link (`support@combsmith.com` pattern); confirm the decoded address resolves to `support@combsmith.com` and is clearly labeled as the contact email when replacing the placeholder with the `EFR-1` Fake Door copy.
- **Status:** Placeholder *"In development"* page only (links to GitHub and PyPI); must be **re-checked** against Section 5 when replaced by the `EFR-1` ~$5/mo Family-plan Fake Door page.
