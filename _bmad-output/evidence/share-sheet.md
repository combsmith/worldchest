# Share-Sheet, iOS Files, Cross-Version & `ALLOW_BACKUP` Matrix — WorldChest

> NOT AN OFFICIAL MINECRAFT PRODUCT. NOT APPROVED BY OR ASSOCIATED WITH MOJANG OR MICROSOFT.

- **Story:** [`#13`](https://github.com/combsmith/worldchest/issues/13) (`EFR-4`, prev. `FR-4`; `SM-5`; `CL-04`, `CL-05`, `CL-09`)
- **Status:** Android 16 physical device run complete (`2026-12-27`); iOS physical iPad/iPhone run and 232-world offline NBT read pending
- **Time-box:** 1 working day (unfinished items are recorded as `"not shown"`, never as a failure)
- **Pinned Bedrock floor (`CL-04`):** **Minecraft Bedrock `>= 26.70`** (released `2026-12-08`, fixes `MCPE-227874` where importing `.mcworld` while open failed and fixes save-on-suspend bugs)
- **Publisher & direct contact:** `CombSmith LLC` (`support@combsmith.com`)
- **Out of scope (`CL-15`):** Dedicated Fire OS → Android 16 Alexa Tablet migration hardware test was rejected `2026-12-25` to protect the $0 hardware budget and 1-day time-box.
- **Decider call (`2026-12-27`):** Third-party file-manager `.mcworld` tap-to-open is **not required functionality** for WorldChest.

---

## 1. Tier 1 `.mcworld` Share-Sheet Round-Trip Matrix (`CL-04`)

Test one disposable non-sensitive world per device (never risk a real family world). Record exact model, OS version, and Bedrock version (`>= 26.70`).

| Device Slot | Device Model | OS Version | Bedrock Version (`>= 26.70`?) | Export Action Exists in Game? | `.mcworld` Arrives at Destination? | Re-Import Succeeds (Closed & Open)? | Imported World Loads In-Game Without Crash? | Notes / Failure Mode |
|---|---|---|---|---|---|---|---|---|
| Android 15/16 phone/tablet | Samsung Galaxy S22 (`SM-S901U`) | Android 16 (`SDK 36`, One UI 8.0) | `1.26.71.1` (`v26.71`, Yes) | **No** (`Edit World > File management` offers only `Duplicate world` and `Delete world`; `Settings > Storage > Worlds > Manage` offers only `Select all` and `Delete`) | N/A from in-game UI; `worldchest export-mcworld` produced a valid `139,075 B` `.mcworld` | **Not shown via stock file managers** (Google `Files` showed only `Google` and `Google Wallet`; Samsung `My Files` showed `Search the Play Store?`). Both send opaque `content://` URIs missing a `.mcworld` suffix, which fail `PatternMatcher{GLOB: .*\.mcworld}`. Raw `file://` failed on `targetSdk=36`. An app's own `FileProvider` `content://` URI ending in `.mcworld` with `FLAG_GRANT_READ_URI_PERMISSION` matches Minecraft's filter. | **Yes via `worldchest` ADB restore** (all 3 restored worlds loaded, and `Save & Quit` rewrote `level.dat` and `world_icon.jpeg` cleanly as `u0_a342:ext_data_rw`) | Also verified `2026-12-27`: toggling `Application` → `External` does **not** move pre-existing `Application` worlds (`/data/user/0/com.mojang.minecraftpe/games/...`). `ACTION_OPEN_DOCUMENT_TREE` blocks `Android/data`, and `DocumentsUI` `Copy to...` created an empty folder (`FileSystemProvider: Queried directory ... is hidden`). |
| Household iPad or iPhone | `[PENDING PHYSICAL DEVICE RUN]` | `[PENDING PHYSICAL DEVICE RUN]` | `[PENDING PHYSICAL DEVICE RUN]` | `[PENDING PHYSICAL DEVICE RUN]` | `[PENDING PHYSICAL DEVICE RUN]` | `[PENDING PHYSICAL DEVICE RUN]` | `[PENDING PHYSICAL DEVICE RUN]` | `[PENDING PHYSICAL DEVICE RUN]` |

- **`SM-5` count (devices succeeding on both export and re-import):** `0 / 2` via stock `.mcworld` share-sheet (`1 / 1` Android `16` device passed whole External-storage ADB backup + `fuse-bpf` `ext_data_rw` restore + in-game load/save; iPad/iPhone run scheduled `2026-12-27`)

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

Checks downgrade compatibility ahead of Bedrock `27.0` (`Compact Block Storage` previewed in `27.0.22`, Q1 2027). Implemented in `WorldChest v0.1.0` as `FR-04` (`level.dat` NBT parser) and `FR-13` (`MinimumCompatibleClientVersion` pre-restore guard).

| Check Item | Method | Result | Notes |
|---|---|---|---|
| Newer-to-older `.mcworld` import test (`#63`) | If Android 15 and iOS Bedrock builds differ, export a world from the newer build and import onto the older build | `[PENDING PHYSICAL DEVICE RUN]` | Record both build numbers and exact in-game message |
| 30-min NBT desk read across 232-world POC archive (`#63`) | Inspect `MinimumCompatibleClientVersion` distribution in the offline POC backup using `worldchest` scanner / NBT reader | `[PENDING PHYSICAL DEVICE RUN]` | Do **not** commit world names or child data; record version distribution counts only |

---

## 4. `ALLOW_BACKUP` & Google One Device-Backup Check (`CL-09`, `#46`)

10-minute factual desk/ADB check verifying what Android cloud Auto Backup (25 MB app cap) and device-to-device (D2D) transfer actually carry for `com.mojang.minecraftpe` before finalizing `EFR-1` Fake-Door positioning copy. Automated detection is implemented in `WorldChest v0.1.0` (`FR-11` `worldchest doctor`).

### Commands to Run (Owner, Android 15 Device Connected)

```sh
adb shell dumpsys package com.mojang.minecraftpe | grep -E "flags=|pkgFlags=|ALLOW_BACKUP|FULL_BACKUP|dataExtractionRules|versionName="
```

### Recorded Output

| Check Item | Result | Date |
|---|---|---|
| Installed `versionName` | `1.26.71.1` (`versionCode=972607101`, `minSdk=32`, `targetSdk=36`) | `2026-12-27` |
| `ALLOW_BACKUP` flag present in `pkgFlags`? | **Yes** (`flags=[ HAS_CODE ALLOW_CLEAR_USER_DATA ALLOW_BACKUP ]`, `pkgFlags` matches) | `2026-12-27` |
| `fullBackupContent` / `dataExtractionRules` behavior | Both absent (`null`); no custom `backupAgent`. Note `Application` worlds live under custom `root` subdir `/data/user/0/com.mojang.minecraftpe/games/` (outside `files/`) and exceed Android Auto Backup's `25 MB` app cap on typical libraries. | `2026-12-27` |
| Google One device-backup UI lists Minecraft data / size? | Not shown on fresh bench setup (`dumpsys backup`: `Backup Manager is disabled`, `Last backup pass started: 0`; cloud backup left disabled) | `2026-12-27` |
| Impact on `EFR-1` Fake-Door copy claims | Limit to the tested device: cloud backup was disabled and no backup pass was observed (enabled-backup behavior is `not shown`). Do **not** claim Android never sets `ALLOW_BACKUP` or is disabled by default; note that `Application`-mode worlds reside in custom `root` subdir `/data/user/0/com.mojang.minecraftpe/games/` (outside default `files/` rules) and `External`-mode libraries can exceed Auto Backup's `25 MB` per-app cap. | `2026-12-27` |

---

## 5. Summary Roll-Up (Update `brief.md §6` Row 3 After Execution)

- **Physical device runs executed as of `2026-12-27`:** `1` (`Samsung Galaxy S22 SM-S901U`, Android 16 / One UI 8.0, Bedrock `1.26.71.1`); iOS physical iPad/iPhone run scheduled (`#13`).
- **Automated coverage note:** `WorldChest v0.2.0` provides unit-tested coverage for `.mcworld` import/export (`FR-09`), binary `level.dat` NBT parsing (`FR-04`), downgrade blocking (`FR-13`), and `ALLOW_BACKUP` flag parsing (`FR-11`); live Android 16 ADB backup + `fuse-bpf` `ext_data_rw` restore + in-game load/save passed `2026-12-27`.
- **`brief.md §6` row 3 updated?** `[PENDING iOS PHYSICAL DEVICE RUN]`
