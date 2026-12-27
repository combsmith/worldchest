package com.combsmith.worldchest.vault;

import com.combsmith.worldchest.domain.BedrockNbtParser;
import com.combsmith.worldchest.domain.BedrockVersion;
import com.combsmith.worldchest.domain.ConsentRequiredException;

import org.json.JSONObject;
import org.junit.Rule;
import org.junit.Test;
import org.junit.rules.TemporaryFolder;

import java.io.File;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;
import static org.junit.Assert.fail;

public class VaultEngineTest {
    @Rule
    public TemporaryFolder tmp = new TemporaryFolder();

    @Test
    public void enforcesDualConsentCreatesV1SchemasVerifiesDedupsExportsAndConfirmsLoad() throws Exception {
        File vaultDir = tmp.newFolder("vault");
        VaultEngine engine = new VaultEngine(new FileStorageTarget(vaultDir));

        try {
            engine.recordConsent(true, false, "Parent");
            fail("Expected ConsentRequiredException when local responsibility unchecked");
        } catch (ConsentRequiredException expected) {
            assertTrue(expected.getMessage().toLowerCase().contains("consent"));
        }

        try {
            engine.listSnapshots();
            fail("Expected ConsentRequiredException before consent granted");
        } catch (ConsentRequiredException expected) {
            assertTrue(expected.getMessage().toLowerCase().contains("consent"));
        }

        engine.recordConsent(true, true, "Parent Tester");
        assertTrue(engine.isConsentActive());

        Map<String, byte[]> files = new LinkedHashMap<>();
        files.put("minecraftWorlds/-HMER0M9SSU=/level.dat",
                BedrockNbtParser.buildBedrockLevelDat(
                        "S22 Test Castle",
                        new int[]{1, 26, 71, 1, 0},
                        new int[]{1, 26, 71, 1, 0},
                        1766700123L,
                        1,
                        42L,
                        null,
                        10));
        files.put("minecraftWorlds/-HMER0M9SSU=/db/000005.ldb", "immutable-ldb-bytes".getBytes(StandardCharsets.UTF_8));
        files.put("minecraftWorlds/-HMER0M9SSU=/db/LOCK", "skip".getBytes(StandardCharsets.UTF_8));
        files.put("minecraftpe/options.txt", "skip".getBytes(StandardCharsets.UTF_8));

        VaultEngine.SnapshotManifest snap1 = engine.createSnapshot(
                files, "adb", "Galaxy Test", BedrockVersion.parse("1.26.71.1"), "First backup", false);
        assertEquals(1, snap1.worlds().size());
        assertEquals(2, snap1.files().size());
        assertEquals(0L, snap1.deduplicatedBytes());
        assertTrue(snap1.newlyStoredBytes() > 0L);

        VaultEngine.SnapshotManifest snap2 = engine.createSnapshot(
                files, "adb", "Galaxy Test", BedrockVersion.parse("1.26.71.1"), "Second backup", false);
        assertEquals(0L, snap2.newlyStoredBytes());
        assertEquals(snap1.totalBytes(), snap2.deduplicatedBytes());

        JSONObject vaultJson = new JSONObject(new String(
                Files.readAllBytes(new File(vaultDir, "vault.json").toPath()),
                StandardCharsets.UTF_8));
        assertEquals(1, vaultJson.getInt("schema_version"));
        assertTrue(vaultJson.getJSONObject("consent").getBoolean("guardian_confirmed_adult"));
        assertEquals("1.0", vaultJson.getJSONObject("consent").getString("policy_version"));

        VaultEngine.RestoreReceipt receipt = engine.recordRestoreReceipt(
                snap1.snapshotId(),
                "adb",
                "Galaxy Test",
                BedrockVersion.parse("1.26.71.1"),
                List.of("-HMER0M9SSU="),
                "/sdcard/Android/data/com.mojang.minecraftpe/files/games_pre_worldchest_test");
        VaultEngine.RestoreReceipt confirmed =
                engine.confirmWorldsLoaded(receipt.receiptId(), List.of("-HMER0M9SSU="));
        assertEquals(List.of("-HMER0M9SSU="), confirmed.verifiedWorldIds());

        VaultEngine.VerifyReport report = engine.verifyAll();
        assertTrue(report.ok());
        assertEquals(2, report.snapshotCount());
        assertEquals(2, report.verifiedSnapshots());
        assertEquals(1, report.receiptCount());
        assertEquals(2, report.blobCount());
        assertTrue(report.corruptBlobs().isEmpty());
        assertTrue(report.misplacedBlobs().isEmpty());

        File mcworldOut = new File(tmp.getRoot(), "castle.mcworld");
        engine.exportWorldToMcworld(snap1.snapshotId(), "-HMER0M9SSU=", mcworldOut);
        assertTrue(mcworldOut.isFile() && mcworldOut.length() > 0);
        assertFalse(engine.listSnapshots().isEmpty());
    }
}
