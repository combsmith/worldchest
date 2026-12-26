# Planning artifacts

> NOT AN OFFICIAL MINECRAFT PRODUCT. NOT APPROVED BY OR ASSOCIATED WITH MOJANG OR MICROSOFT.

Planning artifacts for **WorldChest** (backup, restore, and version history for Minecraft Bedrock
worlds), published by **CombSmith LLC** (`support@combsmith.com`). Originally seeded from
[`combsmith/incubator` `ideas/worldchest/`](https://github.com/combsmith/incubator/tree/c810ab7/ideas/worldchest)
at the head of [incubator PR #184](https://github.com/combsmith/incubator/pull/184)
(commit `c810ab7`), then amended locally and expanded on **2026-12-25** under Decider authorization
for the Local-First & Parent-Owned-Storage Functional MVP (`v0.1.0`). Source idea:
[incubator Discussion #5](https://github.com/combsmith/incubator/discussions/5)
(working name BlockVault; brand decision 2026-10-19: WorldChest; canonical domain
`https://worldchest.combsmith.com/`, PR `#62`).

| File | Producer / Stage | What it is |
|---|---|---|
| `brainstorm.md` | Mary (Analyst), headless `bmad-brainstorming` (seed) | What the thread explored and dropped; the selected direction |
| `market-research.md` | Mary, org decision-brief stage (seed) | How the job is solved today, the gap, cited market signal, risks |
| `brief.md` | Mary, org decision-brief stage (updated `2026-12-25`) | Decision brief: problem, JTBD, retired Education segment (`CL-11`), ICE 16/125, `§6` truthful `2026-12-25` status, `§7` Decider authorization note for `v0.1.0` |
| `ost.md` | Mary, org decision-brief stage (seed) | Opportunity–solution tree (Mermaid) |
| `prd.md` | John (PM), `bmad-prd` `update` (**`v2.0`**, `2026-12-25`) | Product & Evidence Programme PRD: `FR-01`–`FR-16`, `NFR-01`–`NFR-10`, integrated `CL-12`–`CL-14`, plus active `EFR-1`–`EFR-8` incorporating signed-off `CL-01`–`CL-11` |
| `architecture.md` | Architect (`bmad-architect`, `2026-12-25`) | System architecture: Python 3.12 stdlib modules, content-addressed Vault, binary `level.dat` NBT, Android 14/15 `fuse-bpf` ADB restore, security/threat model, `CL-12`–`CL-14` posture |
| `ux-design-specification.md` | UX Designer (`bmad-ux-designer`, `2026-12-25`) | Parent Web Companion (`127.0.0.1`) & CLI UX flows, WCAG 2.1 AA requirements, brand disclosures, and stable `data-testid` selector contract |
| `epics.md` | PM / SM (`bmad-create-epics-and-stories`, `2026-12-25`) | Implementation epics and stories traced to `FR-01`–`FR-16` and `NFR-01`–`NFR-10` |
| `implementation-readiness-report-2026-12-25.md` | Cross-artifact readiness review (`2026-12-25`) | Alignment, traceability, and go-for-implementation check across PRD `v2.0`, architecture, UX spec, and epics |

These files are the source of truth per org `AGENTS.md` ("Planning artifacts live in
`_bmad-output/planning-artifacts/`"); the incubator copy is the historical record and is not edited
after graduation. Evidence programme protocols and live tracking live in
[`../evidence/`](../evidence/) (human field execution of `fake-door.md`, `interviews.md`,
`hallway.md`, `share-sheet.md`, and owner send of `eula-note.md` remain pending as of
`2026-12-25`). BMAD itself is vendored, never installed, per this repo's `AGENTS.md`.
