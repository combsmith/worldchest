# Shizuku Hallway-Test Onboarding Script — WorldChest Evidence Programme

> NOT AN OFFICIAL MINECRAFT PRODUCT. NOT APPROVED BY OR ASSOCIATED WITH MOJANG OR MICROSOFT.

- **Story:** [`#12`](https://github.com/combsmith/worldchest/issues/12) (`EFR-3`, prev. `FR-3`, `SM-3`, `SM-C3`)
- **Script version:** `v1.0-draft` (freeze as `v1.0` before Attempt #1 and use unchanged across all 3 attempts)
- **Date drafted:** 2026-12-25
- **Scope note:** Proves **Shizuku setup feasibility only** (plus `pairing_complete_at` timing per `CL-06`). **No** WorldChest app exists; **no** Minecraft worlds are backed up, copied, modified, or uploaded during this test.

---

## 1. Observer Protocol & Guardrails (`SM-C3`)

- **Eligibility (verify *before* starting the timer):**
  - Tester is an **adult** parent/guardian (no children participate).
  - Tester has **never** enabled Android Developer options or used ADB (`prd.md §3`).
  - Device runs **Android 11 or later** and is connected to Wi-Fi.
  - Record whether the device is supervised by **Google Family Link** (`CL-06`; run >= 1 attempt on a supervised child device if available, operated by the parent—never the child).
- **Pinned Shizuku install source (`#37`, `CL-06`):** `Google Play Store — Shizuku (Rikka)`. Record the exact Shizuku version installed. Do **not** sideload forks during `EFR-3`.
- **Strict hands-off rule (`SM-C3`):** After handing over the printed/displayed Section 2 script, the observer stays **silent and hands-off** (no hints, nodding toward buttons, or touching the phone). Any help invalidates that attempt's `"unaided"` count—an honest failure beats a coached success.
- **Two stopwatch checkpoints (`CL-06`):**
  1. `pairing_complete_at`: elapsed time when the parent reaches the 6-digit Wireless Debugging pairing code / completes pairing (`Part A` shared across Shizuku and embedded `libadb-android` designs).
  2. `shizuku_running_at`: total elapsed time when Shizuku's status screen displays **"Shizuku is running"**.
- **Computer-assisted fallback:** If a step cannot be completed without a computer, stop the computer-free count, note the exact computer step, and label the attempt `computer-assisted` (only `computer-free` completions count toward the `SM-3 >= 2 of 3` target).

---

## 2. Parent Hand-Over Script (`v1.0-draft` — Plain Language)

> **What we are testing:** Please follow these steps on your own Android phone to turn on a helper app called **Shizuku**. This test does **not** touch your photos, games, or Minecraft worlds, and we will turn every setting back off right after you finish. Ask no questions once you start — if you get stuck, just stop and tell the observer which step felt confusing.

### Before you start
- Make sure your phone is connected to **Wi-Fi** (not mobile data only).

### Part A — Turn on Android Wireless Pairing

1. **Open Settings > About phone.**
   - *Samsung Galaxy:* tap **Software information** next.
   - *Google Pixel / other Android:* skip straight to step 2.
2. **Unlock Developer options:** find **Build number** and tap it **7 times in a row** quickly. If asked, enter your phone's lock-screen PIN or password. You should see *"You are now a developer!"*
   - *Note:* If your phone says this is **blocked by your IT admin or Google Family Link**, stop here and tell the observer.
3. **Open Developer options:**
   - *Samsung Galaxy:* go back to the main **Settings** list and scroll to the very bottom → **Developer options**.
   - *Google Pixel / other Android:* go back to **Settings > System > Developer options**.
4. **Open Wireless debugging:** scroll down and switch **Wireless debugging** **ON** (tap **Allow** if prompted for this Wi-Fi network). Then tap the **words** *"Wireless debugging"* (not the toggle) to open its page.

### Part B — Install & Start Shizuku

5. **Install Shizuku:** open the **Google Play Store**, search for **Shizuku** (by Rikka), and install it. Open Shizuku.
6. **Start pairing:** inside Shizuku, under **"Start via Wireless debugging"**, tap **Pairing**, then tap **Notification options** if asked to allow notifications, and tap **Developer options**.
7. **Enter the 6-digit pairing code:** on the **Wireless debugging** page, tap **Pair device with pairing code**. Pull down the notification shade at the top of the screen, tap **Enter pairing code** on the Shizuku notification, type the **6-digit code**, and tap **Send**.
   - *Observer checkpoint: record `pairing_complete_at` when the parent taps **Send** on the 6-digit pairing code.*
8. **Start the service:** return to the **Shizuku** app and tap **Start**. Stop and show the observer when the top of the screen says **"Shizuku is running"**.

---

## 3. Post-Attempt Check & Mandatory Device Restoration (`AC #4`)

*(Performed only **after** the timer has stopped.)*

### Optional Bedrock Storage-Location Check (`CL-06`, `#23`)
- If Minecraft Bedrock is installed on this device, open **Minecraft > Settings > Storage** and read **File Storage Location** (`Application` vs `External`). Do **not** change the setting or open/copy any world.

### Mandatory Cleanup Checklist (Verify With Parent)
- [ ] In **Settings > Developer options > Wireless debugging**, remove / forget any paired device entry.
- [ ] Toggle **Wireless debugging** **OFF**.
- [ ] Toggle **Developer options** **OFF** at the top of the Developer options screen.
- [ ] Uninstall **Shizuku** if it was not already installed before the test.
- [ ] Parent verbally confirms the phone is back to its original state.

---

## 4. Anonymized `hallway.md` Row Schema

Copy this table into `_bmad-output/evidence/hallway.md` when recording the 3 attempts (zero participant names or PII):

| Attempt # | Date | Script Ver | OEM & Model | Android Ver | Family Link Supervised? | Shizuku Source & Ver | Mode (`computer-free` / `assisted`) | `pairing_complete_at` | Shizuku Running? (Y/N) | Total Elapsed | Stopped At Step | Bedrock Storage Mode (`App` / `Ext` / `N/A`) | Phone Restored? (Y/N) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | `[PENDING]` | `v1.0` | `[PENDING]` | `[PENDING]` | `[PENDING]` | `[PENDING]` | `[PENDING]` | `[PENDING]` | `[PENDING]` | `[PENDING]` | `[PENDING]` | `[PENDING]` | `[PENDING]` |
| 2 | `[PENDING]` | `v1.0` | `[PENDING]` | `[PENDING]` | `[PENDING]` | `[PENDING]` | `[PENDING]` | `[PENDING]` | `[PENDING]` | `[PENDING]` | `[PENDING]` | `[PENDING]` | `[PENDING]` |
| 3 | `[PENDING]` | `v1.0` | `[PENDING]` | `[PENDING]` | `[PENDING]` | `[PENDING]` | `[PENDING]` | `[PENDING]` | `[PENDING]` | `[PENDING]` | `[PENDING]` | `[PENDING]` | `[PENDING]` |
