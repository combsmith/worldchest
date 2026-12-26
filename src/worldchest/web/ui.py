"""Accessible localhost-only HTML dashboard for the WorldChest Parent Companion UI."""

from __future__ import annotations

import html

from worldchest.brand import (
    BRAND_NAME,
    CANONICAL_SITE_URL,
    OFFICIAL_DISCLAIMER,
    PUBLISHER_NAME,
    SECONDARY_TAGLINE,
    SUPPORT_EMAIL,
)

_DASHBOARD_TEMPLATE = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="worldchest-csrf-token" content="__CSRF_TOKEN__">
  <title>__BRAND_NAME__ — __SECONDARY_TAGLINE__</title>
  <style>
    :root {
      color-scheme: light dark;
      --bg: #fbfbfa;
      --panel: #ffffff;
      --ink: #14191a;
      --muted: #556065;
      --line: #e2e6e6;
      --accent: #2563eb;
      --accent-ink: #ffffff;
      --ok-bg: #ecfdf5;
      --ok-ink: #065f46;
      --warn-bg: #fffbeb;
      --warn-ink: #92400e;
      --err-bg: #fef2f2;
      --err-ink: #991b1b;
      --focus: #2563eb;
      --radius: 10px;
      --mono: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      --sans: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
    }

    @media (prefers-color-scheme: dark) {
      :root {
        --bg: #0f1415;
        --panel: #161d1e;
        --ink: #eaf0ef;
        --muted: #9fb0b1;
        --line: #25302f;
        --accent: #60a5fa;
        --accent-ink: #0b1220;
        --ok-bg: #052e23;
        --ok-ink: #6ee7b7;
        --warn-bg: #3a2605;
        --warn-ink: #fcd34d;
        --err-bg: #3b1212;
        --err-ink: #fca5a5;
        --focus: #93c5fd;
      }
    }

    *, *::before, *::after { box-sizing: border-box; }

    body {
      margin: 0;
      background: var(--bg);
      color: var(--ink);
      font-family: var(--sans);
      font-size: 16px;
      line-height: 1.55;
    }

    .skip-link {
      position: absolute;
      left: -9999px;
      top: 0;
      background: var(--accent);
      color: var(--accent-ink);
      padding: 12px 16px;
      font-weight: 600;
      z-index: 100;
    }

    .skip-link:focus { left: 8px; top: 8px; }

    :focus-visible {
      outline: 3px solid var(--focus);
      outline-offset: 2px;
    }

    .disclaimer-bar {
      background: var(--panel);
      border-bottom: 2px solid var(--line);
      color: var(--ink);
      font-size: 12px;
      font-weight: 700;
      letter-spacing: 0.03em;
      padding: 10px 16px;
      text-align: center;
    }

    .wrap {
      max-width: 1040px;
      margin: 0 auto;
      padding: 24px 16px 48px;
    }

    header.site-header {
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: var(--radius);
      padding: 20px 24px;
      margin-bottom: 20px;
    }

    header.site-header h1 {
      margin: 0 0 4px;
      font-size: clamp(1.6rem, 2.5vw, 2.1rem);
      line-height: 1.2;
    }

    .tagline {
      margin: 0 0 12px;
      color: var(--muted);
    }

    nav.main-nav {
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
    }

    nav.main-nav a {
      display: inline-flex;
      align-items: center;
      min-height: 44px;
      padding: 0 14px;
      border-radius: 8px;
      border: 1px solid var(--line);
      color: var(--ink);
      text-decoration: none;
      font-weight: 600;
      font-size: 14px;
    }

    nav.main-nav a:hover { border-color: var(--accent); color: var(--accent); }

    .status-banner {
      border-radius: var(--radius);
      border: 1px solid var(--line);
      background: var(--panel);
      padding: 12px 16px;
      margin-bottom: 20px;
      font-weight: 500;
    }

    .status-banner.is-ok {
      background: var(--ok-bg);
      color: var(--ok-ink);
      border-color: var(--ok-ink);
    }

    .status-banner.is-warn {
      background: var(--warn-bg);
      color: var(--warn-ink);
      border-color: var(--warn-ink);
    }

    .status-banner.is-err {
      background: var(--err-bg);
      color: var(--err-ink);
      border-color: var(--err-ink);
    }

    .grid-2 {
      display: grid;
      grid-template-columns: 1fr;
      gap: 16px;
    }

    @media (min-width: 768px) {
      .grid-2 { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    }

    section.card {
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: var(--radius);
      padding: 20px 24px;
      margin-bottom: 20px;
    }

    section.card h2 {
      margin: 0 0 8px;
      font-size: 1.25rem;
    }

    section.card h3 {
      margin: 16px 0 8px;
      font-size: 1.05rem;
    }

    .muted { color: var(--muted); font-size: 14px; }
    .mono { font-family: var(--mono); font-size: 13px; word-break: break-all; }

    .summary-grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
      gap: 12px;
      margin-top: 12px;
    }

    .metric {
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 12px;
    }

    .metric-label { font-size: 13px; color: var(--muted); display: block; }
    .metric-value { font-size: 1.1rem; font-weight: 700; display: block; margin-top: 4px; }

    .field { margin-bottom: 14px; }

    .field label {
      display: block;
      font-weight: 600;
      font-size: 14px;
      margin-bottom: 4px;
    }

    input[type="text"],
    input[type="file"],
    select {
      width: 100%;
      min-height: 44px;
      padding: 8px 12px;
      border-radius: 8px;
      border: 1px solid var(--line);
      background: var(--bg);
      color: var(--ink);
      font-family: inherit;
      font-size: 15px;
    }

    .check-row {
      display: flex;
      align-items: flex-start;
      gap: 10px;
      min-height: 44px;
      margin-bottom: 10px;
    }

    .check-row input[type="checkbox"] {
      width: 22px;
      height: 22px;
      margin-top: 2px;
      flex-shrink: 0;
      accent-color: var(--accent);
    }

    .btn-row {
      display: flex;
      flex-wrap: wrap;
      gap: 10px;
      margin-top: 12px;
    }

    button,
    a.button-link {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      min-height: 44px;
      padding: 0 18px;
      border-radius: 8px;
      border: 1px solid var(--line);
      background: var(--panel);
      color: var(--ink);
      font-family: inherit;
      font-size: 14px;
      font-weight: 600;
      cursor: pointer;
      text-decoration: none;
    }

    button.primary {
      background: var(--accent);
      border-color: var(--accent);
      color: var(--accent-ink);
    }

    button:disabled { opacity: 0.6; cursor: not-allowed; }

    @media (prefers-reduced-motion: no-preference) {
      button, a.button-link, nav.main-nav a {
        transition: border-color 120ms ease, opacity 120ms ease;
      }
    }

    .badge {
      display: inline-block;
      padding: 3px 9px;
      border-radius: 999px;
      font-size: 12px;
      font-weight: 700;
      margin-right: 6px;
      margin-bottom: 4px;
    }

    .badge-ok { background: var(--ok-bg); color: var(--ok-ink); }
    .badge-warn { background: var(--warn-bg); color: var(--warn-ink); }
    .badge-err { background: var(--err-bg); color: var(--err-ink); }

    .item-card {
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 14px 16px;
      margin-top: 12px;
    }

    .world-row {
      border-top: 1px solid var(--line);
      padding-top: 10px;
      margin-top: 10px;
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 8px;
    }

    details {
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 10px 14px;
      margin-top: 10px;
    }

    summary {
      cursor: pointer;
      font-weight: 600;
      min-height: 36px;
      display: flex;
      align-items: center;
    }

    .alert-box {
      border-radius: 8px;
      padding: 12px 14px;
      margin: 12px 0;
      border: 1px solid var(--err-ink);
      background: var(--err-bg);
      color: var(--err-ink);
    }

    .alert-box[hidden] { display: none; }

    footer.site-footer {
      border-top: 1px solid var(--line);
      padding-top: 20px;
      margin-top: 28px;
      color: var(--muted);
      font-size: 14px;
    }

    footer.site-footer a { color: var(--accent); }
  </style>
</head>
<body>
  <a class="skip-link" href="#main-content">Skip to main content</a>
  <div class="disclaimer-bar" data-testid="official-disclaimer" role="note">
    __OFFICIAL_DISCLAIMER__
  </div>

  <div class="wrap">
    <header class="site-header">
      <h1>__BRAND_NAME__</h1>
      <p class="tagline">__SECONDARY_TAGLINE__</p>
      <nav class="main-nav" aria-label="Main navigation">
        <a href="#setup">Setup &amp; Consent</a>
        <a href="#devices">Device Setup</a>
        <a href="#backup">Back Up &amp; Import</a>
        <a href="#audit">Readiness Audit</a>
        <a href="#snapshots">Snapshots</a>
        <a href="#restore">Restore</a>
        <a href="#receipts">Load Check</a>
      </nav>
    </header>

    <div
      id="status-banner"
      class="status-banner"
      role="status"
      aria-live="polite"
      data-testid="status-live-region"
    >Loading local vault status...</div>

    <div
      id="error-banner"
      class="alert-box"
      role="alert"
      aria-live="assertive"
      hidden
    ></div>

    <main id="main-content">
      <section class="card" id="status-section" data-testid="status-summary">
        <h2>Vault Status</h2>
        <p class="muted">
          Backups stay on this computer in your parent-owned folder. Nothing is uploaded to
          __PUBLISHER_NAME__.
        </p>
        <div class="summary-grid">
          <div class="metric">
            <span class="metric-label">Vault Folder</span>
            <span class="metric-value mono" id="metric-vault-dir">-</span>
          </div>
          <div class="metric">
            <span class="metric-label">Adult Consent</span>
            <span class="metric-value" id="metric-consent">Checking...</span>
          </div>
          <div class="metric">
            <span class="metric-label">Snapshots</span>
            <span class="metric-value" id="metric-snapshots">0</span>
          </div>
          <div class="metric">
            <span class="metric-label">Space Saved (Dedup)</span>
            <span class="metric-value" id="metric-dedup">0 B</span>
          </div>
        </div>
      </section>

      <section class="card" id="setup">
        <h2>Adult Setup &amp; Consent</h2>
        <p class="muted">
          An adult parent or guardian must confirm authorization before __BRAND_NAME__ reads or
          restores Minecraft world saves. Backups skip crash-prone account files and Marketplace
          assets automatically.
        </p>
        <form id="consent-form" data-testid="consent-form">
          <div class="field">
            <label for="guardian-label-input">Parent or guardian label</label>
            <input
              id="guardian-label-input"
              data-testid="guardian-label-input"
              type="text"
              autocomplete="name"
              placeholder="e.g., Parent laptop"
            >
          </div>
          <div class="check-row">
            <input
              id="adult-confirm-checkbox"
              data-testid="adult-confirm-checkbox"
              type="checkbox"
            >
            <label for="adult-confirm-checkbox">
              I am an adult parent or guardian (not a child).
            </label>
          </div>
          <div class="check-row">
            <input
              id="consent-local-checkbox"
              data-testid="consent-local-checkbox"
              type="checkbox"
            >
            <label for="consent-local-checkbox">
              I understand __BRAND_NAME__ stores backups locally on this computer and sends
              nothing to __PUBLISHER_NAME__.
            </label>
          </div>
          <div class="btn-row">
            <button
              type="submit"
              class="primary"
              data-testid="grant-consent-btn"
            >Save &amp; Continue</button>
            <button
              type="button"
              id="revoke-consent-btn"
              data-testid="revoke-consent-btn"
            >Revoke Consent</button>
          </div>
        </form>
      </section>

      <section class="card" id="devices" data-testid="device-wizard">
        <h2>Device Setup &amp; Diagnostics</h2>
        <p class="muted">
          Check USB or Wireless Debugging status on an Android phone or tablet. You can also use a
          copied folder or a single .mcworld file without connecting a device.
        </p>
        <div class="btn-row">
          <button
            type="button"
            id="adb-doctor-btn"
            data-testid="adb-doctor-refresh-btn"
          >Re-check Device</button>
        </div>
        <div id="adb-doctor-output" class="muted" style="margin-top: 12px;">
          No device check run yet.
        </div>

        <details>
          <summary>Samsung Auto Blocker help</summary>
          <p class="muted">
            On Samsung Galaxy phones and tablets, Auto Blocker blocks USB and Wireless setup. Open
            Settings &rarr; Security and privacy &rarr; Auto Blocker, turn it off briefly while
            backing up, then turn it back on.
          </p>
        </details>
        <details>
          <summary>Google Family Link Developer Options help</summary>
          <p class="muted">
            If Developer options appear greyed out or say Blocked by admin, the device is
            supervised by Google Family Link. A parent must enable Developer options temporarily
            inside the Family Link app on their own phone.
          </p>
        </details>
        <details>
          <summary>Wireless Debugging 6-digit pairing guide</summary>
          <p class="muted">
            Join the same Wi-Fi network, tap Build number 7 times in Settings &rarr; About phone,
            open Wireless debugging, and choose Pair device with pairing code.
          </p>
        </details>

        <h3>Pair Over Wi-Fi (6-Digit Code)</h3>
        <form id="adb-pair-form" data-testid="adb-pair-form" class="grid-2">
          <div class="field">
            <label for="pair-host-port">Pairing IP address &amp; port</label>
            <input
              id="pair-host-port"
              type="text"
              placeholder="192.168.1.20:37123"
            >
          </div>
          <div class="field">
            <label for="pair-code">6-digit pairing code</label>
            <input
              id="pair-code"
              type="text"
              inputmode="numeric"
              maxlength="6"
              autocomplete="one-time-code"
              placeholder="123456"
            >
          </div>
          <div class="field">
            <label for="connect-host-port">Optional connect IP &amp; port</label>
            <input
              id="connect-host-port"
              type="text"
              placeholder="192.168.1.20:41235"
            >
          </div>
          <div class="btn-row" style="align-items: flex-end; margin-bottom: 14px;">
            <button type="submit" class="primary">Pair Phone</button>
          </div>
        </form>
      </section>

      <section class="card" id="backup">
        <h2>Back Up Worlds &amp; Import .mcworld</h2>
        <form id="backup-form" data-testid="backup-form">
          <div class="grid-2">
            <div class="field">
              <label for="backup-source-kind">Source type</label>
              <select id="backup-source-kind">
                <option value="folder">Local or copied com.mojang folder</option>
                <option value="adb">Android device (ADB serial)</option>
              </select>
            </div>
            <div class="field">
              <label for="backup-source-target">Folder path or device serial</label>
              <input
                id="backup-source-target"
                type="text"
                placeholder="/path/to/com.mojang or device-serial"
              >
            </div>
          </div>
          <div class="grid-2">
            <div class="field">
              <label for="backup-note">Snapshot note (optional)</label>
              <input
                id="backup-note"
                type="text"
                placeholder="e.g., Before Minecraft update"
              >
            </div>
            <div class="field">
              <label for="backup-source-version">Minecraft version (optional)</label>
              <input
                id="backup-source-version"
                type="text"
                placeholder="e.g., 26.70"
              >
            </div>
          </div>
          <div class="field">
            <label for="backup-world-ids">Optional world IDs to back up (comma-separated)</label>
            <input
              id="backup-world-ids"
              data-testid="selective-world-ids-input"
              type="text"
              placeholder="Leave blank for all worlds"
            >
          </div>
          <div class="check-row">
            <input id="backup-include-media" type="checkbox">
            <label for="backup-include-media">
              Include Screenshots and custom_skins folders (optional)
            </label>
          </div>
          <div class="btn-row">
            <button type="button" id="scan-btn" data-testid="scan-btn">Scan Worlds</button>
            <button type="submit" class="primary" data-testid="backup-btn">Create Backup</button>
          </div>
        </form>

        <div id="dedup-savings" data-testid="dedup-savings" class="item-card" hidden></div>
        <div id="clutter-review" data-testid="clutter-review" class="item-card" hidden></div>

        <h3>Import a Single .mcworld File</h3>
        <form id="mcworld-import-form" data-testid="mcworld-import-form">
          <div class="grid-2">
            <div class="field">
              <label for="mcworld-file">Choose .mcworld file</label>
              <input id="mcworld-file" type="file" accept=".mcworld,.zip">
            </div>
            <div class="field">
              <label for="mcworld-note">Import note (optional)</label>
              <input id="mcworld-note" type="text" placeholder="e.g., Imported from tablet">
            </div>
          </div>
          <div class="btn-row">
            <button type="submit">Import .mcworld</button>
          </div>
        </form>
      </section>

      <section class="card" id="audit">
        <h2>Library Readiness Audit</h2>
        <p class="muted">
          Check library size buckets, substitute limits, Bedrock version distributions, and
          target-version compatibility without modifying any files.
        </p>
        <form id="audit-form" data-testid="audit-form">
          <div class="grid-2">
            <div class="field">
              <label for="audit-source-kind">Audit source type</label>
              <select id="audit-source-kind">
                <option value="folder">Local or copied com.mojang folder</option>
                <option value="adb">Android device (ADB serial)</option>
                <option value="snapshot">Stored vault snapshot ID</option>
              </select>
            </div>
            <div class="field">
              <label for="audit-source-target">Folder path, device serial, or snapshot ID</label>
              <input
                id="audit-source-target"
                type="text"
                placeholder="/path/to/com.mojang, serial, or snap-..."
              >
            </div>
          </div>
          <div class="field">
            <label for="audit-target-version">Target Minecraft version (optional)</label>
            <input
              id="audit-target-version"
              type="text"
              placeholder="e.g., 27.0"
            >
          </div>
          <div class="btn-row">
            <button
              type="submit"
              class="primary"
              data-testid="audit-submit-btn"
            >Run Readiness Audit</button>
          </div>
        </form>
        <div id="audit-results" data-testid="audit-results" class="item-card" hidden></div>
      </section>

      <section class="card" id="snapshots">
        <h2>Snapshots &amp; Version History</h2>
        <p class="muted">
          Immutable LevelDB .ldb files are deduplicated across snapshots. Verify checksums or
          download a single world as .mcworld anytime.
        </p>
        <div class="btn-row" style="margin-bottom: 12px;">
          <button
            type="button"
            id="verify-vault-btn"
            data-testid="verify-vault-btn"
          >Verify Entire Vault</button>
        </div>
        <div id="vault-verify-result" class="item-card" hidden></div>
        <h3>Compare Snapshots</h3>
        <form id="diff-form" data-testid="diff-form">
          <div class="grid-2">
            <div class="field">
              <label for="diff-from-snapshot">From snapshot (older baseline)</label>
              <select id="diff-from-snapshot"></select>
            </div>
            <div class="field">
              <label for="diff-to-snapshot">To snapshot (newer target)</label>
              <select id="diff-to-snapshot"></select>
            </div>
          </div>
          <div class="btn-row">
            <button type="submit" data-testid="diff-submit-btn">Compare Snapshots</button>
          </div>
        </form>
        <div id="diff-results" data-testid="diff-results" class="item-card" hidden></div>
        <div id="snapshots-list" data-testid="snapshots-list">
          <p class="muted">No snapshots recorded yet.</p>
        </div>
      </section>

      <section class="card" id="restore">
        <h2>Safe Non-Destructive Restore &amp; Rewind</h2>
        <p class="muted">
          Restores stage existing device folders before copying and block older Minecraft targets
          when a world requires a newer version.
        </p>
        <div id="compat-warning" data-testid="compat-warning" class="alert-box" hidden></div>
        <form id="restore-form" data-testid="restore-form">
          <div class="grid-2">
            <div class="field">
              <label for="restore-snapshot-id">Snapshot to restore</label>
              <select id="restore-snapshot-id"></select>
            </div>
            <div class="field">
              <label for="restore-target-kind">Destination type</label>
              <select id="restore-target-kind">
                <option value="folder">Local folder (com.mojang)</option>
                <option value="adb">Android device (ADB serial)</option>
              </select>
            </div>
          </div>
          <div class="grid-2">
            <div class="field">
              <label for="restore-target-path">Destination folder path or serial</label>
              <input
                id="restore-target-path"
                type="text"
                placeholder="/path/to/target or device-serial"
              >
            </div>
            <div class="field">
              <label for="restore-world-ids">Optional world IDs (comma-separated)</label>
              <input
                id="restore-world-ids"
                type="text"
                placeholder="Leave blank for all worlds"
              >
            </div>
          </div>
          <div class="grid-2">
            <div class="field">
              <label for="restore-target-version">Target Minecraft version (optional)</label>
              <input
                id="restore-target-version"
                type="text"
                placeholder="e.g., 26.70"
              >
            </div>
            <div class="check-row" style="align-items: center; margin-top: 18px;">
              <input id="restore-allow-override" type="checkbox">
              <label for="restore-allow-override">
                Override version warning (world may crash on older Minecraft)
              </label>
            </div>
          </div>
          <div class="btn-row">
            <button
              type="submit"
              class="primary"
              data-testid="restore-submit-btn"
            >Restore Selected Worlds</button>
          </div>
        </form>
      </section>

      <section class="card" id="receipts">
        <h2>Restore Receipts &amp; In-Game Load Check</h2>
        <p class="muted">
          Vault snapshot checksums are verified before copying, and restored world folders are
          checked afterward. Verification completes only after a parent opens each restored world
          in Minecraft and checks it off below.
        </p>
        <div id="load-verification-list" data-testid="load-verification-list">
          <p class="muted">No restore receipts recorded yet.</p>
        </div>
      </section>
    </main>

    <footer class="site-footer" data-testid="publisher-footer">
      <p>
        <strong>__OFFICIAL_DISCLAIMER__</strong>
      </p>
      <p>
        Published by <strong>__PUBLISHER_NAME__</strong> &middot;
        Support: <a href="mailto:__SUPPORT_EMAIL__">__SUPPORT_EMAIL__</a> &middot;
        <a href="__CANONICAL_SITE_URL__">__CANONICAL_SITE_URL__</a>
      </p>
    </footer>
  </div>

  <script nonce="__CSP_NONCE__">
    (() => {
      const csrfMeta = document.querySelector('meta[name="worldchest-csrf-token"]');
      const CSRF_TOKEN = csrfMeta ? csrfMeta.getAttribute("content") || "" : "";

      const statusBanner = document.getElementById("status-banner");
      const errorBanner = document.getElementById("error-banner");
      const compatWarning = document.getElementById("compat-warning");

      function formatBytes(bytes) {
        const n = Number(bytes) || 0;
        if (n < 1024) return `${n} B`;
        if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
        return `${(n / (1024 * 1024)).toFixed(2)} MB`;
      }

      function formatVersion(parts) {
        if (!Array.isArray(parts) || parts.length === 0) return "unknown";
        const trimmed = parts.slice();
        while (trimmed.length > 3 && trimmed[trimmed.length - 1] === 0) trimmed.pop();
        return trimmed.join(".");
      }

      function setStatus(message, tone) {
        statusBanner.textContent = message;
        statusBanner.className = "status-banner" + (tone ? ` is-${tone}` : "");
        if (tone !== "err") {
          errorBanner.hidden = true;
          errorBanner.textContent = "";
        }
      }

      function setError(message) {
        errorBanner.textContent = `[X] ${message}`;
        errorBanner.hidden = false;
        setStatus(message, "err");
      }

      function el(tag, className, text) {
        const node = document.createElement(tag);
        if (className) node.className = className;
        if (text !== undefined) node.textContent = text;
        return node;
      }

      async function apiRequest(method, path, body) {
        const headers = {};
        if (method === "POST") {
          headers["X-WorldChest-Token"] = CSRF_TOKEN;
          headers["Content-Type"] = "application/json";
        }
        const resp = await fetch(path, {
          method,
          headers,
          body: body === undefined ? undefined : JSON.stringify(body),
        });
        const data = await resp.json();
        return { ok: resp.ok, status: resp.status, data };
      }

      function renderStatus(data) {
        document.getElementById("metric-vault-dir").textContent = String(data.vault_dir || "-");
        const consent = data.consent;
        document.getElementById("metric-consent").textContent = consent
          ? `[OK] ${consent.guardian_label}`
          : "[!] Required";
        const storage = data.storage || {};
        document.getElementById("metric-snapshots").textContent = String(
          storage.snapshot_count || 0
        );
        document.getElementById("metric-dedup").textContent = formatBytes(
          storage.total_deduplicated_bytes || 0
        );
      }

      function buildFallbackClutter(worlds) {
        const list = worlds || [];
        const nameCounts = new Map();
        for (const w of list) {
          const norm = String(w.level_name || "").trim().toLowerCase();
          if (norm) nameCounts.set(norm, (nameCounts.get(norm) || 0) + 1);
        }
        const findings = [];
        for (const w of list) {
          const norm = String(w.level_name || "").trim().toLowerCase();
          const flags = [];
          if (w.is_default_my_world) flags.push("default_name");
          if (!norm) flags.push("blank_name");
          if (norm && (nameCounts.get(norm) || 0) > 1) flags.push("duplicate_name");
          if ((Number(w.total_bytes) || 0) <= 524288) flags.push("tiny_save");
          if (flags.length) {
            findings.push({
              world_id: w.world_id,
              level_name: w.level_name,
              total_bytes: w.total_bytes,
              flags,
              detail: "",
            });
          }
        }
        return findings;
      }

      function renderClutter(worlds, title, extras) {
        const box = document.getElementById("clutter-review");
        box.replaceChildren();
        const extraData = extras || {};
        const findings = Array.isArray(extraData.clutter)
          ? extraData.clutter
          : buildFallbackClutter(worlds);
        const skipped = extraData.skipped_by_category || {};
        const skippedEntries = Object.entries(skipped);
        if (!findings.length && !skippedEntries.length) {
          box.hidden = true;
          return;
        }
        box.hidden = false;
        box.appendChild(el("h3", "", title));
        for (const item of findings) {
          const row = el("div", "world-row");
          const left = el("div");
          const flags = Array.isArray(item.flags) && item.flags.length ? item.flags : ["clutter"];
          for (const flag of flags) {
            left.appendChild(el("span", "badge badge-warn", `[!] ${flag}`));
          }
          left.appendChild(el("strong", "", item.level_name || item.world_id));
          left.appendChild(
            el("span", "muted mono", ` (${item.world_id} - ${formatBytes(item.total_bytes)})`)
          );
          if (item.detail) {
            left.appendChild(el("span", "muted", ` — ${item.detail}`));
          }
          row.appendChild(left);
          box.appendChild(row);
        }
        if (skippedEntries.length) {
          box.appendChild(el("h3", "", "Safety Filter Breakdown (Skipped Files)"));
          for (const [category, stats] of skippedEntries) {
            const row = el("div", "world-row");
            row.appendChild(
              el(
                "span",
                "muted",
                `${category}: ${stats.count} file(s) (${formatBytes(stats.bytes)})` +
                  ` — ${stats.reason}`
              )
            );
            box.appendChild(row);
          }
        }
      }

      function renderDedup(snapshot) {
        const box = document.getElementById("dedup-savings");
        box.replaceChildren();
        const total = Number(snapshot.total_bytes) || 0;
        const stored = Number(snapshot.newly_stored_bytes) || 0;
        const saved = Number(snapshot.deduplicated_bytes) || 0;
        const pct = total > 0 ? Math.round((saved / total) * 100) : 0;
        box.hidden = false;
        box.appendChild(el("strong", "", `Snapshot saved: ${snapshot.snapshot_id}`));
        box.appendChild(
          el(
            "p",
            "muted",
            `Raw size: ${formatBytes(total)} | New data stored: ${formatBytes(stored)} | ` +
              `Space saved: ${formatBytes(saved)} (${pct}%)`
          )
        );
      }

      function renderSnapshots(snapshots) {
        const container = document.getElementById("snapshots-list");
        const select = document.getElementById("restore-snapshot-id");
        const diffFrom = document.getElementById("diff-from-snapshot");
        const diffTo = document.getElementById("diff-to-snapshot");
        const previousSelection = select.value;
        const previousFrom = diffFrom.value;
        const previousTo = diffTo.value;
        container.replaceChildren();
        select.replaceChildren();
        diffFrom.replaceChildren();
        diffTo.replaceChildren();

        if (!snapshots.length) {
          container.appendChild(el("p", "muted", "No snapshots recorded yet."));
          for (const target of [select, diffFrom, diffTo]) {
            const opt = el("option", "", "No snapshots available");
            opt.value = "";
            target.appendChild(opt);
          }
          return;
        }

        for (const snap of snapshots) {
          const label = `${snap.snapshot_id} (${snap.worlds.length} worlds)`;
          for (const target of [select, diffFrom, diffTo]) {
            const opt = el("option", "", label);
            opt.value = snap.snapshot_id;
            target.appendChild(opt);
          }

          const card = el("div", "item-card");
          const header = el("div");
          header.appendChild(el("strong", "mono", snap.snapshot_id));
          header.appendChild(
            el("span", "muted", ` · ${snap.created_at} · ${snap.source_kind}: ${snap.source_label}`)
          );
          card.appendChild(header);

          if (snap.note) {
            card.appendChild(el("p", "muted", `Note: ${snap.note}`));
          }

          const pct = snap.total_bytes > 0
            ? Math.round((snap.deduplicated_bytes / snap.total_bytes) * 100)
            : 0;
          card.appendChild(
            el(
              "p",
              "muted",
              `Total ${formatBytes(snap.total_bytes)} · New ${formatBytes(
                snap.newly_stored_bytes
              )} · Dedup saved ${formatBytes(snap.deduplicated_bytes)} (${pct}%)`
            )
          );

          const actions = el("div", "btn-row");
          const verifyBtn = el("button", "", `Verify ${snap.snapshot_id}`);
          verifyBtn.type = "button";
          verifyBtn.addEventListener("click", async () => {
            const res = await apiRequest(
              "POST",
              `/api/snapshots/${encodeURIComponent(snap.snapshot_id)}/verify`,
              {}
            );
            if (!res.ok) return setError(res.data.error || "Verification failed");
            if (res.data.ok) {
              setStatus(`[OK] Snapshot ${snap.snapshot_id} passed SHA-256 and MD5 checks.`, "ok");
            } else {
              setError(`Integrity errors: ${(res.data.errors || []).join("; ")}`);
            }
          });
          actions.appendChild(verifyBtn);

          const rewindBtn = el("button", "", "Rewind to This Snapshot");
          rewindBtn.type = "button";
          rewindBtn.addEventListener("click", () => {
            select.value = snap.snapshot_id;
            document.getElementById("restore").scrollIntoView();
          });
          actions.appendChild(rewindBtn);
          card.appendChild(actions);

          for (const world of snap.worlds || []) {
            const wrow = el("div", "world-row");
            const winfo = el("div");
            winfo.appendChild(el("strong", "", world.level_name));
            winfo.appendChild(
              el(
                "span",
                "muted mono",
                ` (${world.world_id}, ${formatBytes(world.total_bytes)}, ` +
                  `min v${formatVersion(world.min_compatible_version)})`
              )
            );
            if (world.is_default_my_world) {
              winfo.appendChild(el("span", "badge badge-warn", "[!] My World clutter"));
            }
            if (world.has_experimental_flags) {
              winfo.appendChild(el("span", "badge badge-warn", "[!] Experimental"));
            }
            const dl = el("a", "button-link", "Download .mcworld");
            dl.href =
              `/api/snapshots/${encodeURIComponent(snap.snapshot_id)}` +
              `/worlds/${encodeURIComponent(world.world_id)}/mcworld`;
            wrow.appendChild(winfo);
            wrow.appendChild(dl);
            card.appendChild(wrow);
          }

          container.appendChild(card);
        }

        const prevCount = Number(diffFrom.dataset.snapCount || "0");
        diffFrom.dataset.snapCount = String(snapshots.length);
        const advanceToPair = prevCount <= 1 && snapshots.length > 1;
        if (previousSelection) select.value = previousSelection;
        if (!select.value && snapshots.length) select.value = snapshots[0].snapshot_id;
        if (advanceToPair) {
          diffFrom.value = snapshots[1].snapshot_id;
          diffTo.value = snapshots[0].snapshot_id;
        } else {
          if (previousFrom) {
            diffFrom.value = previousFrom;
          } else if (snapshots.length) {
            diffFrom.value = snapshots.length > 1
              ? snapshots[1].snapshot_id
              : snapshots[0].snapshot_id;
          }
          if (previousTo) diffTo.value = previousTo;
          if (!diffTo.value && snapshots.length) diffTo.value = snapshots[0].snapshot_id;
        }
      }

      function renderReceipts(receipts) {
        const container = document.getElementById("load-verification-list");
        container.replaceChildren();
        if (!receipts.length) {
          container.appendChild(el("p", "muted", "No restore receipts recorded yet."));
          return;
        }
        for (const rcpt of receipts) {
          const card = el("div", "item-card");
          const verifiedSet = new Set(rcpt.verified_world_ids || []);
          const allVerified = rcpt.world_ids.length > 0 &&
            rcpt.world_ids.every((wid) => verifiedSet.has(wid));

          card.appendChild(el("strong", "mono", rcpt.receipt_id));
          card.appendChild(
            el(
              "span",
              "muted",
              ` · snapshot ${rcpt.snapshot_id} -> ${rcpt.target_kind}: ${rcpt.target_label}`
            )
          );
          const badges = el("div", "", "");
          badges.style.marginTop = "8px";
          badges.appendChild(
            el("span", "badge badge-ok", "[OK] Snapshot checksums verified & files copied")
          );
          badges.appendChild(
            el(
              "span",
              allVerified ? "badge badge-ok" : "badge badge-warn",
              allVerified
                ? "[OK] All worlds confirmed loading in Minecraft"
                : "[!] Waiting for you to open worlds in Minecraft"
            )
          );
          card.appendChild(badges);

          if (rcpt.staged_backup_path) {
            card.appendChild(
              el("p", "muted mono", `Previous data staged at: ${rcpt.staged_backup_path}`)
            );
          }

          const boxes = [];
          for (const wid of rcpt.world_ids || []) {
            const row = el("div", "check-row");
            const input = document.createElement("input");
            input.type = "checkbox";
            input.id = `load-chk-${rcpt.receipt_id}-${wid}`;
            input.value = wid;
            input.checked = verifiedSet.has(wid);
            const label = el("label", "", `Confirmed ${wid} opens cleanly in Minecraft`);
            label.setAttribute("for", input.id);
            row.appendChild(input);
            row.appendChild(label);
            card.appendChild(row);
            boxes.push(input);
          }

          const saveBtn = el("button", "primary", "Save Load Check");
          saveBtn.type = "button";
          saveBtn.setAttribute("data-testid", "confirm-load-btn");
          saveBtn.addEventListener("click", async () => {
            const checked = boxes.filter((b) => b.checked).map((b) => b.value);
            const res = await apiRequest(
              "POST",
              `/api/receipts/${encodeURIComponent(rcpt.receipt_id)}/confirm-load`,
              { verified_world_ids: checked, replace: true }
            );
            if (!res.ok) return setError(res.data.error || "Could not save load check");
            if (checked.length === 0) {
              setStatus(`[!] Cleared in-game load confirmations for ${rcpt.receipt_id}.`, "warn");
            } else {
              setStatus(
                `[OK] Saved in-game load confirmation for ${rcpt.receipt_id} ` +
                  `(${checked.length}/${rcpt.world_ids.length} confirmed).`,
                "ok"
              );
            }
            await refreshAll();
          });
          card.appendChild(saveBtn);
          container.appendChild(card);
        }
      }

      function clearProtectedViews() {
        const snapList = document.getElementById("snapshots-list");
        const snapSelect = document.getElementById("restore-snapshot-id");
        const diffFrom = document.getElementById("diff-from-snapshot");
        const diffTo = document.getElementById("diff-to-snapshot");
        const rcptList = document.getElementById("load-verification-list");
        const clutterBox = document.getElementById("clutter-review");
        snapList.replaceChildren(
          el("p", "muted", "Grant adult consent above to view snapshots and restore receipts.")
        );
        for (const target of [snapSelect, diffFrom, diffTo]) {
          target.replaceChildren();
          const emptyOpt = el("option", "", "Consent required");
          emptyOpt.value = "";
          target.appendChild(emptyOpt);
        }
        rcptList.replaceChildren(
          el("p", "muted", "Grant adult consent above to view snapshots and restore receipts.")
        );
        clutterBox.replaceChildren();
        clutterBox.hidden = true;
        for (const id of [
          "vault-verify-result",
          "dedup-savings",
          "compat-warning",
          "audit-results",
          "diff-results",
        ]) {
          const panel = document.getElementById(id);
          if (panel) {
            panel.replaceChildren();
            panel.hidden = true;
          }
        }
      }

      async function refreshAll() {
        const statusRes = await apiRequest("GET", "/api/status");
        if (!statusRes.ok) {
          throw new Error(
            statusRes.data.error || `Status request failed (${statusRes.status})`
          );
        }
        renderStatus(statusRes.data);
        if (!statusRes.data.consent) {
          clearProtectedViews();
          return;
        }
        const [snapsRes, rcptRes] = await Promise.all([
          apiRequest("GET", "/api/snapshots"),
          apiRequest("GET", "/api/receipts"),
        ]);
        const errors = [];
        if (snapsRes.ok) {
          const snaps = snapsRes.data.snapshots || [];
          renderSnapshots(snaps);
          if (snaps.length) renderClutter(snaps[0].worlds, "My World Clutter (Latest Snapshot)");
        } else {
          errors.push(snapsRes.data.error || `Snapshots request failed (${snapsRes.status})`);
        }
        if (rcptRes.ok) {
          renderReceipts(rcptRes.data.receipts || []);
        } else {
          errors.push(rcptRes.data.error || `Receipts request failed (${rcptRes.status})`);
        }
        if (errors.length) {
          throw new Error(errors.join("; "));
        }
      }

      document.getElementById("consent-form").addEventListener("submit", async (evt) => {
        evt.preventDefault();
        const adult = document.getElementById("adult-confirm-checkbox").checked;
        const localAck = document.getElementById("consent-local-checkbox").checked;
        const label = document.getElementById("guardian-label-input").value.trim();
        if (!adult || !localAck) {
          return setError("Please confirm both adult and local-only checkboxes before saving.");
        }
        const res = await apiRequest("POST", "/api/consent", {
          guardian_confirmed_adult: true,
          guardian_label: label,
        });
        if (!res.ok) return setError(res.data.error || "Consent rejected");
        setStatus("[OK] Adult parent/guardian consent saved locally.", "ok");
        await refreshAll();
      });

      document.getElementById("revoke-consent-btn").addEventListener("click", async () => {
        const res = await apiRequest("POST", "/api/consent", { revoke: true });
        if (!res.ok) return setError(res.data.error || "Could not revoke consent");
        setStatus("[!] Consent revoked. World access is paused.", "warn");
        await refreshAll();
      });

      document.getElementById("adb-doctor-btn").addEventListener("click", async () => {
        const out = document.getElementById("adb-doctor-output");
        const res = await apiRequest("GET", "/api/adb/doctor");
        out.replaceChildren();
        if (!res.ok) return setError(res.data.error || "ADB doctor failed");
        const devices = res.data.devices || [];
        if (!devices.length) {
          out.textContent = "No Android device connected yet.";
          return setStatus("No Android devices detected.", "warn");
        }
        for (const dev of devices) {
          const card = el("div", "item-card");
          card.appendChild(el("strong", "mono", `${dev.serial} (${dev.state})`));
          card.appendChild(
            el(
              "p",
              "muted",
              `Model: ${dev.model || "unknown"} | Android: ${dev.android_release || "?"} | ` +
                `Minecraft: ${dev.minecraft_version || "not detected"} | ` +
                `Storage: ${dev.storage_location} | Worlds: ${dev.world_count}` +
                (dev.data_extraction_rules
                  ? ` | Extraction rules: ${dev.data_extraction_rules}`
                  : "")
            )
          );
          for (const warning of dev.warnings || []) {
            card.appendChild(el("p", "badge badge-warn", `[!] ${warning}`));
          }
          out.appendChild(card);
        }
        setStatus(`[OK] Checked ${devices.length} Android device(s).`, "ok");
      });

      document.getElementById("adb-pair-form").addEventListener("submit", async (evt) => {
        evt.preventDefault();
        const hostPort = document.getElementById("pair-host-port").value.trim();
        const pairingCode = document.getElementById("pair-code").value.trim();
        const connectHostPort = document.getElementById("connect-host-port").value.trim();
        const payload = { host_port: hostPort, pairing_code: pairingCode };
        if (connectHostPort) payload.connect_host_port = connectHostPort;
        const res = await apiRequest("POST", "/api/adb/pair", payload);
        if (!res.ok) return setError(res.data.error || "Pairing failed");
        setStatus(`[OK] ${res.data.pair_output || "Paired successfully."}`, "ok");
      });

      document.getElementById("verify-vault-btn").addEventListener("click", async () => {
        const box = document.getElementById("vault-verify-result");
        const res = await apiRequest("POST", "/api/vault/verify", {});
        box.replaceChildren();
        if (!res.ok) {
          box.hidden = true;
          return setError(res.data.error || "Vault verification failed");
        }
        box.hidden = false;
        const orphans = Array.isArray(res.data.orphaned_blobs) ? res.data.orphaned_blobs.length : 0;
        const corrupt = Array.isArray(res.data.corrupt_blobs) ? res.data.corrupt_blobs.length : 0;
        const misplaced = Array.isArray(res.data.misplaced_blobs)
          ? res.data.misplaced_blobs.length
          : 0;
        const snapErrs =
          res.data.snapshot_errors && typeof res.data.snapshot_errors === "object"
            ? Object.keys(res.data.snapshot_errors).length
            : 0;
        const rcptErrs =
          res.data.receipt_errors && typeof res.data.receipt_errors === "object"
            ? Object.keys(res.data.receipt_errors).length
            : 0;
        if (res.data.ok) {
          box.appendChild(
            el(
              "p",
              "muted",
              `[OK] Vault verified: ${res.data.snapshot_count} snapshot(s), ` +
                `${res.data.blob_count} blob(s), ${orphans} orphaned.`
            )
          );
          setStatus("[OK] Entire vault passed integrity verification.", "ok");
        } else {
          box.appendChild(
            el(
              "p",
              "badge badge-err",
              `[X] Integrity issues found (${snapErrs} snapshot, ${rcptErrs} receipt, ` +
                `${corrupt} corrupt, ${misplaced} misplaced, ${orphans} orphaned).`
            )
          );
          setError("Vault integrity check found issues.");
        }
      });

      function formatSignedBytes(delta) {
        const n = Number(delta) || 0;
        const sign = n >= 0 ? "+" : "-";
        return `${sign}${formatBytes(Math.abs(n))}`;
      }

      function formatDistMap(dist) {
        const entries = dist && typeof dist === "object" ? Object.entries(dist) : [];
        return entries.length ? entries.map(([k, v]) => `${k}: ${v}`).join(", ") : "none";
      }

      function renderAuditResults(data) {
        const box = document.getElementById("audit-results");
        box.replaceChildren();
        box.hidden = false;
        box.appendChild(
          el(
            "strong",
            "",
            `Readiness Audit: ${data.world_count} world(s) ` +
              `(${data.meaningful_world_count} meaningful, ` +
              `${data.unreadable_world_count} unreadable)`
          )
        );
        box.appendChild(
          el(
            "p",
            "muted",
            `Total size: ${formatBytes(data.total_bytes)} | Bucket: ${data.size_bucket}`
          )
        );
        const badges = el("div");
        const caps = [
          [
            "exceeds_android_25mb_autobackup",
            "[!] Over 25 MB Android Auto Backup",
            "[OK] Within 25 MB Android Auto Backup",
          ],
          [
            "exceeds_realms_3_slot_trial",
            "[!] Over 3-slot Realms trial",
            "[OK] Within 3-slot Realms trial",
          ],
          ["exceeds_4gb_cloud_cap", "[!] Over 4 GB cloud cap", "[OK] Within 4 GB cloud cap"],
        ];
        for (const [key, overLabel, withinLabel] of caps) {
          badges.appendChild(
            data[key]
              ? el("span", "badge badge-warn", overLabel)
              : el("span", "badge badge-ok", withinLabel)
          );
        }
        box.appendChild(badges);
        box.appendChild(
          el(
            "p",
            "muted",
            `Min versions: ${formatDistMap(data.min_version_distribution)} | ` +
              `Last opened: ${formatDistMap(data.last_opened_version_distribution)}`
          )
        );
        const expIds = Array.isArray(data.experimental_world_ids)
          ? data.experimental_world_ids
          : [];
        const clutterItems = Array.isArray(data.clutter) ? data.clutter : [];
        const expDetail = expIds.length ? ` (${expIds.join(", ")})` : "";
        box.appendChild(
          el(
            "p",
            "muted",
            `Experimental worlds: ${expIds.length}${expDetail} | ` +
              `Clutter findings: ${clutterItems.length}`
          )
        );
        for (const item of clutterItems) {
          const flags = Array.isArray(item.flags) ? item.flags.join(", ") : "";
          box.appendChild(el("p", "muted mono", `[!] ${item.world_id}: [${flags}]`));
        }
        const compat = data.compatibility || {};
        const unverifiedIds = Array.isArray(compat.unverified_world_ids)
          ? compat.unverified_world_ids
          : [];
        let compatMsg;
        let compatTone;
        if (!compat.compatible) {
          compatMsg =
            `[X] Incompatible with ${compat.target_version} ` +
            `(${(compat.issues || []).length} issue(s))`;
          compatTone = "badge badge-err";
        } else if (!compat.target_version) {
          compatMsg = "[!] Compatibility unverified: no target version specified";
          compatTone = "badge badge-warn";
        } else if (compat.fully_verified === false || unverifiedIds.length) {
          compatMsg =
            `[!] Compatibility unverified for ${unverifiedIds.length} world(s) ` +
            `(target: ${compat.target_version}): ${unverifiedIds.join(", ")}`;
          compatTone = "badge badge-warn";
        } else {
          compatMsg = `[OK] Compatible (target: ${compat.target_version})`;
          compatTone = "badge badge-ok";
        }
        box.appendChild(el("p", compatTone, compatMsg));
        for (const issue of compat.issues || []) {
          box.appendChild(el("p", "muted", `${issue.world_id}: ${issue.message}`));
        }
      }

      function renderDiffResults(data) {
        const box = document.getElementById("diff-results");
        box.replaceChildren();
        box.hidden = false;
        const added = Array.isArray(data.added_worlds) ? data.added_worlds : [];
        const removed = Array.isArray(data.removed_worlds) ? data.removed_worlds : [];
        const modified = Array.isArray(data.modified_worlds) ? data.modified_worlds : [];
        const unchanged = Array.isArray(data.unchanged_world_ids) ? data.unchanged_world_ids : [];
        box.appendChild(
          el("strong", "mono", `${data.from_snapshot_id} -> ${data.to_snapshot_id}`)
        );
        box.appendChild(
          el(
            "p",
            "muted",
            `Byte delta: ${formatSignedBytes(data.total_bytes_delta)} | ` +
              `${added.length} added, ${removed.length} removed, ` +
              `${modified.length} modified, ${unchanged.length} unchanged`
          )
        );
        for (const [label, tone, list] of [
          ["added", "badge badge-ok", added],
          ["removed", "badge badge-err", removed],
          ["modified", "badge badge-warn", modified],
        ]) {
          for (const item of list) {
            const row = el("div", "world-row");
            const left = el("div");
            left.appendChild(el("span", tone, label));
            const title = item.new_level_name || item.old_level_name || item.world_id;
            left.appendChild(el("strong", "", title));
            if (
              label === "modified" &&
              item.old_level_name &&
              item.new_level_name &&
              item.old_level_name !== item.new_level_name
            ) {
              left.appendChild(
                el("span", "muted", ` (renamed from ${item.old_level_name})`)
              );
            }
            if (label === "added") {
              left.appendChild(
                el("span", "muted mono", ` min version ${item.new_min_version || "unknown"}`)
              );
            } else if (label === "removed") {
              left.appendChild(
                el("span", "muted mono", ` min version ${item.old_min_version || "unknown"}`)
              );
            } else if (item.old_min_version !== item.new_min_version) {
              left.appendChild(
                el(
                  "span",
                  "muted mono",
                  ` min version ${item.old_min_version || "unknown"} -> ` +
                    `${item.new_min_version || "unknown"}`
                )
              );
            }
            left.appendChild(
              el(
                "span",
                "muted mono",
                ` (${item.world_id}: ${formatSignedBytes(item.bytes_delta)}, ` +
                  `files ${item.file_count_delta >= 0 ? "+" : ""}${item.file_count_delta}, ` +
                  `ldb ${item.ldb_file_count_delta >= 0 ? "+" : ""}${item.ldb_file_count_delta}, ` +
                  `changed ${item.changed_file_count})`
              )
            );
            row.appendChild(left);
            box.appendChild(row);
          }
        }
      }

      document.getElementById("audit-form").addEventListener("submit", async (evt) => {
        evt.preventDefault();
        const box = document.getElementById("audit-results");
        const payload = {
          source_kind: document.getElementById("audit-source-kind").value,
          source_path_or_serial_or_id: document.getElementById("audit-source-target").value.trim(),
        };
        const targetVer = document.getElementById("audit-target-version").value.trim();
        if (targetVer) payload.target_version = targetVer;
        const res = await apiRequest("POST", "/api/audit", payload);
        if (!res.ok) {
          box.replaceChildren();
          box.hidden = true;
          return setError(res.data.error || "Audit failed");
        }
        renderAuditResults(res.data);
        setStatus(`[OK] Readiness audit complete (${res.data.world_count} world(s)).`, "ok");
      });

      document.getElementById("diff-form").addEventListener("submit", async (evt) => {
        evt.preventDefault();
        const box = document.getElementById("diff-results");
        const fromId = document.getElementById("diff-from-snapshot").value;
        const toId = document.getElementById("diff-to-snapshot").value;
        const qs = new URLSearchParams({ from: fromId, to: toId });
        const res = await apiRequest("GET", `/api/snapshots/diff?${qs.toString()}`);
        if (!res.ok) {
          box.replaceChildren();
          box.hidden = true;
          return setError(res.data.error || "Snapshot diff failed");
        }
        renderDiffResults(res.data);
        setStatus("[OK] Snapshot comparison complete.", "ok");
      });

      document.getElementById("scan-btn").addEventListener("click", async () => {
        const res = await apiRequest("POST", "/api/scan", {
          source_kind: document.getElementById("backup-source-kind").value,
          source_path_or_serial: document.getElementById("backup-source-target").value.trim(),
        });
        if (!res.ok) return setError(res.data.error || "Scan failed");
        renderClutter(res.data.worlds || [], "My World Clutter (Scan Preview)", res.data);
        setStatus(`[OK] Found ${res.data.world_count} world(s) ready to back up.`, "ok");
      });

      document.getElementById("backup-form").addEventListener("submit", async (evt) => {
        evt.preventDefault();
        const worldRaw = document.getElementById("backup-world-ids").value.trim();
        const payload = {
          source_kind: document.getElementById("backup-source-kind").value,
          source_path_or_serial: document.getElementById("backup-source-target").value.trim(),
          note: document.getElementById("backup-note").value.trim(),
          include_media: document.getElementById("backup-include-media").checked,
        };
        if (worldRaw) {
          payload.world_ids = worldRaw.split(",").map((s) => s.trim()).filter(Boolean);
        }
        const versionText = document.getElementById("backup-source-version").value.trim();
        if (versionText) payload.source_version = versionText;
        const res = await apiRequest("POST", "/api/backup", payload);
        if (!res.ok) return setError(res.data.error || "Backup failed");
        renderDedup(res.data.snapshot);
        setStatus(`[OK] Created snapshot ${res.data.snapshot.snapshot_id}.`, "ok");
        await refreshAll();
      });

      document.getElementById("mcworld-import-form").addEventListener("submit", async (evt) => {
        evt.preventDefault();
        const fileInput = document.getElementById("mcworld-file");
        const file = fileInput.files && fileInput.files[0];
        if (!file) return setError("Please choose a .mcworld file first.");
        const note = document.getElementById("mcworld-note").value.trim();
        const qs = new URLSearchParams({ filename: file.name });
        if (note) qs.set("note", note);
        const bytes = await file.arrayBuffer();
        const resp = await fetch(`/api/mcworld/import?${qs.toString()}`, {
          method: "POST",
          headers: {
            "X-WorldChest-Token": CSRF_TOKEN,
            "Content-Type": "application/octet-stream",
          },
          body: bytes,
        });
        const data = await resp.json();
        if (!resp.ok) return setError(data.error || "Import failed");
        renderDedup(data.snapshot);
        setStatus(`[OK] Imported .mcworld into ${data.snapshot.snapshot_id}.`, "ok");
        await refreshAll();
      });

      document.getElementById("restore-form").addEventListener("submit", async (evt) => {
        evt.preventDefault();
        compatWarning.hidden = true;
        compatWarning.textContent = "";
        const worldRaw = document.getElementById("restore-world-ids").value.trim();
        const payload = {
          snapshot_id: document.getElementById("restore-snapshot-id").value,
          target_kind: document.getElementById("restore-target-kind").value,
          target_path_or_serial: document.getElementById("restore-target-path").value.trim(),
          allow_version_override: document.getElementById("restore-allow-override").checked,
        };
        if (worldRaw) {
          payload.world_ids = worldRaw.split(",").map((s) => s.trim()).filter(Boolean);
        }
        const targetVer = document.getElementById("restore-target-version").value.trim();
        if (targetVer) payload.target_version = targetVer;
        const res = await apiRequest("POST", "/api/restore", payload);
        if (res.status === 409) {
          compatWarning.textContent = `[!] Blocked to protect your world: ${res.data.error}`;
          compatWarning.hidden = false;
          setStatus("[!] Restore paused because the target Minecraft version is older.", "warn");
          return;
        }
        if (!res.ok) return setError(res.data.error || "Restore failed");
        const compatWarnings = res.data.compatibility_warnings || [];
        if (compatWarnings.length) {
          compatWarning.textContent = `[!] ${compatWarnings.join(" ")}`;
          compatWarning.hidden = false;
          setStatus(
            `[!] Files copied (${res.data.receipt.receipt_id}), ` +
              "but compatibility check could not verify all worlds. " +
              "Check Minecraft version before opening.",
            "warn"
          );
        } else {
          setStatus(
            `[OK] Files copied (${res.data.receipt.receipt_id}). ` +
              "Open worlds in Minecraft to verify.",
            "ok"
          );
        }
        await refreshAll();
      });

      refreshAll()
        .then(() => setStatus("Ready. All world backups stay on this computer.", "ok"))
        .catch((err) => setError(`Failed to load local status: ${err}`));
    })();
  </script>
</body>
</html>
"""


def render_dashboard_html(csrf_token: str, *, csp_nonce: str = "") -> str:
    """Render the self-contained Parent Companion dashboard HTML with escaped tokens."""
    replacements = {
        "__CSRF_TOKEN__": html.escape(csrf_token, quote=True),
        "__CSP_NONCE__": html.escape(csp_nonce, quote=True),
        "__BRAND_NAME__": html.escape(BRAND_NAME, quote=True),
        "__SECONDARY_TAGLINE__": html.escape(SECONDARY_TAGLINE, quote=True),
        "__OFFICIAL_DISCLAIMER__": html.escape(OFFICIAL_DISCLAIMER, quote=True),
        "__PUBLISHER_NAME__": html.escape(PUBLISHER_NAME, quote=True),
        "__SUPPORT_EMAIL__": html.escape(SUPPORT_EMAIL, quote=True),
        "__CANONICAL_SITE_URL__": html.escape(CANONICAL_SITE_URL, quote=True),
    }
    rendered = _DASHBOARD_TEMPLATE
    for placeholder, escaped_value in replacements.items():
        rendered = rendered.replace(placeholder, escaped_value)
    return rendered
