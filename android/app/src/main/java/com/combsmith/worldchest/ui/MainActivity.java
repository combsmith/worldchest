package com.combsmith.worldchest.ui;

import android.Manifest;
import android.content.ActivityNotFoundException;
import android.content.ClipData;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.provider.Settings;
import android.view.View;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.TextView;
import android.widget.Toast;

import androidx.activity.result.ActivityResultLauncher;
import androidx.activity.result.contract.ActivityResultContracts;
import androidx.appcompat.app.AlertDialog;
import androidx.appcompat.app.AppCompatActivity;
import androidx.core.content.ContextCompat;
import androidx.core.content.FileProvider;

import com.combsmith.worldchest.R;
import com.combsmith.worldchest.adb.AdbScripts;
import com.combsmith.worldchest.adb.PairingAttempt;
import com.combsmith.worldchest.adb.PairingMemory;
import com.combsmith.worldchest.adb.PairingNotificationHelper;
import com.combsmith.worldchest.adb.RestoreJournal;
import com.combsmith.worldchest.adb.RestoreRecovery;
import com.combsmith.worldchest.adb.StagedWorldPreviews;
import com.combsmith.worldchest.adb.TemporaryWorldCopies;
import com.combsmith.worldchest.adb.WorldChestAdbManager;
import com.combsmith.worldchest.domain.BedrockVersion;
import com.combsmith.worldchest.domain.BrandCompliance;
import com.combsmith.worldchest.domain.CompatibilityChecker;
import com.combsmith.worldchest.domain.DeviceAccessException;
import com.combsmith.worldchest.domain.VersionIncompatibleException;
import com.combsmith.worldchest.domain.WorldMetadata;
import com.combsmith.worldchest.domain.WorldPreview;
import com.combsmith.worldchest.vault.AndroidSafDocumentNodeOps;
import com.combsmith.worldchest.vault.SafTreeStorageTarget;
import com.combsmith.worldchest.vault.VaultEngine;

import java.io.File;
import java.security.SecureRandom;
import java.time.Instant;
import java.time.ZoneId;
import java.time.ZoneOffset;
import java.time.format.DateTimeFormatter;
import java.time.format.DateTimeParseException;
import java.time.format.FormatStyle;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;

/** Four-step parent UI for consent, SAF vault selection, Wireless Debugging, and backup/restore. */
public class MainActivity extends AppCompatActivity {
    private static final String PREFS_NAME = "worldchest_prefs";
    private static final String KEY_TREE_URI = "vault_tree_uri";
    private static final DateTimeFormatter TAG_TS =
            DateTimeFormatter.ofPattern("yyyyMMdd'T'HHmmssSSSSSS'Z'").withZone(ZoneOffset.UTC);
    private static final DateTimeFormatter DISPLAY_TS =
            DateTimeFormatter.ofLocalizedDateTime(FormatStyle.MEDIUM, FormatStyle.SHORT)
                    .withZone(ZoneId.systemDefault());
    private static final SecureRandom TAG_RNG = new SecureRandom();

    // Process-wide single worker so configuration changes never interrupt in-flight
    // backup/restore operations (onDestroy no longer shuts it down).
    private static final ExecutorService EXECUTOR = Executors.newSingleThreadExecutor();
    private final ExecutorService executor = EXECUTOR;
    // Per process like the worker, because a restore outlives the screen that started it.
    private static final PendingRestores PENDING_RESTORES = new PendingRestores();
    // Once per process and first in the worker queue, so no copy still in use can be removed.
    private static final AtomicBoolean LEFTOVERS_PURGED = new AtomicBoolean();
    // One recovery dialog at a time, so repeated taps or reconnects don't stack copies.
    private static final AtomicBoolean RECOVERY_DIALOG_OPEN = new AtomicBoolean();
    // The window is removed without a dismiss callback when its activity is destroyed, so
    // onDestroy dismisses it to release the flag above.
    private AlertDialog recoveryDialog;

    private EditText inputGuardianLabel;
    private CheckBox checkboxAdult18;
    private CheckBox checkboxLocalCustody;
    private TextView tvConsentStatus;
    private ConsentForm consentForm;
    private TextView tvFolderStatus;
    private EditText inputPairingPort;
    private EditText inputPairingCode;
    private EditText inputConnectPort;
    private TextView tvAdbStatus;
    private View groupPairing;
    private WorldListView worldList;
    private Button btnPairingOptions;
    private PairingMemory pairingMemory;
    private RestoreJournal restoreJournal;
    private PairingPanel pairingPanel;
    private TextView tvOperationLog;

    private final AtomicInteger vaultGeneration = new AtomicInteger();
    private final Object vaultLock = new Object();

    private volatile VaultEngine vaultEngine;
    private volatile BedrockVersion lastGameVersion;
    private volatile String lastModel = "Android";
    private volatile String lastReceiptId;
    private volatile List<String> lastRestoredWorldIds = List.of();

    private final ActivityResultLauncher<Uri> folderPickerLauncher =
            registerForActivityResult(new ActivityResultContracts.OpenDocumentTree(), uri -> {
                if (uri == null) {
                    appendLog("Folder selection canceled.");
                    return;
                }
                int flags = Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_GRANT_WRITE_URI_PERMISSION;
                try {
                    getContentResolver().takePersistableUriPermission(uri, flags);
                } catch (SecurityException exc) {
                    appendLog("Folder permission could not be persisted: " + exc.getMessage());
                    return;
                }
                getSharedPreferences(PREFS_NAME, MODE_PRIVATE).edit()
                        .putString(KEY_TREE_URI, uri.toString())
                        .apply();
                initVaultFromUri(uri, true);
            });

    private static final String STATE_PENDING_PAIRING_ACTION = "pending_pairing_action";
    private final PairingSetupFlow pairingSetup = new PairingSetupFlow(new PairingScreens());
    private final ActivityResultLauncher<String> notificationPermissionLauncher =
            registerForActivityResult(new ActivityResultContracts.RequestPermission(),
                    granted -> pairingSetup.onNotificationPermissionResult());

    @Override
    protected void onSaveInstanceState(Bundle outState) {
        super.onSaveInstanceState(outState);
        outState.putInt(STATE_PENDING_PAIRING_ACTION, pairingSetup.pendingAction());
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        if (savedInstanceState != null) {
            pairingSetup.restorePendingAction(
                    savedInstanceState.getInt(STATE_PENDING_PAIRING_ACTION, PairingSetupFlow.NOTHING_PENDING));
        }
        setContentView(R.layout.activity_main);

        TextView tvBanner = findViewById(R.id.tv_brand_banner);
        tvBanner.setText(BrandCompliance.formatBrandBanner());

        inputGuardianLabel = findViewById(R.id.input_guardian_label);
        checkboxAdult18 = findViewById(R.id.checkbox_adult_18);
        checkboxLocalCustody = findViewById(R.id.checkbox_local_custody);
        tvConsentStatus = findViewById(R.id.tv_consent_status);
        consentForm = new ConsentForm(new ConsentForm.Fields() {
            @Override
            public void show(String guardianLabel, boolean confirmed) {
                inputGuardianLabel.setText(guardianLabel);
                checkboxAdult18.setChecked(confirmed);
                checkboxLocalCustody.setChecked(confirmed);
            }

            @Override
            public void showStatus(String status) {
                tvConsentStatus.setText(status);
            }
        });
        tvFolderStatus = findViewById(R.id.tv_folder_status);
        inputPairingPort = findViewById(R.id.input_pairing_port);
        inputPairingCode = findViewById(R.id.input_pairing_code);
        inputConnectPort = findViewById(R.id.input_connect_port);
        tvAdbStatus = findViewById(R.id.tv_adb_status);
        tvOperationLog = findViewById(R.id.tv_operation_log);
        worldList = findViewById(R.id.world_list);
        groupPairing = findViewById(R.id.group_pairing);
        btnPairingOptions = findViewById(R.id.btn_pairing_options);
        pairingMemory = new PairingMemory(this);
        // Holds world IDs, so it stays out of cloud backup and device transfer.
        restoreJournal = new RestoreJournal(getNoBackupFilesDir());
        pairingPanel = new PairingPanel(pairingMemory.isPaired());
        tvAdbStatus.setText(pairingPanel.idleStatus());
        showPairingPanel();

        Button btnSaveConsent = findViewById(R.id.btn_save_consent);
        Button btnChooseFolder = findViewById(R.id.btn_choose_folder);
        Button btnOpenWireless = findViewById(R.id.btn_open_wireless_settings);
        Button btnPostPairingNotif = findViewById(R.id.btn_post_pairing_notification);
        Button btnPairAndConnect = findViewById(R.id.btn_pair_and_connect);
        Button btnConnectDoctor = findViewById(R.id.btn_connect_doctor);
        Button btnScanWorlds = findViewById(R.id.btn_scan_worlds);
        Button btnBackupWorlds = findViewById(R.id.btn_backup_worlds);
        Button btnVerifyVault = findViewById(R.id.btn_verify_vault);
        Button btnExportMcworld = findViewById(R.id.btn_export_mcworld);
        Button btnRestoreLatest = findViewById(R.id.btn_restore_latest);
        Button btnConfirmLoad = findViewById(R.id.btn_confirm_load);

        btnSaveConsent.setOnClickListener(v -> handleSaveConsent());
        btnChooseFolder.setOnClickListener(v -> folderPickerLauncher.launch(null));
        btnOpenWireless.setOnClickListener(v -> pairingSetup.openWirelessDebugging());
        btnPostPairingNotif.setOnClickListener(v -> pairingSetup.postNotificationOnly());
        btnPairAndConnect.setOnClickListener(v -> handlePairAndDoctor());
        btnConnectDoctor.setOnClickListener(v -> handleConnectAndDoctor());
        btnPairingOptions.setOnClickListener(v -> {
            pairingPanel.toggleFields();
            showPairingPanel();
        });
        btnScanWorlds.setOnClickListener(v -> handleScanWorlds());
        btnBackupWorlds.setOnClickListener(v -> handleBackupWorlds());
        btnVerifyVault.setOnClickListener(v -> handleVerifyVault());
        btnExportMcworld.setOnClickListener(v -> handleExportMcworld());
        btnRestoreLatest.setOnClickListener(v -> handleRestoreLatest());
        findViewById(R.id.btn_launch_minecraft).setOnClickListener(v -> handleLaunchMinecraft());
        btnConfirmLoad.setOnClickListener(v -> handleConfirmLoad());

        if (LEFTOVERS_PURGED.compareAndSet(false, true)) {
            executor.execute(this::purgeLeftoverWorldCopies);
        }
        if (restoreJournal.hasEntry() && !PENDING_RESTORES.any()) {
            appendLog(getString(R.string.restore_unknown));
        }

        SharedPreferences prefs = getSharedPreferences(PREFS_NAME, MODE_PRIVATE);
        String savedUri = prefs.getString(KEY_TREE_URI, null);
        if (savedUri != null) {
            initVaultFromUri(Uri.parse(savedUri), false);
        }
    }

    @Override
    protected void onResume() {
        super.onResume();
        VaultEngine engine = vaultEngine;
        if (engine != null) {
            executor.execute(() -> engine.storage().invalidateCache());
        }
        connectAfterNotificationPairing();
    }

    @Override
    protected void onStart() {
        super.onStart();
        // In split screen, pairing can finish while this screen stays open.
        pairingMemory.watch(() -> runOnUiThread(this::connectAfterNotificationPairing));
    }

    @Override
    protected void onDestroy() {
        if (recoveryDialog != null) {
            recoveryDialog.dismiss();
            recoveryDialog = null;
        }
        super.onDestroy();
    }

    @Override
    protected void onStop() {
        pairingMemory.stopWatching();
        super.onStop();
    }

    private void connectAfterNotificationPairing() {
        boolean connectNext = pairingMemory.takeConnectNext();
        if (connectNext || (pairingMemory.isPaired() && !pairingPanel.isPaired())) {
            markPaired();
            tvAdbStatus.setText(pairingPanel.idleStatus());
        }
        if (connectNext) {
            tvAdbStatus.setText("Paired. Connecting…");
            handleConnectAndDoctor();
        }
    }

    private void markPaired() {
        pairingMemory.markPaired();
        pairingPanel.onPaired();
        inputPairingPort.setText("");
        inputPairingCode.setText("");
        showPairingPanel();
    }

    private void showConnectFailed(String reason) {
        pairingPanel.onConnectFailed();
        showPairingPanel();
        tvAdbStatus.setText(pairingPanel.connectFailed(reason));
    }

    private void showPairingPanel() {
        inputConnectPort.setVisibility(pairingPanel.connectPortVisible() ? View.VISIBLE : View.GONE);
        groupPairing.setVisibility(pairingPanel.fieldsVisible() ? View.VISIBLE : View.GONE);
        btnPairingOptions.setVisibility(pairingPanel.toggleVisible() ? View.VISIBLE : View.GONE);
    }

    private static String newTimestampTag() {
        byte[] rand = new byte[3];
        TAG_RNG.nextBytes(rand);
        StringBuilder sb = new StringBuilder(TAG_TS.format(Instant.now())).append('-');
        for (byte b : rand) {
            sb.append(String.format("%02x", b & 0xFF));
        }
        return sb.toString();
    }

    private File newStagingDir(String prefix) {
        File dir = new File(getCacheDir(), prefix + "-" + newTimestampTag());
        if (!dir.mkdirs()) {
            throw new IllegalStateException("Failed creating staging directory: " + dir);
        }
        return dir;
    }

    private void discardStagingDir(File staging) {
        if (staging != null && !TemporaryWorldCopies.delete(staging)) {
            appendLogAsync("Could not remove temporary world copy " + staging.getName());
        }
    }

    private WorldChestAdbManager.DeviceDoctorResult requireLiveDoctor() {
        WorldChestAdbManager.DeviceDoctorResult doc = WorldChestAdbManager.getInstance(this).diagnose();
        if (!doc.minecraftInstalled()) {
            throw new DeviceAccessException(
                    "Minecraft is not installed on this device. Run Connect & Run Doctor first.");
        }
        lastGameVersion = doc.minecraftVersion();
        lastModel = doc.model() == null || doc.model().isEmpty() ? "Android" : doc.model();
        return doc;
    }

    private void initVaultFromUri(Uri treeUri, boolean persist) {
        consentForm.onFolderChanging();
        final int generation;
        synchronized (vaultLock) {
            generation = vaultGeneration.incrementAndGet();
            vaultEngine = null;
        }
        lastReceiptId = null;
        lastRestoredWorldIds = List.of();
        executor.execute(() -> {
            try {
                AndroidSafDocumentNodeOps ops =
                        new AndroidSafDocumentNodeOps(getContentResolver(), treeUri);
                SafTreeStorageTarget target = new SafTreeStorageTarget(treeUri.toString(), ops);
                VaultEngine engine = new VaultEngine(target);
                VaultEngine.ConsentRecord consent = engine.getConsent();
                // Publish on the worker under the same lock that bumps the generation, so
                // a queued vault action always sees the engine and a stale load can never
                // reactivate one.
                synchronized (vaultLock) {
                    if (generation != vaultGeneration.get()) {
                        return;
                    }
                    vaultEngine = engine;
                }
                runOnUiThread(() -> {
                    if (generation != vaultGeneration.get()) {
                        return;
                    }
                    if (persist) {
                        getSharedPreferences(PREFS_NAME, MODE_PRIVATE).edit()
                                .putString(KEY_TREE_URI, treeUri.toString())
                                .apply();
                    }
                    tvFolderStatus.setText("Vault folder selected: " + treeUri.getLastPathSegment());
                    consentForm.onFolderRead(consent != null && consent.guardianConfirmedAdult()
                            ? consent.guardianLabel() : null);
                    appendLog("Loaded SAF vault target.");
                });
            } catch (RuntimeException exc) {
                runOnUiThread(() -> {
                    if (generation != vaultGeneration.get()) {
                        return;
                    }
                    tvFolderStatus.setText("Folder error: " + exc.getMessage());
                    consentForm.onFolderReadFailed();
                    appendLog("Folder error: " + exc.getMessage());
                });
            }
        });
    }

    private void handleSaveConsent() {
        VaultEngine engine = vaultEngine;
        if (engine == null) {
            tvConsentStatus.setText("Select a Step 2 backup folder first, then save consent.");
            return;
        }
        boolean adult = checkboxAdult18.isChecked();
        boolean localOnly = checkboxLocalCustody.isChecked();
        String label = inputGuardianLabel.getText().toString();
        final int generation = vaultGeneration.get();
        executor.execute(() -> {
            try {
                VaultEngine.ConsentRecord record = engine.recordConsent(adult, localOnly, label);
                runOnUiThread(() -> {
                    if (generation != vaultGeneration.get()) {
                        return;
                    }
                    consentForm.onSaved(record.guardianLabel());
                    appendLog("Consent recorded (policy v" + record.policyVersion() + ").");
                });
            } catch (RuntimeException exc) {
                runOnUiThread(() -> {
                    if (generation == vaultGeneration.get()) {
                        tvConsentStatus.setText(exc.getMessage());
                    }
                    appendLog("Consent error: " + exc.getMessage());
                });
            }
        });
    }

    /** Shows the steps {@link PairingSetupFlow} decides on. */
    private final class PairingScreens implements PairingSetupFlow.Host {
        @Override
        public boolean developerOptionsEnabled() {
            return WirelessDebuggingShortcut.developerOptionsEnabled(MainActivity.this);
        }

        @Override
        public boolean needsNotificationPermission() {
            return Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU
                    && ContextCompat.checkSelfPermission(
                            MainActivity.this, Manifest.permission.POST_NOTIFICATIONS)
                    != PackageManager.PERMISSION_GRANTED;
        }

        @Override
        public boolean canShowNotification() {
            return PairingNotificationHelper.canShow(MainActivity.this);
        }

        @Override
        public void explainDeveloperOptions() {
            boolean tablet = getResources().getConfiguration().smallestScreenWidthDp >= 600;
            String path = WirelessDebuggingShortcut.buildNumberPath(Build.MANUFACTURER, tablet);
            showDialog(new AlertDialog.Builder(MainActivity.this)
                    .setTitle(R.string.developer_options_off_title)
                    .setMessage(getString(R.string.developer_options_off_message, path))
                    .setPositiveButton(R.string.developer_options_off_open, (dialog, which) -> {
                        if (!WirelessDebuggingShortcut.openAboutPhone(MainActivity.this)) {
                            appendLog("Open Settings > " + path + " manually.");
                        }
                    })
                    .setNegativeButton(android.R.string.cancel, null));
        }

        @Override
        public void requestNotificationPermission() {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
                notificationPermissionLauncher.launch(Manifest.permission.POST_NOTIFICATIONS);
            }
        }

        @Override
        public void postNotification() {
            PairingNotificationHelper.postPairingNotification(MainActivity.this);
            appendLog("Posted inline pairing notification.");
            Toast.makeText(MainActivity.this, R.string.pairing_notification_hint, Toast.LENGTH_LONG)
                    .show();
        }

        @Override
        public void explainNotificationsOff(Runnable continueAnyway) {
            appendLog("Notifications are off for WorldChest, so the pairing notification can't be shown.");
            showDialog(new AlertDialog.Builder(MainActivity.this)
                    .setTitle(R.string.notifications_off_title)
                    .setMessage(R.string.notifications_off_message)
                    .setPositiveButton(R.string.notifications_off_open, (dialog, which) -> startActivity(
                            new Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS)
                                    .putExtra(Settings.EXTRA_APP_PACKAGE, getPackageName())
                                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)))
                    .setNegativeButton(R.string.notifications_off_continue,
                            (dialog, which) -> continueAnyway.run()));
        }

        @Override
        public void openWirelessDebugging() {
            switch (WirelessDebuggingShortcut.open(MainActivity.this)) {
                case WIRELESS_DEBUGGING ->
                        appendLog("Turn on Wireless debugging, then tap Pair device with pairing code.");
                case DEVELOPER_OPTIONS ->
                        appendLog("Find Wireless debugging in the Debugging section, below USB debugging.");
                case NOTHING ->
                        appendLog("Open Settings > Developer options > Wireless debugging manually.");
            }
        }
    }

    private void handlePairAndDoctor() {
        String portText = inputPairingPort.getText().toString().trim();
        String codeText = inputPairingCode.getText().toString().trim();
        String connectText = inputConnectPort.getText().toString().trim();
        executor.execute(() -> {
            try {
                Integer connectPort = connectText.isEmpty() ? null : Integer.parseInt(connectText);
                WorldChestAdbManager manager = WorldChestAdbManager.getInstance(this);
                PairingAttempt.Result pairing = manager.pairFromReply(portText + " " + codeText);
                if (!pairing.paired()) {
                    runOnUiThread(() -> tvAdbStatus.setText(pairing.message()));
                    return;
                }
                runOnUiThread(this::markPaired);
                boolean connected = manager.connectLoopback(connectPort);
                if (!connected) {
                    runOnUiThread(() -> showConnectFailed("no answer"));
                    return;
                }
                showDoctorResult(manager.diagnose());
            } catch (RuntimeException exc) {
                runOnUiThread(() -> {
                    showConnectFailed(exc.getMessage());
                    appendLog("ADB pair error: " + exc.getMessage());
                });
            }
        });
    }

    private void handleConnectAndDoctor() {
        String connectText = inputConnectPort.getText().toString().trim();
        executor.execute(() -> {
            try {
                Integer connectPort = connectText.isEmpty() ? null : Integer.parseInt(connectText);
                WorldChestAdbManager manager = WorldChestAdbManager.getInstance(this);
                boolean connected = manager.connectLoopback(connectPort);
                if (!connected) {
                    runOnUiThread(() -> showConnectFailed("no answer"));
                    return;
                }
                showDoctorResult(manager.diagnose());
            } catch (RuntimeException exc) {
                runOnUiThread(() -> {
                    showConnectFailed(exc.getMessage());
                    appendLog("ADB connect error: " + exc.getMessage());
                });
            }
        });
    }

    private void showDoctorResult(WorldChestAdbManager.DeviceDoctorResult doc) {
        lastGameVersion = doc.minecraftVersion();
        lastModel = doc.model() == null || doc.model().isEmpty() ? "Android" : doc.model();
        String summary = "Doctor: " + doc.storageLocation().name()
                + ", " + doc.worldIds().size() + " worlds"
                + ", Minecraft " + (doc.minecraftVersion() == null ? "missing" : doc.minecraftVersion())
                + ", Android " + doc.androidRelease()
                + (doc.warnings().isEmpty() ? "" : "\n" + String.join(" ", doc.warnings()));
        runOnUiThread(() -> {
            pairingPanel.onConnected();
            markPaired();
            tvAdbStatus.setText(summary);
            appendLog(summary);
        });
        checkLastRestore();
    }

    private void handleScanWorlds() {
        executor.execute(() -> {
            File staging = null;
            try {
                VaultEngine engine = requireVault();
                engine.requireConsent();
                staging = newStagingDir("scan");
                List<String> files = WorldChestAdbManager.getInstance(this)
                        .pullComMojangToDirectory(staging, false);
                List<WorldPreview> worlds = StagedWorldPreviews.read(staging, files);
                runOnUiThread(() -> showWorlds(worlds));
                appendLogAsync("Scan OK: " + files.size() + " filtered files across " + worlds.size()
                        + " worlds.");
            } catch (RuntimeException exc) {
                appendLogAsync("Scan failed: " + exc.getMessage());
            } finally {
                discardStagingDir(staging);
            }
        });
    }

    private void handleBackupWorlds() {
        executor.execute(() -> {
            try {
                requireVault().requireConsent();
                requireLiveDoctor();
                if (!settleLastRestore()) {
                    appendLogAsync("Backup not started, because the last restore isn't settled.");
                    return;
                }
                if (!WorldChestAdbManager.getInstance(this).isMinecraftRunning()) {
                    backupClosedWorlds();
                    return;
                }
                showDialogAsync(new AlertDialog.Builder(this)
                        .setTitle(R.string.close_minecraft_title)
                        .setMessage(R.string.close_minecraft_message)
                        .setPositiveButton(R.string.close_minecraft_confirm,
                                (dialog, which) -> executor.execute(this::backupClosedWorlds))
                        .setNegativeButton(android.R.string.cancel,
                                (dialog, which) -> appendLog("Backup canceled.")));
            } catch (RuntimeException exc) {
                appendLogAsync("Backup failed: " + exc.getMessage());
            }
        });
    }

    /** Runs on the worker. Stops Minecraft first so a world is never copied while it is changing. */
    private void backupClosedWorlds() {
        File staging = null;
        try {
            VaultEngine engine = requireVault();
            engine.requireConsent();
            WorldChestAdbManager.DeviceDoctorResult doc = requireLiveDoctor();
            // The confirmation dialog can outlive a restore that stopped partway meanwhile.
            if (!settleLastRestore()) {
                appendLogAsync("Backup not started, because the last restore isn't settled.");
                return;
            }
            staging = newStagingDir("backup");
            WorldChestAdbManager manager = WorldChestAdbManager.getInstance(this);
            manager.stopMinecraft();
            List<String> files = manager.pullComMojangToDirectory(staging, false);
            if (manager.isMinecraftRunning()) {
                throw new DeviceAccessException(
                        "Minecraft was opened during the backup, so nothing was saved. "
                                + "Keep it closed and try again.");
            }
            VaultEngine.SnapshotManifest snap = engine.createSnapshotFromDirectory(
                    staging, files, "adb", lastModel, doc.minecraftVersion(),
                    "On-device Android backup", false);
            StringBuilder names = new StringBuilder();
            for (WorldMetadata w : snap.worlds()) {
                if (names.length() > 0) {
                    names.append(", ");
                }
                names.append(w.levelName());
            }
            appendLogAsync("Backup complete: " + snap.snapshotId()
                    + " (" + snap.worlds().size() + " worlds: " + names
                    + ", " + snap.files().size() + " files, "
                    + snap.newlyStoredBytes() + " new B, "
                    + snap.deduplicatedBytes() + " dedup B).");
        } catch (RuntimeException exc) {
            appendLogAsync("Backup failed: " + exc.getMessage());
        } finally {
            discardStagingDir(staging);
        }
    }

    private void handleVerifyVault() {
        executor.execute(() -> {
            try {
                VaultEngine.VerifyReport report = requireVault().verifyAll();
                appendLogAsync("Verify ok=" + report.ok()
                        + " snapshots=" + report.verifiedSnapshots() + "/" + report.snapshotCount()
                        + " receipts=" + report.receiptCount()
                        + " blobs=" + report.blobCount()
                        + " corrupt=" + report.corruptBlobs().size()
                        + " misplaced=" + report.misplacedBlobs().size());
            } catch (RuntimeException exc) {
                appendLogAsync("Verify failed: " + exc.getMessage());
            }
        });
    }

    private void handleExportMcworld() {
        executor.execute(() -> {
            try {
                VaultEngine engine = requireVault();
                VaultEngine.SnapshotListing listing = engine.scanSnapshots();
                logUnreadableSnapshots(listing);
                List<VaultEngine.SnapshotManifest> snaps = listing.snapshots();
                if (snaps.isEmpty()) {
                    appendLogAsync("No readable snapshot available to export.");
                    return;
                }
                String[] labels = new String[snaps.size()];
                for (int i = 0; i < labels.length; i++) {
                    labels[i] = describeSnapshot(snaps.get(i));
                }
                showDialogAsync(new AlertDialog.Builder(this)
                        .setTitle(R.string.export_pick_snapshot)
                        .setItems(labels, (dialog, which) -> executor.execute(
                                () -> pickExportWorld(engine, snaps.get(which))))
                        .setNegativeButton(android.R.string.cancel, null));
            } catch (RuntimeException exc) {
                appendLogAsync("Export failed: " + exc.getMessage());
            }
        });
    }

    private void pickExportWorld(VaultEngine engine, VaultEngine.SnapshotManifest snapshot) {
        try {
            List<WorldPreview> previews = engine.previewWorlds(snapshot);
            showDialogAsync(new AlertDialog.Builder(this)
                    .setTitle(R.string.export_pick_world)
                    .setAdapter(new WorldPreviewAdapter(this, previews), (dialog, which) -> executor.execute(
                            () -> exportWorld(engine, snapshot.snapshotId(), snapshot.worlds().get(which))))
                    .setNegativeButton(android.R.string.cancel, null));
        } catch (RuntimeException exc) {
            appendLogAsync("Export failed: " + exc.getMessage());
        }
    }

    private void exportWorld(VaultEngine engine, String snapshotId, WorldMetadata world) {
        try {
            File exportDir = new File(getCacheDir(), "exports");
            for (String name : TemporaryWorldCopies.pruneStaleExports(
                    exportDir, System.currentTimeMillis())) {
                appendLogAsync("Could not delete stale export " + name);
            }
            // Unique backing file per export so an earlier share recipient still reading its
            // granted URI never sees a truncated or different world.
            File outFile = new File(exportDir,
                    "worldchest-export-" + java.util.UUID.randomUUID() + ".mcworld");
            engine.exportWorldToMcworld(snapshotId, world.worldId(), outFile);
            Uri contentUri = FileProvider.getUriForFile(
                    this, "com.combsmith.worldchest.fileprovider", outFile);
            Intent sendIntent = new Intent(Intent.ACTION_SEND);
            sendIntent.setType("application/octet-stream");
            sendIntent.putExtra(Intent.EXTRA_STREAM, contentUri);
            sendIntent.setClipData(ClipData.newRawUri("WorldChest export", contentUri));
            sendIntent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
            appendLogAsync("Exported " + world.levelName() + " from " + snapshotId + " to " + contentUri);
            runOnUiThread(() -> {
                try {
                    startActivity(Intent.createChooser(sendIntent, "Export .mcworld"));
                } catch (ActivityNotFoundException exc) {
                    appendLog("No app installed to handle .mcworld export.");
                }
            });
        } catch (RuntimeException exc) {
            appendLogAsync("Export failed: " + exc.getMessage());
        }
    }

    /** Removes world copies an earlier, interrupted run of the app left in its cache. */
    private void purgeLeftoverWorldCopies() {
        List<String> failed = TemporaryWorldCopies.purge(getCacheDir(), System.currentTimeMillis());
        if (!failed.isEmpty()) {
            appendLogAsync("Could not remove temporary world copies: " + String.join(", ", failed));
        }
    }

    private void handleRestoreLatest() {
        executor.execute(() -> {
            try {
                VaultEngine engine = requireVault();
                VaultEngine.SnapshotListing listing = engine.scanSnapshots();
                logUnreadableSnapshots(listing);
                if (listing.snapshots().isEmpty()) {
                    appendLogAsync("No readable snapshot available to restore.");
                    return;
                }
                VaultEngine.SnapshotManifest latest = listing.snapshots().get(0);
                boolean damaged = !listing.unreadable().isEmpty();
                String message = getString(R.string.restore_confirm_message, describeSnapshot(latest));
                if (damaged) {
                    message = getString(R.string.restore_fallback_message,
                            String.join("\n", listing.unreadable().keySet())) + "\n\n" + message;
                }
                showDialogAsync(new AlertDialog.Builder(this)
                        .setTitle(damaged ? R.string.restore_fallback_title : R.string.restore_confirm_title)
                        .setMessage(message)
                        .setPositiveButton(
                                damaged ? R.string.restore_fallback_confirm : R.string.restore_confirm,
                                (dialog, which) -> executor.execute(
                                        PENDING_RESTORES.track(() -> restoreSnapshot(engine, latest))))
                        .setNegativeButton(android.R.string.cancel,
                                (dialog, which) -> appendLog("Restore canceled.")));
            } catch (RuntimeException exc) {
                appendLogAsync("Restore failed: " + exc.getMessage());
            }
        });
    }

    /** Runs on the worker. */
    private void restoreSnapshot(VaultEngine engine, VaultEngine.SnapshotManifest latest) {
        File staging = null;
        boolean started = false;
        try {
            WorldChestAdbManager.DeviceDoctorResult doc = requireLiveDoctor();
            BedrockVersion liveVersion = doc.minecraftVersion();
            CompatibilityChecker.CompatibilityReport compat =
                    CompatibilityChecker.checkRestoreCompatibility(latest.worlds(), liveVersion);
            if (!compat.compatible()) {
                throw new VersionIncompatibleException(compat.issues().get(0).message());
            }
            if (!compat.fullyVerified()) {
                appendLogAsync("Advisory: compatibility could not be fully verified (missing version info for "
                        + compat.unverifiedWorldIds().size() + " world(s)); restoring anyway.");
            }
            if (!settleLastRestore()) {
                appendLogAsync("New restore not started, because the last one isn't settled.");
                return;
            }
            staging = newStagingDir("restore");
            File tarGz = new File(staging, "restore.tar.gz");
            Set<String> archiveWorldIds = engine.streamSnapshotToRestoreTarGz(latest.snapshotId(), tarGz);
            List<String> worldIds = new ArrayList<>();
            for (WorldMetadata w : latest.worlds()) {
                worldIds.add(w.worldId());
            }
            RestoreJournal.Entry entry = new RestoreJournal.Entry(newTimestampTag(), latest.snapshotId(),
                    lastModel, liveVersion == null ? "" : liveVersion.toString(), worldIds,
                    engine.storage().getDisplayLabel());
            restoreJournal.save(entry);
            started = true;
            String stagedPath = WorldChestAdbManager.getInstance(this)
                    .restoreWorldsFromTarGzFile(tarGz, archiveWorldIds, entry.tag(), false);
            finishRestore(engine, entry, stagedPath);
        } catch (RuntimeException exc) {
            if (started) {
                appendLogAsync("The restore did not finish: " + exc.getMessage());
                checkLastRestore();
            } else {
                appendLogAsync("Restore failed: " + exc.getMessage());
            }
        } finally {
            discardStagingDir(staging);
        }
    }

    /**
     * Records a restore whose worlds are verified on the device, then stops tracking it.
     * Returns false when the receipt could not be saved and the entry is kept unsettled.
     */
    private boolean finishRestore(VaultEngine engine, RestoreJournal.Entry entry, String stagedPath) {
        VaultEngine.RestoreReceipt receipt;
        try {
            receipt = findReceiptFor(engine, entry, stagedPath);
            if (receipt == null) {
                receipt = engine.recordRestoreReceipt(
                        entry.snapshotId(), "adb", entry.model(),
                        entry.gameVersion().isEmpty() ? null : BedrockVersion.parse(entry.gameVersion()),
                        entry.worldIds(), stagedPath);
            }
        } catch (RuntimeException exc) {
            // Keep the journal entry so a later connection can retry recording the receipt.
            appendLogAsync("Worlds were restored from " + entry.snapshotId()
                    + ", but the receipt could not be saved: " + exc.getMessage()
                    + " Previous worlds: " + stagedPath);
            offerSettleWithoutReceipt(entry, R.string.restore_receipt_message);
            return false;
        }
        lastReceiptId = receipt.receiptId();
        lastRestoredWorldIds = entry.worldIds();
        appendLogAsync("Restore complete: " + receipt.receiptId()
                + " snapshot=" + entry.snapshotId()
                + " worlds=" + entry.worldIds().size()
                + " staged=" + stagedPath);
        restoreRecovery().settle(entry);
        return true;
    }

    /**
     * A receipt already written for this restore, so a retry after a crash or failed settle does
     * not record a second one. The previous-worlds path is unique to the restore's tag.
     */
    private static VaultEngine.RestoreReceipt findReceiptFor(
            VaultEngine engine, RestoreJournal.Entry entry, String stagedPath) {
        for (VaultEngine.RestoreReceipt existing : engine.listRestoreReceipts()) {
            if (existing.snapshotId().equals(entry.snapshotId())
                    && stagedPath.equals(existing.stagedBackupPath())
                    && existing.worldIds().equals(entry.worldIds())) {
                return existing;
            }
        }
        return null;
    }

    private void offerSettleWithoutReceipt(RestoreJournal.Entry entry, int messageRes) {
        if (!RECOVERY_DIALOG_OPEN.compareAndSet(false, true)) {
            return;
        }
        runOnUiThread(() -> showRecoveryDialog(new AlertDialog.Builder(this)
                .setTitle(R.string.restore_receipt_title)
                .setMessage(messageRes)
                .setPositiveButton(R.string.restore_receipt_skip, (dialog, which) -> executor.execute(() -> {
                    try {
                        if (restoreRecovery().settle(entry)) {
                            appendLogAsync("Continued without a receipt for " + entry.snapshotId() + ".");
                        }
                    } catch (RuntimeException exc) {
                        appendLogAsync("Could not settle the restore: " + exc.getMessage());
                    }
                }))
                .setNegativeButton(R.string.restore_receipt_later, null)));
    }

    /** Shows a recovery dialog and lets the next one open once this one is dismissed. */
    private void showRecoveryDialog(AlertDialog.Builder builder) {
        if (isFinishing() || isDestroyed()) {
            RECOVERY_DIALOG_OPEN.set(false);
            return;
        }
        recoveryDialog = builder.setOnDismissListener(dialog -> {
            recoveryDialog = null;
            RECOVERY_DIALOG_OPEN.set(false);
        }).show();
    }

    private RestoreRecovery restoreRecovery() {
        return new RestoreRecovery(restoreJournal, WorldChestAdbManager.getInstance(this));
    }

    /** Runs on the worker. Reports a restore whose result never arrived. */
    private void checkLastRestore() {
        try {
            settleLastRestore();
        } catch (RuntimeException exc) {
            appendLogAsync(getString(R.string.restore_unknown) + " (" + exc.getMessage() + ")");
        }
    }

    /**
     * Runs on the worker. True once no earlier restore is unsettled, so the library on the device
     * is complete and may be backed up or replaced.
     */
    private boolean settleLastRestore() {
        RestoreRecovery recovery = restoreRecovery();
        // Only an unreadable note is offered for discarding. A device failure while inspecting
        // leaves the note in place, so reconnecting can find out how the restore ended.
        try {
            restoreJournal.load();
        } catch (DeviceAccessException exc) {
            offerDiscardDamagedNote(exc);
            return false;
        }
        RestoreRecovery.Result last = recovery.check();
        switch (last.outcome()) {
            case NONE:
                return true;
            case RUNNING:
                appendLogAsync(getString(R.string.restore_still_running));
                return false;
            case RESTORED:
                appendLogAsync("The last restore finished without WorldChest hearing back.");
                return finishUnheardRestore(last);
            case UNCHANGED:
                recovery.settle(last.entry());
                appendLogAsync("The last restore did not go through. The worlds from before it are in place.");
                return true;
            case INTERRUPTED:
                offerUndo(last);
                return false;
        }
        throw new IllegalStateException("Unhandled restore outcome: " + last.outcome());
    }

    /** Records a restore found finished, but only in the backup folder it was started for. */
    private boolean finishUnheardRestore(RestoreRecovery.Result last) {
        RestoreJournal.Entry entry = last.entry();
        VaultEngine engine = vaultEngine;
        if (!ReceiptFolder.accepts(entry.vaultId(),
                engine == null ? null : engine.storage().getDisplayLabel())) {
            appendLogAsync("The last restore was started for a different backup folder, "
                    + "or no backup folder is selected. Select the original folder in Step 2 "
                    + "and connect again to record its receipt, or continue without one.");
            offerSettleWithoutReceipt(entry, R.string.restore_receipt_other_folder_message);
            return false;
        }
        return finishRestore(requireVault(), entry, last.stagedPath());
    }

    private void offerDiscardDamagedNote(RuntimeException cause) {
        appendLogAsync(getString(R.string.restore_unknown) + " (" + cause.getMessage() + ")");
        if (!RECOVERY_DIALOG_OPEN.compareAndSet(false, true)) {
            return;
        }
        runOnUiThread(() -> showRecoveryDialog(new AlertDialog.Builder(this)
                .setTitle(R.string.restore_note_damaged_title)
                .setMessage(R.string.restore_note_damaged_message)
                .setPositiveButton(R.string.restore_note_discard, (dialog, which) -> executor.execute(() -> {
                    try {
                        restoreJournal.clear();
                        appendLogAsync("Discarded the damaged note about the last restore. "
                                + "Check your worlds in Minecraft before relying on them.");
                    } catch (RuntimeException exc) {
                        appendLogAsync("Could not discard the note: " + exc.getMessage());
                    }
                }))
                .setNegativeButton(android.R.string.cancel, null)));
    }

    private void offerUndo(RestoreRecovery.Result last) {
        appendLogAsync("The last restore stopped partway. Previous worlds, if the device had any, are kept at: " + last.stagedPath());
        if (!RECOVERY_DIALOG_OPEN.compareAndSet(false, true)) {
            return;
        }
        runOnUiThread(() -> showRecoveryDialog(new AlertDialog.Builder(this)
                .setTitle(R.string.restore_interrupted_title)
                .setMessage(R.string.restore_interrupted_message)
                .setPositiveButton(R.string.restore_interrupted_undo, (dialog, which) -> executor.execute(
                        PENDING_RESTORES.track(() -> undoRestore(last.entry()))))
                .setNegativeButton(R.string.restore_interrupted_keep, (dialog, which) -> executor.execute(
                        () -> keepInterruptedRestore(last)))));
    }

    private void undoRestore(RestoreJournal.Entry entry) {
        try {
            restoreRecovery().undo(entry);
            appendLogAsync("The worlds from before the restore are back in place.");
        } catch (RuntimeException exc) {
            appendLogAsync("Could not put the previous worlds back: " + exc.getMessage());
        }
    }

    private void keepInterruptedRestore(RestoreRecovery.Result last) {
        try {
            if (restoreRecovery().settle(last.entry())) {
                appendLogAsync("Kept the current worlds, which may be incomplete, so a backup now could miss worlds. "
                        + "Previous worlds, if the device had any, are kept at: " + last.stagedPath());
            }
        } catch (RuntimeException exc) {
            appendLogAsync("Could not keep the current worlds: " + exc.getMessage());
        }
    }

    private static String describeSnapshot(VaultEngine.SnapshotManifest snapshot) {
        String when = snapshot.createdAt();
        try {
            when = DISPLAY_TS.format(Instant.parse(when));
        } catch (DateTimeParseException exc) {
            // Show the stored timestamp as written when it is not ISO-8601.
            when = snapshot.createdAt();
        }
        return when + " (" + snapshot.worlds().size() + " worlds)";
    }

    private void logUnreadableSnapshots(VaultEngine.SnapshotListing listing) {
        for (Map.Entry<String, String> entry : listing.unreadable().entrySet()) {
            appendLogAsync("Damaged backup skipped: " + entry.getKey() + " (" + entry.getValue() + ")");
        }
    }

    private void showDialogAsync(AlertDialog.Builder builder) {
        runOnUiThread(() -> showDialog(builder));
    }

    private void showDialog(AlertDialog.Builder builder) {
        if (isFinishing() || isDestroyed()) {
            return;
        }
        builder.show();
    }

    private void handleConfirmLoad() {
        executor.execute(() -> {
            try {
                VaultEngine engine = requireVault();
                String rcptId = lastReceiptId;
                List<String> worldIds = lastRestoredWorldIds;
                if (rcptId == null || worldIds.isEmpty()) {
                    List<VaultEngine.RestoreReceipt> receipts = engine.listRestoreReceipts();
                    if (receipts.isEmpty()) {
                        appendLogAsync("No restore receipt found to confirm.");
                        return;
                    }
                    rcptId = receipts.get(0).receiptId();
                    worldIds = receipts.get(0).worldIds();
                }
                VaultEngine.RestoreReceipt updated = engine.confirmWorldsLoaded(rcptId, worldIds);
                appendLogAsync("Load confirmed on " + updated.receiptId()
                        + " verified=" + updated.verifiedWorldIds().size());
            } catch (RuntimeException exc) {
                appendLogAsync("Confirm load failed: " + exc.getMessage());
            }
        });
    }

    private VaultEngine requireVault() {
        VaultEngine engine = vaultEngine;
        if (engine == null) {
            throw new IllegalStateException("Choose a Step 2 backup folder first.");
        }
        // Every operation starts here, so refresh SAF listings at the operation boundary.
        engine.storage().invalidateCache();
        return engine;
    }

    private void showWorlds(List<WorldPreview> worlds) {
        worldList.setAdapter(new WorldPreviewAdapter(this, worlds));
    }

    private void handleLaunchMinecraft() {
        if (PENDING_RESTORES.any()) {
            appendLog("A restore is still running. Open Minecraft after it finishes.");
            return;
        }
        if (restoreJournal.hasEntry()) {
            appendLog(getString(R.string.restore_unsettled));
            return;
        }
        Intent launch = getPackageManager().getLaunchIntentForPackage(AdbScripts.MINECRAFT_PACKAGE);
        if (launch == null) {
            appendLog("Minecraft is not installed on this device.");
            return;
        }
        startActivity(launch);
        appendLog("Opened Minecraft. After a restore, check your worlds there, then confirm here.");
    }

    private void appendLogAsync(String line) {
        runOnUiThread(() -> appendLog(line));
    }

    private void appendLog(String line) {
        String existing = tvOperationLog.getText().toString();
        if (existing.isEmpty() || existing.equals(getString(R.string.log_idle))) {
            tvOperationLog.setText(line);
        } else {
            tvOperationLog.setText(line + "\n" + existing);
        }
    }
}
