package com.combsmith.worldchest.vault;

import com.combsmith.worldchest.domain.BedrockNbtParser;
import com.combsmith.worldchest.domain.BedrockVersion;
import com.combsmith.worldchest.domain.ConsentRequiredException;
import com.combsmith.worldchest.domain.WorldChestException;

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
import java.util.Set;

import static org.junit.Assert.assertArrayEquals;
import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNull;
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

    @Test
    public void recordingUnderAChosenReceiptIdWritesOneReceiptOnRetry() throws Exception {
        File vaultDir = tmp.newFolder("vault-receipt-id");
        VaultEngine engine = new VaultEngine(new FileStorageTarget(vaultDir));
        engine.recordConsent(true, true, "Parent");
        List<String> worlds = List.of("-HMER0M9SSU=");

        // A corrupt unrelated receipt never blocks recording this restore's receipt.
        File corrupt = new File(new File(vaultDir, "receipts"), "rcpt-corrupt.json");
        corrupt.getParentFile().mkdirs();
        Files.write(corrupt.toPath(), "{not json".getBytes(StandardCharsets.UTF_8));

        String id = engine.newRestoreReceiptId();
        for (String stagedPath : new String[] {null, "/prev/a"}) {
            String chosen = engine.newRestoreReceiptId();
            VaultEngine.RestoreReceipt first = engine.recordRestoreReceipt(
                    chosen, "snap-1", "adb", "Pixel", null, worlds, stagedPath);
            VaultEngine.RestoreReceipt retry = engine.recordRestoreReceipt(
                    chosen, "snap-1", "adb", "Pixel", null, worlds, stagedPath);
            assertEquals(chosen, first.receiptId());
            assertEquals(first, retry);
        }
        assertEquals(2, new File(vaultDir, "receipts").list((d, n) -> n.startsWith("rcpt-2")).length);
        assertFalse(new File(new File(vaultDir, "receipts"), id + ".json").exists());
    }

    @Test
    public void recordingWithoutAnIdStillWorksAndAnUnreadableReceiptUnderTheIdIsReplaced() throws Exception {
        File vaultDir = tmp.newFolder("vault-receipt-old");
        VaultEngine engine = new VaultEngine(new FileStorageTarget(vaultDir));
        engine.recordConsent(true, true, "Parent");
        List<String> worlds = List.of("-HMER0M9SSU=");

        VaultEngine.RestoreReceipt old = engine.recordRestoreReceipt(
                "", "snap-1", "adb", "Pixel", null, worlds, null);
        assertTrue(old.receiptId().startsWith("rcpt-"));

        File broken = new File(new File(vaultDir, "receipts"), "rcpt-broken-1.json");
        Files.write(broken.toPath(), "{not json".getBytes(StandardCharsets.UTF_8));
        VaultEngine.RestoreReceipt replaced = engine.recordRestoreReceipt(
                "rcpt-broken-1", "snap-1", "adb", "Pixel", null, worlds, null);
        assertEquals("rcpt-broken-1", replaced.receiptId());

        try {
            engine.recordRestoreReceipt("../x", "snap-1", "adb", "Pixel", null, worlds, null);
            fail("an unsafe receipt id must be rejected");
        } catch (WorldChestException expected) {
            // expected
        }
    }

    @Test
    public void rfc1321ChecksumMatchesStandardTestVectors() {
        assertEquals("d41d8cd98f00b204e9800998ecf8427e", Rfc1321Checksum.computeHex(new byte[0]));
        assertEquals("900150983cd24fb0d6963f7d28e17f72",
                Rfc1321Checksum.computeHex("abc".getBytes(StandardCharsets.UTF_8)));
        assertEquals("f96b697d7cb7938d525a2f31aaf161d0",
                Rfc1321Checksum.computeHex("message digest".getBytes(StandardCharsets.UTF_8)));
        assertEquals("57edf4a22be3c955ac49da2e2107b67a", Rfc1321Checksum.computeHex(
                "12345678901234567890123456789012345678901234567890123456789012345678901234567890"
                        .getBytes(StandardCharsets.UTF_8)));
    }

    @Test
    public void streamsSnapshotFromDirectoryHealsCorruptDedupBlobAndBuildsRestoreArchive() throws Exception {
        File vaultDir = tmp.newFolder("vault2");
        VaultEngine engine = new VaultEngine(new FileStorageTarget(vaultDir));
        engine.recordConsent(true, true, "Parent");

        File staged = tmp.newFolder("staged");
        byte[] levelDat = BedrockNbtParser.buildBedrockLevelDat(
                "Castle", new int[]{1, 26, 70, 0, 0}, null, 1L, 0, 7L, null, 10);
        byte[] ldb = "ldb-chunk".getBytes(StandardCharsets.UTF_8);
        File worldDir = new File(staged, "MinecraftWorlds/w1/db");
        assertTrue(worldDir.mkdirs());
        Files.write(new File(staged, "MinecraftWorlds/w1/level.dat").toPath(), levelDat);
        Files.write(new File(worldDir, "000001.ldb").toPath(), ldb);

        // Pre-plant a corrupt (truncated) blob under the ldb's content hash.
        String sha = sha256Hex(ldb);
        File corrupt = new File(vaultDir, "blobs/" + sha.substring(0, 2) + "/" + sha);
        assertTrue(corrupt.getParentFile().mkdirs());
        Files.write(corrupt.toPath(), new byte[0]);

        VaultEngine.SnapshotManifest snap = engine.createSnapshotFromDirectory(
                staged,
                List.of("MinecraftWorlds/w1/level.dat", "MinecraftWorlds/w1/db/000001.ldb"),
                "adb", "Test", BedrockVersion.parse("1.26.71"), "dir", false);
        assertEquals(2, snap.files().size());
        assertEquals(0L, snap.deduplicatedBytes());
        assertTrue(snap.files().get(0).relativePath().startsWith("minecraftWorlds/w1/"));
        assertEquals(1, snap.worlds().get(0).ldbFileCount());
        assertArrayEquals(ldb, Files.readAllBytes(corrupt.toPath()));
        assertTrue(engine.verifyAll().ok());

        File tarGz = new File(tmp.getRoot(), "restore.tar.gz");
        Set<String> ids = engine.streamSnapshotToRestoreTarGz(snap.snapshotId(), tarGz);
        assertEquals(Set.of("w1"), ids);
        assertTrue(tarGz.length() > 0);
    }

    @Test
    public void reportsUnreadableSnapshotsInsteadOfSilentlyFallingBack() throws Exception {
        File vaultDir = tmp.newFolder("vault3");
        VaultEngine engine = new VaultEngine(new FileStorageTarget(vaultDir));
        engine.recordConsent(true, true, "Parent");
        Map<String, byte[]> files = Map.of("minecraftWorlds/w1/level.dat",
                BedrockNbtParser.buildBedrockLevelDat(
                        "Castle", new int[]{1, 26, 70, 0, 0}, null, 1L, 0, 7L, null, 10));
        VaultEngine.SnapshotManifest intact = engine.createSnapshot(
                files, "adb", "Test", BedrockVersion.parse("1.26.71"), "old", false);
        VaultEngine.SnapshotManifest newest = engine.createSnapshot(
                files, "adb", "Test", BedrockVersion.parse("1.26.71"), "new", false);

        VaultEngine.SnapshotListing clean = engine.scanSnapshots();
        assertEquals(2, clean.snapshots().size());
        assertTrue(clean.unreadable().isEmpty());

        File manifest = new File(vaultDir, "snapshots/" + newest.snapshotId() + ".json");
        Files.write(manifest.toPath(), "{\"schema_version\": 1, \"snap".getBytes(StandardCharsets.UTF_8));

        VaultEngine.SnapshotListing damaged = engine.scanSnapshots();
        assertEquals(1, damaged.snapshots().size());
        assertEquals(intact.snapshotId(), damaged.snapshots().get(0).snapshotId());
        assertEquals(Set.of(newest.snapshotId()), damaged.unreadable().keySet());
        try {
            engine.listSnapshots();
            fail("Expected listSnapshots to reject an unreadable manifest, matching Python");
        } catch (WorldChestException expected) {
            assertTrue(expected.getMessage().contains(newest.snapshotId()));
        }
    }

    private static String sha256Hex(byte[] data) throws Exception {
        byte[] d = java.security.MessageDigest.getInstance("SHA-256").digest(data);
        StringBuilder sb = new StringBuilder();
        for (byte b : d) {
            sb.append(String.format("%02x", b & 0xFF));
        }
        return sb.toString();
    }

    @Test
    public void previewsShowBackedUpPicturesAndSurviveADamagedOne() throws Exception {
        File vaultDir = tmp.newFolder("preview-vault");
        VaultEngine engine = new VaultEngine(new FileStorageTarget(vaultDir));
        engine.recordConsent(true, true, "Parent Tester");
        byte[] icon = "picture".getBytes(StandardCharsets.UTF_8);
        Map<String, byte[]> files = new LinkedHashMap<>();
        files.put("minecraftWorlds/abc=/level.dat", BedrockNbtParser.buildBedrockLevelDat(
                "Castle", new int[]{1, 26, 71, 1, 0}, new int[]{1, 26, 71, 1, 0},
                1766700123L, 1, 42L, null, 10));
        files.put("minecraftWorlds/abc=/world_icon.jpeg", icon);
        VaultEngine.SnapshotManifest snapshot = engine.createSnapshot(
                files, "adb", "Galaxy Test", BedrockVersion.parse("1.26.71.1"), "Backup", false);

        assertEquals("Castle", engine.previewWorlds(snapshot).get(0).name());
        assertArrayEquals(icon, engine.previewWorlds(snapshot).get(0).icon());

        String sha = snapshot.files().stream()
                .filter(entry -> entry.relativePath().endsWith("world_icon.jpeg"))
                .findFirst().orElseThrow().contentHash();
        Files.write(new File(vaultDir, "blobs/" + sha.substring(0, 2) + "/" + sha).toPath(), new byte[]{0});
        assertNull(engine.previewWorlds(snapshot).get(0).icon());

        Files.write(new File(vaultDir, "blobs/" + sha.substring(0, 2) + "/" + sha).toPath(),
                new byte[64 * 1024]);
        assertNull(engine.previewWorlds(snapshot).get(0).icon());
    }

    @Test
    public void boundedReadRejectsBlobsLargerThanTheLimit() throws Exception {
        FileStorageTarget storage = new FileStorageTarget(tmp.newFolder("bounded-vault"));
        storage.writeImmutableBytes("blobs/ab/x", new byte[10]);
        assertEquals(10, storage.readBytesBounded("blobs/ab/x", 10).length);
        assertNull(storage.readBytesBounded("blobs/ab/x", 9));
    }
}
