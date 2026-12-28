package com.combsmith.worldchest.vault;

import com.combsmith.worldchest.domain.WorldChestException;

import org.junit.Test;

import java.nio.charset.StandardCharsets;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

import static org.junit.Assert.assertArrayEquals;
import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;
import static org.junit.Assert.fail;

public class SafTreeStorageTargetTest {

    private static final class FakeSafDocOps implements DocumentNodeOps {
        private final Map<String, Map<String, byte[]>> dirs = new LinkedHashMap<>();
        private final Map<String, String> parentOf = new LinkedHashMap<>();
        private final Map<String, String> nameOf = new LinkedHashMap<>();
        private final Map<String, byte[]> files = new LinkedHashMap<>();
        private int nextId = 1;
        private int listCalls = 0;
        String failTruncateTargetName = null;
        byte[] partialBytesOnFailure = null;
        boolean failNextWriteOnce = false;

        FakeSafDocOps() {
            dirs.put("root", new LinkedHashMap<>());
            nameOf.put("root", "root");
        }

        @Override
        public DocRef root() {
            return new DocRef("root", "root", true);
        }

        @Override
        public Map<String, DocRef> listDir(DocRef dir) {
            listCalls++;
            Map<String, byte[]> children = dirs.get(dir.uri());
            if (children == null) {
                return Map.of();
            }
            Map<String, DocRef> out = new LinkedHashMap<>();
            for (String childUri : children.keySet()) {
                out.put(nameOf.get(childUri), new DocRef(childUri, nameOf.get(childUri), dirs.containsKey(childUri)));
            }
            return out;
        }

        @Override
        public DocRef createDir(DocRef parent, String name) {
            String uniqueName = deduplicateName(parent, name);
            String uri = "doc-" + (nextId++);
            dirs.put(uri, new LinkedHashMap<>());
            dirs.get(parent.uri()).put(uri, new byte[0]);
            parentOf.put(uri, parent.uri());
            nameOf.put(uri, uniqueName);
            return new DocRef(uri, uniqueName, true);
        }

        @Override
        public DocRef createFile(DocRef parent, String mimeType, String name) {
            // Simulate Android SAF appending " (1)" instead of overwriting an existing name.
            String uniqueName = deduplicateName(parent, name);
            String uri = "doc-" + (nextId++);
            files.put(uri, new byte[0]);
            dirs.get(parent.uri()).put(uri, new byte[0]);
            parentOf.put(uri, parent.uri());
            nameOf.put(uri, uniqueName);
            return new DocRef(uri, uniqueName, false);
        }

        private String deduplicateName(DocRef parent, String baseName) {
            Map<String, DocRef> existing = new LinkedHashMap<>();
            for (String childUri : dirs.get(parent.uri()).keySet()) {
                existing.put(nameOf.get(childUri), new DocRef(childUri, nameOf.get(childUri), false));
            }
            if (!existing.containsKey(baseName)) {
                return baseName;
            }
            int dot = baseName.lastIndexOf('.');
            String stem = dot > 0 ? baseName.substring(0, dot) : baseName;
            String ext = dot > 0 ? baseName.substring(dot) : "";
            int n = 1;
            while (existing.containsKey(stem + " (" + n + ")" + ext)) {
                n++;
            }
            return stem + " (" + n + ")" + ext;
        }

        @Override
        public byte[] readDoc(DocRef file) {
            byte[] data = files.get(file.uri());
            if (data == null) {
                throw new WorldChestException("Missing doc: " + file.uri());
            }
            return data.clone();
        }

        @Override
        public void writeDocTruncate(DocRef file, byte[] bytes) {
            String name = nameOf.get(file.uri());
            if (failTruncateTargetName != null && failTruncateTargetName.equals(name)) {
                if (partialBytesOnFailure != null) {
                    files.put(file.uri(), partialBytesOnFailure.clone());
                } else {
                    files.put(file.uri(), new byte[0]);
                }
                failTruncateTargetName = null;
                throw new WorldChestException("Simulated interrupted write on " + name);
            }
            if (failNextWriteOnce && name.endsWith(".next")) {
                failNextWriteOnce = false;
                files.put(file.uri(), "{\"partial".getBytes(StandardCharsets.UTF_8));
                throw new WorldChestException("Simulated failure writing .next");
            }
            files.put(file.uri(), bytes.clone());
        }

        @Override
        public boolean deleteDoc(DocRef file) {
            String parent = parentOf.remove(file.uri());
            if (parent == null) {
                return false;
            }
            dirs.get(parent).remove(file.uri());
            files.remove(file.uri());
            nameOf.remove(file.uri());
            return true;
        }

        byte[] rawFileBytes(String name) {
            for (Map.Entry<String, String> entry : nameOf.entrySet()) {
                if (name.equals(entry.getValue())) {
                    return files.get(entry.getKey());
                }
            }
            return null;
        }

        List<String> rootNames() {
            return List.copyOf(listDir(root()).keySet());
        }
    }

    @Test
    public void rewritesMutableDocsWithoutCreatingDuplicateSuffixesAndCachesDirs() {
        FakeSafDocOps ops = new FakeSafDocOps();
        SafTreeStorageTarget target = new SafTreeStorageTarget("saf://test", ops);

        byte[] v1 = "{\"schema_version\":1,\"rev\":1}\n".getBytes(StandardCharsets.UTF_8);
        byte[] v2 = "{\"schema_version\":1,\"rev\":2}\n".getBytes(StandardCharsets.UTF_8);
        target.writeMutableBytes("vault.json", v1);
        target.writeMutableBytes("vault.json", v2);

        List<String> names = ops.rootNames();
        assertTrue(names.contains("vault.json"));
        assertTrue(names.contains("vault.json.next"));
        assertTrue(names.contains("vault.json.bak"));
        assertFalse(names.contains("vault (1).json"));
        assertEquals("{\"schema_version\":1,\"rev\":2}\n", new String(target.readBytes("vault.json"), StandardCharsets.UTF_8));

        int beforeBlobs = ops.listCalls;
        for (int i = 0; i < 30; i++) {
            String hash = String.format("aa%062x", i);
            target.writeImmutableBytes("blobs/aa/" + hash, ("data-" + i).getBytes(StandardCharsets.UTF_8));
        }
        int afterBlobs = ops.listCalls;
        assertTrue("Expected cached shard dir listing instead of O(N^2), calls=" + (afterBlobs - beforeBlobs),
                (afterBlobs - beforeBlobs) <= 3);
    }

    @Test
    public void recoversFromTruncatedPrimaryUsingNextJournalAndRepairsPrimary() {
        FakeSafDocOps ops = new FakeSafDocOps();
        SafTreeStorageTarget target = new SafTreeStorageTarget("saf://test", ops);

        byte[] v1 = "{\"schema_version\":1,\"rev\":1}\n".getBytes(StandardCharsets.UTF_8);
        byte[] v2 = "{\"schema_version\":1,\"rev\":2}\n".getBytes(StandardCharsets.UTF_8);
        target.writeMutableBytes("vault.json", v1);

        ops.failTruncateTargetName = "vault.json";
        ops.partialBytesOnFailure = "{\"schema_ver".getBytes(StandardCharsets.UTF_8);
        try {
            target.writeMutableBytes("vault.json", v2);
            fail("Expected interrupted write exception");
        } catch (WorldChestException expected) {
            assertTrue(expected.getMessage().contains("interrupted"));
        }

        // Simulate fresh app restart with clean cache.
        SafTreeStorageTarget restarted = new SafTreeStorageTarget("saf://test", ops);
        String recovered = new String(restarted.readBytes("vault.json"), StandardCharsets.UTF_8);
        assertEquals("{\"schema_version\":1,\"rev\":2}\n", recovered);
        assertEquals("{\"schema_version\":1,\"rev\":2}\n",
                new String(ops.rawFileBytes("vault.json"), StandardCharsets.UTF_8));
    }

    @Test
    public void recoversFromBakWhenPrimaryAndNextAreCorrupt() {
        FakeSafDocOps ops = new FakeSafDocOps();
        SafTreeStorageTarget target = new SafTreeStorageTarget("saf://test", ops);

        byte[] v1 = "{\"schema_version\":1,\"rev\":1}\n".getBytes(StandardCharsets.UTF_8);
        byte[] v2 = "{\"schema_version\":1,\"rev\":2}\n".getBytes(StandardCharsets.UTF_8);
        target.writeMutableBytes("vault.json", v1);
        target.writeMutableBytes("vault.json", v2);

        // Corrupt primary and .next, leaving valid .bak (v1).
        for (Map.Entry<String, DocumentNodeOps.DocRef> entry : ops.listDir(ops.root()).entrySet()) {
            if ("vault.json".equals(entry.getKey()) || "vault.json.next".equals(entry.getKey())) {
                ops.files.put(entry.getValue().uri(), new byte[0]);
            }
        }
        SafTreeStorageTarget restarted = new SafTreeStorageTarget("saf://test", ops);
        String recovered = new String(restarted.readBytes("vault.json"), StandardCharsets.UTF_8);
        assertEquals("{\"schema_version\":1,\"rev\":1}\n", recovered);
    }

    @Test
    public void failsLoudWhenAllCopiesAreCorruptAndNeverReinitializes() {
        FakeSafDocOps ops = new FakeSafDocOps();
        SafTreeStorageTarget target = new SafTreeStorageTarget("saf://test", ops);
        target.writeMutableBytes("vault.json", "{\"schema_version\":1,\"rev\":1}\n".getBytes(StandardCharsets.UTF_8));

        for (DocumentNodeOps.DocRef ref : ops.listDir(ops.root()).values()) {
            ops.files.put(ref.uri(), "corrupt".getBytes(StandardCharsets.UTF_8));
        }
        SafTreeStorageTarget restarted = new SafTreeStorageTarget("saf://test", ops);
        try {
            restarted.readBytes("vault.json");
            fail("Expected failure when primary, .next, and .bak are all corrupt");
        } catch (WorldChestException expected) {
            assertTrue(expected.getMessage().toLowerCase().contains("corrupt"));
        }
    }

    @Test
    public void interruptedImmutableWriteIsRepairedOnRetryWithoutDuplicateSuffix() {
        FakeSafDocOps ops = new FakeSafDocOps();
        SafTreeStorageTarget target = new SafTreeStorageTarget("saf://test", ops);
        String hash = "ab" + "0".repeat(62);
        byte[] data = "blob-payload".getBytes(StandardCharsets.UTF_8);

        ops.failTruncateTargetName = hash;
        ops.partialBytesOnFailure = "blob".getBytes(StandardCharsets.UTF_8);
        try {
            target.writeImmutableBytes("blobs/ab/" + hash, data);
            fail("Expected interrupted immutable write");
        } catch (WorldChestException expected) {
            assertTrue(expected.getMessage().contains("interrupted"));
        }

        target.writeImmutableBytes("blobs/ab/" + hash, data);
        assertArrayEquals(data, target.readBytes("blobs/ab/" + hash));
        List<String> names = target.listChildren("blobs/ab");
        assertEquals(List.of(hash), names);
    }

    @Test
    public void invalidateCacheSurfacesExternallySyncedFiles() {
        FakeSafDocOps ops = new FakeSafDocOps();
        SafTreeStorageTarget target = new SafTreeStorageTarget("saf://test", ops);
        target.writeImmutableBytes("snapshots/snap-a.json", "{\"schema_version\":1}".getBytes(StandardCharsets.UTF_8));
        assertEquals(List.of("snap-a.json"), target.listChildren("snapshots"));

        // Simulate another device syncing a new snapshot into the same folder.
        SafTreeStorageTarget other = new SafTreeStorageTarget("saf://other", ops);
        other.writeImmutableBytes("snapshots/snap-b.json", "{\"schema_version\":1}".getBytes(StandardCharsets.UTF_8));

        assertEquals(List.of("snap-a.json"), target.listChildren("snapshots"));
        target.invalidateCache();
        assertEquals(List.of("snap-a.json", "snap-b.json"), target.listChildren("snapshots"));
    }

    @Test
    public void listChildrenSurfacesJournalOnlyReceiptsForRecovery() {
        FakeSafDocOps ops = new FakeSafDocOps();
        SafTreeStorageTarget target = new SafTreeStorageTarget("saf://test", ops);
        byte[] doc = "{\"schema_version\":1,\"rev\":1}\n".getBytes(StandardCharsets.UTF_8);
        target.writeMutableBytes("receipts/r1.json", doc);
        target.writeMutableBytes("receipts/r2.json", doc);
        DocumentNodeOps.DocRef dir = ops.listDir(ops.root()).get("receipts");
        assertTrue(ops.deleteDoc(ops.listDir(dir).get("r1.json")));
        assertFalse(ops.listDir(dir).containsKey("r1.json"));

        SafTreeStorageTarget restarted = new SafTreeStorageTarget("saf://test", ops);
        assertEquals(List.of("r1.json", "r2.json"), restarted.listChildren("receipts"));
        assertArrayEquals(doc, restarted.readBytes("receipts/r1.json"));
    }

    @Test
    public void listChildrenHidesJournalOnlyReceiptsWithoutRecoverableJournal() {
        FakeSafDocOps ops = new FakeSafDocOps();
        SafTreeStorageTarget target = new SafTreeStorageTarget("saf://test", ops);
        byte[] doc = "{\"schema_version\":1,\"rev\":1}\n".getBytes(StandardCharsets.UTF_8);
        target.writeMutableBytes("receipts/r1.json", doc);
        target.writeMutableBytes("receipts/r2.json", doc);
        DocumentNodeOps.DocRef dir = ops.listDir(ops.root()).get("receipts");
        Map<String, DocumentNodeOps.DocRef> kids = ops.listDir(dir);
        ops.files.put(kids.get("r1.json.next").uri(), "{\"partial".getBytes(StandardCharsets.UTF_8));
        assertTrue(ops.deleteDoc(kids.get("r1.json")));

        SafTreeStorageTarget restarted = new SafTreeStorageTarget("saf://test", ops);
        assertEquals(List.of("r2.json"), restarted.listChildren("receipts"));
    }

    @Test
    public void journalRecoveryNeverReinstatesConsentWithdrawnElsewhere() {
        FakeSafDocOps ops = new FakeSafDocOps();
        VaultEngine engine = new VaultEngine(new SafTreeStorageTarget("saf://test", ops));
        engine.recordConsent(true, true, "Parent");
        assertTrue(engine.isConsentActive());

        // Desktop withdraws consent by rewriting only vault.json, which is later damaged.
        DocumentNodeOps.DocRef primary = ops.listDir(ops.root()).get("vault.json");
        ops.files.put(primary.uri(), "{\"schema_version\":1,\"consent\":null}".getBytes(StandardCharsets.UTF_8));
        assertFalse(engine.isConsentActive());
        ops.files.put(primary.uri(), "{\"schema_ver".getBytes(StandardCharsets.UTF_8));

        VaultEngine restarted = new VaultEngine(new SafTreeStorageTarget("saf://test", ops));
        assertFalse(restarted.isConsentActive());
        assertTrue(new String(ops.rawFileBytes("vault.json"), StandardCharsets.UTF_8).contains("created_at"));
        restarted.recordConsent(true, true, "Parent");
        assertTrue(restarted.isConsentActive());
    }
}
