package com.combsmith.worldchest.vault;

import com.combsmith.worldchest.domain.WorldChestException;
import com.combsmith.worldchest.domain.WorldFileFilter;

import org.json.JSONException;
import org.json.JSONObject;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

/**
 * Android SAF StorageTarget implementing per-directory URI caching and the ADR-008
 * recoverable commit protocol (.next -> .bak -> primary "wt") for mutable documents.
 */
public final class SafTreeStorageTarget implements StorageTarget {
    private static final String MIME_JSON = "application/json";
    private static final String MIME_OCTET = "application/octet-stream";

    private final String displayLabel;
    private final DocumentNodeOps ops;
    private final Map<String, DocumentNodeOps.DocRef> dirRefCache = new HashMap<>();
    private final Map<String, Map<String, DocumentNodeOps.DocRef>> dirChildrenCache = new HashMap<>();

    private record JournalEntry(long sequence, byte[] payload) {
    }

    public SafTreeStorageTarget(String displayLabel, DocumentNodeOps ops) {
        this.displayLabel = displayLabel;
        this.ops = ops;
        this.dirRefCache.put("", ops.root());
    }

    @Override
    public synchronized void invalidateCache() {
        dirChildrenCache.clear();
        dirRefCache.clear();
        dirRefCache.put("", ops.root());
    }

    @Override
    public String getDisplayLabel() {
        return displayLabel;
    }

    private static boolean isMutablePath(String safePath) {
        return "vault.json".equals(safePath)
                || (safePath.startsWith("receipts/") && safePath.endsWith(".json"));
    }

    private static String parentDir(String safePath) {
        int idx = safePath.lastIndexOf('/');
        return idx < 0 ? "" : safePath.substring(0, idx);
    }

    private static String leafName(String safePath) {
        int idx = safePath.lastIndexOf('/');
        return idx < 0 ? safePath : safePath.substring(idx + 1);
    }

    private DocumentNodeOps.DocRef resolveExistingDir(String relDir) {
        if (relDir.isEmpty()) {
            return ops.root();
        }
        DocumentNodeOps.DocRef cached = dirRefCache.get(relDir);
        if (cached != null) {
            return cached;
        }
        String parentPath = parentDir(relDir);
        String name = leafName(relDir);
        DocumentNodeOps.DocRef parent = resolveExistingDir(parentPath);
        if (parent == null) {
            return null;
        }
        DocumentNodeOps.DocRef child = listDirCached(parentPath, parent).get(name);
        if (child != null && child.isDirectory()) {
            dirRefCache.put(relDir, child);
            return child;
        }
        return null;
    }

    private DocumentNodeOps.DocRef ensureDir(String relDir) {
        if (relDir.isEmpty()) {
            return ops.root();
        }
        DocumentNodeOps.DocRef cached = dirRefCache.get(relDir);
        if (cached != null) {
            return cached;
        }
        String parentPath = parentDir(relDir);
        String name = leafName(relDir);
        DocumentNodeOps.DocRef parent = ensureDir(parentPath);
        Map<String, DocumentNodeOps.DocRef> children = listDirCached(parentPath, parent);
        DocumentNodeOps.DocRef existing = children.get(name);
        if (existing != null) {
            if (!existing.isDirectory()) {
                throw new WorldChestException("Expected directory but found file: " + relDir);
            }
            dirRefCache.put(relDir, existing);
            return existing;
        }
        DocumentNodeOps.DocRef created = ops.createDir(parent, name);
        children.put(name, created);
        dirRefCache.put(relDir, created);
        dirChildrenCache.put(relDir, new HashMap<>());
        return created;
    }

    private Map<String, DocumentNodeOps.DocRef> listDirCached(
            String relDir, DocumentNodeOps.DocRef dirRef) {
        Map<String, DocumentNodeOps.DocRef> cached = dirChildrenCache.get(relDir);
        if (cached != null) {
            return cached;
        }
        Map<String, DocumentNodeOps.DocRef> fresh = new HashMap<>(ops.listDir(dirRef));
        dirChildrenCache.put(relDir, fresh);
        return fresh;
    }

    private DocumentNodeOps.DocRef ensureChildFile(
            String dirPath, DocumentNodeOps.DocRef dirRef, String name, String mimeType) {
        Map<String, DocumentNodeOps.DocRef> children = listDirCached(dirPath, dirRef);
        DocumentNodeOps.DocRef existing = children.get(name);
        if (existing != null) {
            return existing;
        }
        DocumentNodeOps.DocRef created = ops.createFile(dirRef, mimeType, name);
        children.put(name, created);
        return created;
    }

    private void writeAndVerifyExact(DocumentNodeOps.DocRef fileRef, byte[] data, String label) {
        ops.writeDocTruncate(fileRef, data);
        byte[] readBack = ops.readDoc(fileRef);
        if (!Arrays.equals(data, readBack)) {
            throw new WorldChestException("Read-back verification failed for " + label);
        }
    }

    @Override
    public synchronized boolean exists(String relativeVaultPath) {
        String safe = WorldFileFilter.validateSafeRelativePath(relativeVaultPath);
        String dirPath = parentDir(safe);
        DocumentNodeOps.DocRef dirRef = resolveExistingDir(dirPath);
        if (dirRef == null) {
            return false;
        }
        Map<String, DocumentNodeOps.DocRef> children = listDirCached(dirPath, dirRef);
        String name = leafName(safe);
        if (children.containsKey(name)) {
            return true;
        }
        return isMutablePath(safe)
                && (children.containsKey(name + ".next") || children.containsKey(name + ".bak"));
    }

    @Override
    public synchronized byte[] readBytes(String relativeVaultPath) {
        String safe = WorldFileFilter.validateSafeRelativePath(relativeVaultPath);
        String dirPath = parentDir(safe);
        String name = leafName(safe);
        DocumentNodeOps.DocRef dirRef = resolveExistingDir(dirPath);
        if (dirRef == null) {
            throw new WorldChestException("Missing vault file: " + safe);
        }
        Map<String, DocumentNodeOps.DocRef> children = listDirCached(dirPath, dirRef);
        if (isMutablePath(safe)) {
            return readRecoverable(safe, dirPath, dirRef, children, name);
        }
        DocumentNodeOps.DocRef ref = children.get(name);
        if (ref == null) {
            throw new WorldChestException("Missing vault file: " + safe);
        }
        return ops.readDoc(ref);
    }

    @Override
    public synchronized byte[] readBytesBounded(String relativeVaultPath, long maxBytes) {
        String safe = WorldFileFilter.validateSafeRelativePath(relativeVaultPath);
        if (isMutablePath(safe)) {
            byte[] data = readBytes(safe);
            return data.length > maxBytes ? null : data;
        }
        String dirPath = parentDir(safe);
        DocumentNodeOps.DocRef dirRef = resolveExistingDir(dirPath);
        if (dirRef == null) {
            throw new WorldChestException("Missing vault file: " + safe);
        }
        DocumentNodeOps.DocRef ref = listDirCached(dirPath, dirRef).get(leafName(safe));
        if (ref == null) {
            throw new WorldChestException("Missing vault file: " + safe);
        }
        return ops.readDocBounded(ref, maxBytes);
    }

    private byte[] readRecoverable(
            String safePath,
            String dirPath,
            DocumentNodeOps.DocRef dirRef,
            Map<String, DocumentNodeOps.DocRef> children,
            String name) {
        DocumentNodeOps.DocRef primaryRef = children.get(name);
        DocumentNodeOps.DocRef nextRef = children.get(name + ".next");
        DocumentNodeOps.DocRef bakRef = children.get(name + ".bak");
        if (primaryRef == null && nextRef == null && bakRef == null) {
            throw new WorldChestException("Missing vault file: " + safePath);
        }
        if (primaryRef != null) {
            try {
                byte[] primaryBytes = ops.readDoc(primaryRef);
                if (isValidPrimaryDocument(primaryBytes)) {
                    return primaryBytes;
                }
            } catch (WorldChestException ignored) {
                // Fall through to journal recovery.
            }
        }
        JournalEntry nextEntry = tryReadJournal(nextRef);
        JournalEntry bakEntry = tryReadJournal(bakRef);
        JournalEntry chosen = chooseNewest(nextEntry, bakEntry);
        if (chosen == null) {
            throw new WorldChestException(
                    "Corrupt vault document with no valid .next or .bak recovery copy: " + safePath);
        }
        DocumentNodeOps.DocRef repairedRef = ensureChildFile(dirPath, dirRef, name, MIME_JSON);
        byte[] recovered = "vault.json".equals(safePath)
                ? withoutConsent(chosen.payload())
                : chosen.payload();
        writeAndVerifyExact(repairedRef, recovered, safePath);
        return recovered;
    }

    /**
     * Clears consent from a recovered vault.json. A journal cannot show whether consent was
     * withdrawn after it was written, so the parent must consent again.
     */
    private static byte[] withoutConsent(byte[] payload) {
        try {
            JSONObject obj = new JSONObject(new String(payload, StandardCharsets.UTF_8));
            if (obj.isNull("consent")) {
                return payload;
            }
            obj.put("consent", JSONObject.NULL);
            return (obj.toString(2) + "\n").getBytes(StandardCharsets.UTF_8);
        } catch (JSONException exc) {
            throw new WorldChestException("Corrupt recovery copy of vault.json", exc);
        }
    }

    @Override
    public synchronized void writeImmutableBytes(String relativeVaultPath, byte[] data) {
        String safe = WorldFileFilter.validateSafeRelativePath(relativeVaultPath);
        String dirPath = parentDir(safe);
        String name = leafName(safe);
        DocumentNodeOps.DocRef dirRef = ensureDir(dirPath);
        Map<String, DocumentNodeOps.DocRef> children = listDirCached(dirPath, dirRef);
        DocumentNodeOps.DocRef existing = children.get(name);
        if (existing != null) {
            try {
                if (Arrays.equals(ops.readDoc(existing), data)) {
                    return;
                }
            } catch (WorldChestException ignored) {
                // Repair damaged/unreadable existing document in-place via "wt".
            }
            writeAndVerifyExact(existing, data, safe);
            return;
        }
        String mime = safe.endsWith(".json") ? MIME_JSON : MIME_OCTET;
        DocumentNodeOps.DocRef fileRef = ops.createFile(dirRef, mime, name);
        try {
            writeAndVerifyExact(fileRef, data, safe);
            children.put(name, fileRef);
        } catch (RuntimeException exc) {
            ops.deleteDoc(fileRef);
            children.remove(name);
            dirChildrenCache.remove(dirPath);
            throw exc;
        }
    }

    @Override
    public synchronized void writeMutableBytes(String relativeVaultPath, byte[] data) {
        String safe = WorldFileFilter.validateSafeRelativePath(relativeVaultPath);
        if (safe.endsWith(".json") && !isValidPrimaryDocument(data)) {
            throw new WorldChestException("Refusing to commit invalid vault JSON: " + safe);
        }
        String dirPath = parentDir(safe);
        String name = leafName(safe);
        DocumentNodeOps.DocRef dirRef = ensureDir(dirPath);
        Map<String, DocumentNodeOps.DocRef> children = listDirCached(dirPath, dirRef);

        JournalEntry prevNext = tryReadJournal(children.get(name + ".next"));
        JournalEntry prevBak = tryReadJournal(children.get(name + ".bak"));
        long maxPrevSeq = Math.max(
                prevNext != null ? prevNext.sequence() : 0L,
                prevBak != null ? prevBak.sequence() : 0L);
        long newSeq = Math.max(maxPrevSeq, System.currentTimeMillis()) + 1L;

        // (a) Stage and verify complete replacement + SHA-256 in sibling <name>.next.
        byte[] nextEnvelope = encodeJournal(newSeq, data);
        DocumentNodeOps.DocRef nextRef = ensureChildFile(dirPath, dirRef, name + ".next", MIME_OCTET);
        writeAndVerifyExact(nextRef, nextEnvelope, safe + ".next");

        // (b) Preserve last valid primary copy in sibling <name>.bak before truncating primary.
        DocumentNodeOps.DocRef primaryRef = children.get(name);
        if (primaryRef != null) {
            try {
                byte[] existingBytes = ops.readDoc(primaryRef);
                if (isValidPrimaryDocument(existingBytes)) {
                    long bakSeq = Math.max(1L, newSeq - 1L);
                    byte[] bakEnvelope = encodeJournal(bakSeq, existingBytes);
                    DocumentNodeOps.DocRef bakRef =
                            ensureChildFile(dirPath, dirRef, name + ".bak", MIME_OCTET);
                    writeAndVerifyExact(bakRef, bakEnvelope, safe + ".bak");
                }
            } catch (WorldChestException ignored) {
                // Keep existing .bak intact if primary cannot currently be read.
            }
        }

        // (c) Rewrite primary in-place via "wt" and verify read-back byte equality.
        DocumentNodeOps.DocRef targetRef = ensureChildFile(dirPath, dirRef, name, MIME_JSON);
        writeAndVerifyExact(targetRef, data, safe);
    }

    @Override
    public synchronized List<String> listChildren(String relativeDirPath) {
        String safeDir = relativeDirPath == null || relativeDirPath.isEmpty()
                ? ""
                : WorldFileFilter.validateSafeRelativePath(relativeDirPath);
        DocumentNodeOps.DocRef dirRef = resolveExistingDir(safeDir);
        if (dirRef == null) {
            return List.of();
        }
        java.util.Set<String> names = new java.util.TreeSet<>();
        boolean receiptsDir = "receipts".equals(safeDir);
        Map<String, DocumentNodeOps.DocRef> listing = listDirCached(safeDir, dirRef);
        for (String name : listing.keySet()) {
            if (name.endsWith(".next") || name.endsWith(".bak")) {
                // Surface journal-only receipts by their logical name so read-time recovery runs,
                // but only when this journal is actually recoverable.
                String logical = name.substring(0, name.lastIndexOf('.'));
                if (receiptsDir && logical.endsWith(".json")
                        && tryReadJournal(listing.get(name)) != null) {
                    names.add(logical);
                }
                continue;
            }
            names.add(name);
        }
        return new ArrayList<>(names);
    }

    private static boolean isValidPrimaryDocument(byte[] bytes) {
        if (bytes == null || bytes.length == 0) {
            return false;
        }
        try {
            JSONObject obj = new JSONObject(new String(bytes, StandardCharsets.UTF_8));
            return obj.optInt("schema_version", -1) == 1;
        } catch (JSONException ignored) {
            return false;
        }
    }

    private static JournalEntry chooseNewest(JournalEntry a, JournalEntry b) {
        if (a == null) {
            return b;
        }
        if (b == null) {
            return a;
        }
        return a.sequence() >= b.sequence() ? a : b;
    }

    private static byte[] encodeJournal(long seq, byte[] payload) {
        String header = sha256Hex(payload) + " " + seq + "\n";
        byte[] headerBytes = header.getBytes(StandardCharsets.UTF_8);
        byte[] combined = new byte[headerBytes.length + payload.length];
        System.arraycopy(headerBytes, 0, combined, 0, headerBytes.length);
        System.arraycopy(payload, 0, combined, headerBytes.length, payload.length);
        return combined;
    }

    private JournalEntry tryReadJournal(DocumentNodeOps.DocRef ref) {
        if (ref == null) {
            return null;
        }
        try {
            byte[] raw = ops.readDoc(ref);
            int nl = -1;
            for (int i = 0; i < raw.length; i++) {
                if (raw[i] == '\n') {
                    nl = i;
                    break;
                }
            }
            if (nl <= 0 || nl >= raw.length - 1) {
                return null;
            }
            String header = new String(raw, 0, nl, StandardCharsets.UTF_8).trim();
            String[] parts = header.split(" ");
            if (parts.length != 2 || parts[0].length() != 64) {
                return null;
            }
            long seq = Long.parseLong(parts[1]);
            byte[] payload = Arrays.copyOfRange(raw, nl + 1, raw.length);
            if (!sha256Hex(payload).equals(parts[0]) || !isValidPrimaryDocument(payload)) {
                return null;
            }
            return new JournalEntry(seq, payload);
        } catch (RuntimeException ignored) {
            return null;
        }
    }

    private static String sha256Hex(byte[] data) {
        try {
            MessageDigest md = MessageDigest.getInstance("SHA-256");
            byte[] digest = md.digest(data);
            StringBuilder sb = new StringBuilder(64);
            for (byte b : digest) {
                sb.append(String.format("%02x", b & 0xFF));
            }
            return sb.toString();
        } catch (NoSuchAlgorithmException exc) {
            throw new IllegalStateException("SHA-256 unavailable", exc);
        }
    }
}
