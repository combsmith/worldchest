# Share-Sheet, iOS Files, Cross-Version & `ALLOW_BACKUP` Matrix — WorldChest

> NOT AN OFFICIAL MINECRAFT PRODUCT. NOT APPROVED BY OR ASSOCIATED WITH MOJANG OR MICROSOFT.

- **Story:** [`#13`](https://github.com/combsmith/worldchest/issues/13) (`EFR-4`, prev. `FR-4`; `SM-5`; `CL-04`, `CL-05`, `CL-09`)
- **Status:** Protocol & recording template ready — human field execution pending as of 2026-12-25
- **Time-box:** 1 working day (unfinished items are recorded as `"not shown"`, never as a failure)
- **Pinned Bedrock floor (`CL-04`):** **Minecraft Bedrock `>= 26.70`** (released `2026-12-08`, fixes `MCPE-227874` where importing `.mcworld` while open failed and fixes save-on-suspend bugs)
- **Publisher & direct contact:** `CombSmith LLC` (`support@combsmith.com`)
- **Out of scope (`CL-15`):** Dedicated Fire OS → Android 16 Alexa Tablet migration hardware test was rejected `2026-12-25` to protect the $0 hardware budget and 1-day time-box.

---

## 1. Tier 1 `.mcworld` Share-Sheet Round-Trip Matrix (`CL-04`)

Test one disposable non-sensitive world per device (never risk a real family world). Record exact model, OS version, and Bedrock version (`>= 26.70`).

| Device Slot | Device Model | OS Version | Bedrock Version (`>= 26.70`?) | Export Action Exists in Game? | `.mcworld` Arrives at Destination? | Re-Import Succeeds (Closed & Open)? | Imported World Loads In-Game Without Crash? | Notes / Failure Mode |
|---|---|---|---|---|---|---|---|---|
| Android 15 phone/tablet | `[PENDING PHYSICAL DEVICE RUN]` | `[PENDING PHYSICAL DEVICE RUN]` | `[PENDING PHYSICAL DEVICE RUN]` | `[PENDING PHYSICAL DEVICE RUN]` | `[PENDING PHYSICAL DEVICE RUN]` | `[PENDING PHYSICAL DEVICE RUN]` | `[PENDING PHYSICAL DEVICE RUN]` | `[PENDING PHYSICAL DEVICE RUN]` |
| Household iPad or iPhone | `[PENDING PHYSICAL DEVICE RUN]` | `[PENDING PHYSICAL DEVICE RUN]` | `[PENDING PHYSICAL DEVICE RUN]` | `[PENDING PHYSICAL DEVICE RUN]` | `[PENDING PHYSICAL DEVICE RUN]` | `[PENDING PHYSICAL DEVICE RUN]` | `[PENDING PHYSICAL DEVICE RUN]` | `[PENDING PHYSICAL DEVICE RUN]` |

- **`SM-5` count (devices succeeding on both export and re-import):** `[PENDING PHYSICAL DEVICE RUN] / 2`

---

## 2. iOS `Files` Whole-Folder Copy & Restore Check (`#24`, `CL-05(a)`)

Check on the household iPad or iPhone whether `On My iPad/iPhone > Minecraft > games > com.mojang > minecraftWorlds` exposes user worlds for whole-folder copy/export and non-destructive restore:

| Check Item | Expected Path / Action | Result | Notes |
|---|---|---|---|
| Folder visible in iOS `Files` app? | `On My iPad/iPhone > Minecraft > games > com.mojang > minecraftWorlds` | `[PENDING PHYSICAL DEVICE RUN]` | Note exact iOS/iPadOS version |
| Whole-folder copy to another location succeeds? | Copy `minecraftWorlds` to iCloud Drive / local temp folder | `[PENDING PHYSICAL DEVICE RUN]` | Check size, file count, permissions |
| Copy-back restore loads in-game? | Restore copied test world folder without removing originals | `[PENDING PHYSICAL DEVICE RUN]` | Verify world appears and opens |
| Conclusion: does iOS have a whole-library tier beyond `.mcworld`? | `Yes` / `No` / `Not shown` | `[PENDING PHYSICAL DEVICE RUN]` | Feeds `FR-10` & product roadmap |

---

## 3. Cross-Version Newer-to-Older Check & POC NBT Desk Read (`#63`, `CL-05(b),(c)`)

Checks downgrade compatibility ahead of Bedrock `27.0` (`Compact Block Storage` previewed in `27.0.22`, Q1 2027). Specified for `WorldChest v0.1.0` (`status: ready-for-dev`) as `FR-04` (`level.dat` NBT parser) and `FR-13` (`MinimumCompatibleClientVersion` pre-restore guard).

| Check Item | Method | Result | Notes |
|---|---|---|---|
| Newer-to-older `.mcworld` import test (`#63`) | If Android 15 and iOS Bedrock builds differ, export a world from the newer build and import onto the older build | `[PENDING PHYSICAL DEVICE RUN]` | Record both build numbers and exact in-game message |
| 30-min NBT desk read across 232-world POC archive (`#63`) | Inspect `MinimumCompatibleClientVersion` distribution in the offline POC backup using `worldchest` scanner / NBT reader | `[PENDING PHYSICAL DEVICE RUN]` | Do **not** commit world names or child data; record version distribution counts only |

---

## 4. `ALLOW_BACKUP` & Google One Device-Backup Check (`CL-09`, `#46`)

10-minute factual desk/ADB check verifying what Android cloud Auto Backup (25 MB app cap) and device-to-device (D2D) transfer actually carry for `com.mojang.minecraftpe` before finalizing `EFR-1` Fake-Door positioning copy. Automated detection is specified for `WorldChest v0.1.0` (`status: ready-for-dev`, `FR-11` `worldchest doctor`).

### Commands to Run (Owner, Android 15 Device Connected)

```sh
adb shell dumpsys package com.mojang.minecraftpe | grep -E "flags=|pkgFlags=|ALLOW_BACKUP|FULL_BACKUP|dataExtractionRules|versionName="
```

### Recorded Output

| Check Item | Result | Date |
|---|---|---|
| Installed `versionName` | `[PENDING PHYSICAL DEVICE RUN]` | `[PENDING]` |
| `ALLOW_BACKUP` flag present in `pkgFlags`? | `[PENDING PHYSICAL DEVICE RUN]` | `[PENDING]` |
| `fullBackupContent` / `dataExtractionRules` behavior | `[PENDING PHYSICAL DEVICE RUN]` | `[PENDING]` |
| Google One device-backup UI lists Minecraft data / size? | `[PENDING PHYSICAL DEVICE RUN]` | `[PENDING]` |
| Impact on `EFR-1` Fake-Door copy claims | `[PENDING PHYSICAL DEVICE RUN]` | `[PENDING]` |

---

## 5. Summary Roll-Up (Update `brief.md §6` Row 3 After Execution)

- **Physical device runs executed as of `2026-12-25`:** `0` (`[PENDING PHYSICAL DEVICE RUN]`)
- **Automated coverage note:** Planned unit-tested coverage in `WorldChest v0.1.0` (`status: ready-for-dev`) covers `.mcworld` import/export (`FR-09`), binary `level.dat` NBT parsing (`FR-04`), downgrade blocking (`FR-13`), and `ALLOW_BACKUP` flag parsing (`FR-11`) — none of which substitute for the physical Android 15 + iOS device run recorded here.
- **`brief.md §6` row 3 updated?** `[PENDING PHYSICAL DEVICE RUN]`
