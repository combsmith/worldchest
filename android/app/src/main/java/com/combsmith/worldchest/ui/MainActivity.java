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
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.TextView;

import androidx.activity.result.ActivityResultLauncher;
import androidx.activity.result.contract.ActivityResultContracts;
import androidx.appcompat.app.AppCompatActivity;
import androidx.core.content.ContextCompat;
import androidx.core.content.FileProvider;

import com.combsmith.worldchest.R;
import com.combsmith.worldchest.adb.AdbScripts;
import com.combsmith.worldchest.adb.PairingNotificationHelper;
import com.combsmith.worldchest.adb.WorldChestAdbManager;
import com.combsmith.worldchest.domain.BedrockVersion;
import com.combsmith.worldchest.domain.BrandCompliance;
import com.combsmith.worldchest.domain.CompatibilityChecker;
import com.combsmith.worldchest.domain.DeviceAccessException;
import com.combsmith.worldchest.domain.VersionIncompatibleException;
import com.combsmith.worldchest.domain.WorldMetadata;
import com.combsmith.worldchest.vault.AndroidSafDocumentNodeOps;
import com.combsmith.worldchest.vault.SafTreeStorageTarget;
import com.combsmith.worldchest.vault.VaultEngine;

import java.io.File;
import java.security.SecureRandom;
import java.time.Instant;
import java.time.ZoneOffset;
import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.List;
import java.util.Set;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicInteger;

/** Four-step parent UI for consent, SAF vault selection, Wireless Debugging, and backup/restore. */
public class MainActivity extends AppCompatActivity {
    private static final String PREFS_NAME = "worldchest_prefs";
    private static final String KEY_TREE_URI = "vault_tree_uri";
    private static final DateTimeFormatter TAG_TS =
            DateTimeFormatter.ofPattern("yyyyMMdd'T'HHmmssSSSSSS'Z'").withZone(ZoneOffset.UTC);
    private static final SecureRandom TAG_RNG = new SecureRandom();

    // Process-wide single worker so configuration changes never interrupt in-flight
    // backup/restore operations (onDestroy no longer shuts it down).
    private static final ExecutorService EXECUTOR = Executors.newSingleThreadExecutor();
    private final ExecutorService executor = EXECUTOR;

    private EditText inputGuardianLabel;
    private CheckBox checkboxAdult18;
    private CheckBox checkboxLocalCustody;
    private TextView tvConsentStatus;
    private TextView tvFolderStatus;
    private EditText inputPairingPort;
    private EditText inputPairingCode;
    private EditText inputConnectPort;
    private TextView tvAdbStatus;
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

    private final ActivityResultLauncher<String> notificationPermissionLauncher =
            registerForActivityResult(new ActivityResultContracts.RequestPermission(), granted -> {
                if (granted) {
                    PairingNotificationHelper.postPairingNotification(this);
                    appendLog("Posted inline pairing notification.");
                } else {
                    appendLog("Notification permission denied; use the in-app pairing port and code boxes below.");
                }
            });

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_main);

        TextView tvBanner = findViewById(R.id.tv_brand_banner);
        tvBanner.setText(BrandCompliance.formatBrandBanner());

        inputGuardianLabel = findViewById(R.id.input_guardian_label);
        checkboxAdult18 = findViewById(R.id.checkbox_adult_18);
        checkboxLocalCustody = findViewById(R.id.checkbox_local_custody);
        tvConsentStatus = findViewById(R.id.tv_consent_status);
        tvFolderStatus = findViewById(R.id.tv_folder_status);
        inputPairingPort = findViewById(R.id.input_pairing_port);
        inputPairingCode = findViewById(R.id.input_pairing_code);
        inputConnectPort = findViewById(R.id.input_connect_port);
        tvAdbStatus = findViewById(R.id.tv_adb_status);
        tvOperationLog = findViewById(R.id.tv_operation_log);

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
        btnOpenWireless.setOnClickListener(v -> {
            try {
                startActivity(new Intent(Settings.ACTION_APPLICATION_DEVELOPMENT_SETTINGS));
            } catch (ActivityNotFoundException exc) {
                appendLog("Developer Options screen unavailable; open Settings > Developer options manually.");
            }
        });
        btnPostPairingNotif.setOnClickListener(v -> handlePostPairingNotification());
        btnPairAndConnect.setOnClickListener(v -> handlePairAndDoctor());
        btnConnectDoctor.setOnClickListener(v -> handleConnectAndDoctor());
        btnScanWorlds.setOnClickListener(v -> handleScanWorlds());
        btnBackupWorlds.setOnClickListener(v -> handleBackupWorlds());
        btnVerifyVault.setOnClickListener(v -> handleVerifyVault());
        btnExportMcworld.setOnClickListener(v -> handleExportMcworld());
        btnRestoreLatest.setOnClickListener(v -> handleRestoreLatest());
        btnConfirmLoad.setOnClickListener(v -> handleConfirmLoad());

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

    private static void deleteRecursively(File file) {
        if (file == null || !file.exists()) {
            return;
        }
        File[] children = file.listFiles();
        if (children != null) {
            for (File child : children) {
                deleteRecursively(child);
            }
        }
        file.delete();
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
                    if (consent != null && consent.guardianConfirmedAdult()) {
                        tvConsentStatus.setText("Consent active for " + consent.guardianLabel());
                    } else {
                        tvConsentStatus.setText("Folder ready. Save Step 1 parent consent.");
                    }
                    appendLog("Loaded SAF vault target.");
                });
            } catch (RuntimeException exc) {
                runOnUiThread(() -> {
                    if (generation != vaultGeneration.get()) {
                        return;
                    }
                    tvFolderStatus.setText("Folder error: " + exc.getMessage());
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
        executor.execute(() -> {
            try {
                VaultEngine.ConsentRecord record = engine.recordConsent(adult, localOnly, label);
                runOnUiThread(() -> {
                    tvConsentStatus.setText("Consent saved for " + record.guardianLabel());
                    appendLog("Consent recorded (policy v" + record.policyVersion() + ").");
                });
            } catch (RuntimeException exc) {
                runOnUiThread(() -> {
                    tvConsentStatus.setText(exc.getMessage());
                    appendLog("Consent error: " + exc.getMessage());
                });
            }
        });
    }

    private void handlePostPairingNotification() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU
                && ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS)
                != PackageManager.PERMISSION_GRANTED) {
            notificationPermissionLauncher.launch(Manifest.permission.POST_NOTIFICATIONS);
            return;
        }
        PairingNotificationHelper.postPairingNotification(this);
        appendLog("Posted inline pairing notification.");
    }

    private void handlePairAndDoctor() {
        String portText = inputPairingPort.getText().toString().trim();
        String codeText = inputPairingCode.getText().toString().trim();
        String connectText = inputConnectPort.getText().toString().trim();
        executor.execute(() -> {
            try {
                int pairingPort = Integer.parseInt(portText);
                Integer connectPort = connectText.isEmpty() ? null : Integer.parseInt(connectText);
                WorldChestAdbManager manager = WorldChestAdbManager.getInstance(this);
                boolean paired = manager.pairLoopback(pairingPort, codeText);
                if (!paired) {
                    runOnUiThread(() -> tvAdbStatus.setText("Pairing returned false. Check port and code."));
                    return;
                }
                boolean connected = manager.connectLoopback(connectPort);
                if (!connected) {
                    runOnUiThread(() -> tvAdbStatus.setText("Paired, but connect failed. Enter Connect Port."));
                    return;
                }
                showDoctorResult(manager.diagnose());
            } catch (RuntimeException exc) {
                runOnUiThread(() -> {
                    tvAdbStatus.setText("ADB error: " + exc.getMessage());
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
                    runOnUiThread(() -> tvAdbStatus.setText("Connect failed. Pair first or check Connect Port."));
                    return;
                }
                showDoctorResult(manager.diagnose());
            } catch (RuntimeException exc) {
                runOnUiThread(() -> {
                    tvAdbStatus.setText("ADB error: " + exc.getMessage());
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
            tvAdbStatus.setText(summary);
            appendLog(summary);
        });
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
                int worldCount = countWorlds(files);
                appendLogAsync("Scan OK: " + files.size() + " filtered files across " + worldCount + " worlds.");
            } catch (RuntimeException exc) {
                appendLogAsync("Scan failed: " + exc.getMessage());
            } finally {
                deleteRecursively(staging);
            }
        });
    }

    private void handleBackupWorlds() {
        executor.execute(() -> {
            File staging = null;
            try {
                VaultEngine engine = requireVault();
                engine.requireConsent();
                WorldChestAdbManager.DeviceDoctorResult doc = requireLiveDoctor();
                staging = newStagingDir("backup");
                List<String> files = WorldChestAdbManager.getInstance(this)
                        .pullComMojangToDirectory(staging, false);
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
                deleteRecursively(staging);
            }
        });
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
                List<VaultEngine.SnapshotManifest> snaps = engine.listSnapshots();
                if (snaps.isEmpty() || snaps.get(0).worlds().isEmpty()) {
                    appendLogAsync("No snapshot available to export.");
                    return;
                }
                VaultEngine.SnapshotManifest latest = snaps.get(0);
                WorldMetadata firstWorld = latest.worlds().get(0);
                File exportDir = new File(getCacheDir(), "exports");
                File outFile = new File(exportDir, "worldchest-export.mcworld");
                engine.exportWorldToMcworld(latest.snapshotId(), firstWorld.worldId(), outFile);
                Uri contentUri = FileProvider.getUriForFile(
                        this, "com.combsmith.worldchest.fileprovider", outFile);
                Intent sendIntent = new Intent(Intent.ACTION_SEND);
                sendIntent.setType("application/octet-stream");
                sendIntent.putExtra(Intent.EXTRA_STREAM, contentUri);
                sendIntent.setClipData(ClipData.newRawUri("WorldChest export", contentUri));
                sendIntent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
                appendLogAsync("Exported " + firstWorld.levelName() + " to " + contentUri);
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
        });
    }

    private void handleRestoreLatest() {
        executor.execute(() -> {
            File staging = null;
            try {
                VaultEngine engine = requireVault();
                List<VaultEngine.SnapshotManifest> snaps = engine.listSnapshots();
                if (snaps.isEmpty()) {
                    appendLogAsync("No snapshot available to restore.");
                    return;
                }
                VaultEngine.SnapshotManifest latest = snaps.get(0);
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
                staging = newStagingDir("restore");
                File tarGz = new File(staging, "restore.tar.gz");
                Set<String> archiveWorldIds = engine.streamSnapshotToRestoreTarGz(latest.snapshotId(), tarGz);
                String tag = newTimestampTag();
                String stagedPath = WorldChestAdbManager.getInstance(this)
                        .restoreWorldsFromTarGzFile(tarGz, archiveWorldIds, tag, false);
                List<String> worldIds = new ArrayList<>();
                for (WorldMetadata w : latest.worlds()) {
                    worldIds.add(w.worldId());
                }
                VaultEngine.RestoreReceipt receipt = engine.recordRestoreReceipt(
                        latest.snapshotId(), "adb", lastModel, liveVersion, worldIds, stagedPath);
                lastReceiptId = receipt.receiptId();
                lastRestoredWorldIds = worldIds;
                appendLogAsync("Restore complete: " + receipt.receiptId()
                        + " snapshot=" + latest.snapshotId()
                        + " worlds=" + worldIds.size()
                        + " staged=" + stagedPath);
            } catch (RuntimeException exc) {
                appendLogAsync("Restore failed: " + exc.getMessage());
            } finally {
                deleteRecursively(staging);
            }
        });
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

    private static int countWorlds(List<String> files) {
        int count = 0;
        for (String key : files) {
            if (key.startsWith("minecraftWorlds/") && key.endsWith("/level.dat")) {
                count++;
            }
        }
        return count;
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
