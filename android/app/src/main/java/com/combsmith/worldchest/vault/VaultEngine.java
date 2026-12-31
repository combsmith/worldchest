package com.combsmith.worldchest.vault;

import com.combsmith.worldchest.domain.BedrockNbtParser;
import com.combsmith.worldchest.domain.BedrockVersion;
import com.combsmith.worldchest.domain.BrandCompliance;
import com.combsmith.worldchest.domain.ConsentRequiredException;
import com.combsmith.worldchest.domain.GameMode;
import com.combsmith.worldchest.domain.IntegrityMismatchException;
import com.combsmith.worldchest.domain.SnapshotNotFoundException;
import com.combsmith.worldchest.domain.UnsafeArchiveException;
import com.combsmith.worldchest.domain.WorldChestException;
import com.combsmith.worldchest.domain.WorldFileFilter;
import com.combsmith.worldchest.domain.WorldMetadata;
import com.combsmith.worldchest.domain.WorldPreview;

import org.apache.commons.compress.archivers.tar.TarArchiveEntry;
import org.apache.commons.compress.archivers.tar.TarArchiveOutputStream;
import org.apache.commons.compress.compressors.gzip.GzipCompressorOutputStream;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.security.SecureRandom;
import java.time.Instant;
import java.time.ZoneOffset;
import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.TreeMap;
import java.util.TreeSet;
import java.util.regex.Pattern;
import java.util.zip.ZipEntry;
import java.util.zip.ZipOutputStream;

/**
 * Pure Java v1 VaultEngine byte-compatible with Python WorldChest v0.2.0.
 */
public final class VaultEngine {
    public static final int SCHEMA_VERSION = 1;
    public static final String POLICY_VERSION = "1.0";
    private static final int MAX_LABEL_LEN = 200;
    private static final int MAX_NOTE_LEN = 500;
    private static final Pattern SHA256_RE = Pattern.compile("^[0-9a-f]{64}$");
    private static final Pattern MD5_HEX_RE = Pattern.compile("^[0-9a-f]{32}$");
    private static final Set<String> SOURCE_KINDS = Set.of("folder", "adb", "mcworld");
    private static final Set<String> TARGET_KINDS = Set.of("folder", "adb");
    private static final Pattern SHARD_RE = Pattern.compile("^[0-9a-f]{2}$");
    private static final Pattern ID_RE = Pattern.compile("^[A-Za-z0-9][A-Za-z0-9._-]{2,80}$");
    private static final DateTimeFormatter ID_TS =
            DateTimeFormatter.ofPattern("yyyyMMdd'T'HHmmssSSSSSS'Z'").withZone(ZoneOffset.UTC);
    private static final long DETERMINISTIC_ZIP_EPOCH_MS = 315_532_800_000L;
    private static final SecureRandom RNG = new SecureRandom();

    private final StorageTarget storage;

    public record ConsentRecord(
            boolean guardianConfirmedAdult,
            String guardianLabel,
            String consentedAt,
            String policyVersion) {
    }

    public record SnapshotFileEntry(
            String relativePath,
            String contentHash,
            String md5Digest,
            long sizeBytes,
            boolean isImmutableLdb) {
    }

    public record SnapshotManifest(
            String snapshotId,
            String createdAt,
            String sourceKind,
            String sourceLabel,
            BedrockVersion sourceGameVersion,
            String note,
            List<WorldMetadata> worlds,
            List<SnapshotFileEntry> files,
            long totalBytes,
            long newlyStoredBytes,
            long deduplicatedBytes) {
    }

    /** Readable snapshots newest-first, plus unreadable snapshot IDs mapped to their error. */
    public record SnapshotListing(List<SnapshotManifest> snapshots, Map<String, String> unreadable) {
    }

    public record RestoreReceipt(
            String receiptId,
            String restoredAt,
            String snapshotId,
            String targetKind,
            String targetLabel,
            BedrockVersion targetGameVersion,
            List<String> worldIds,
            String stagedBackupPath,
            List<String> verifiedWorldIds) {
    }

    public record VerifyReport(
            boolean ok,
            int snapshotCount,
            int verifiedSnapshots,
            Map<String, List<String>> snapshotErrors,
            int receiptCount,
            Map<String, String> receiptErrors,
            int blobCount,
            List<String> orphanedBlobs,
            List<String> corruptBlobs,
            List<String> misplacedBlobs) {
    }

    public VaultEngine(StorageTarget storage) {
        this.storage = storage;
    }

    public StorageTarget storage() {
        return storage;
    }

    private JSONObject readOrCreateVaultJson() {
        if (storage.exists("vault.json")) {
            JSONObject obj = parseJson(storage.readBytes("vault.json"), "vault.json");
            if (obj.optInt("schema_version", -1) != SCHEMA_VERSION) {
                throw new WorldChestException("Unsupported vault schema_version in vault.json");
            }
            return obj;
        }
        JSONObject created = new JSONObject();
        try {
            created.put("schema_version", SCHEMA_VERSION);
            created.put("brand", BrandCompliance.BRAND_NAME);
            created.put("publisher", BrandCompliance.PUBLISHER_NAME);
            created.put("support_email", BrandCompliance.SUPPORT_EMAIL);
            created.put("disclaimer", BrandCompliance.OFFICIAL_DISCLAIMER);
            created.put("created_at", Instant.now().toString());
            created.put("consent", JSONObject.NULL);
        } catch (JSONException exc) {
            throw new IllegalStateException(exc);
        }
        storage.writeMutableBytes("vault.json", toPrettyJsonBytes(created));
        return created;
    }

    public ConsentRecord getConsent() {
        storage.invalidateCache();
        if (!storage.exists("vault.json")) {
            return null;
        }
        JSONObject meta = parseJson(storage.readBytes("vault.json"), "vault.json");
        if (meta.isNull("consent")) {
            return null;
        }
        JSONObject raw = meta.optJSONObject("consent");
        if (raw == null) {
            throw new WorldChestException("Corrupt consent record in vault.json");
        }
        return new ConsentRecord(
                raw.optBoolean("guardian_confirmed_adult", false),
                raw.optString("guardian_label", ""),
                raw.optString("consented_at", ""),
                raw.optString("policy_version", POLICY_VERSION));
    }

    public boolean isConsentActive() {
        ConsentRecord record = getConsent();
        return record != null && record.guardianConfirmedAdult() && !record.guardianLabel().trim().isEmpty();
    }

    public ConsentRecord requireConsent() {
        ConsentRecord record = getConsent();
        if (record == null || !record.guardianConfirmedAdult() || record.guardianLabel().trim().isEmpty()) {
            throw new ConsentRequiredException(
                    "Adult parent or guardian consent is required before accessing Minecraft world data.");
        }
        return record;
    }

    public ConsentRecord recordConsent(
            boolean confirmedAdult, boolean acknowledgedLocalCustody, String guardianLabel) {
        if (!confirmedAdult || !acknowledgedLocalCustody) {
            throw new ConsentRequiredException(
                    "Parent consent requires both the 18+ parent/guardian checkbox and local-only custody checkbox.");
        }
        String label = guardianLabel == null ? "" : guardianLabel.trim();
        if (label.isEmpty()) {
            throw new ConsentRequiredException(
                    "A non-empty parent or guardian label is required to record consent.");
        }
        storage.invalidateCache();
        JSONObject meta = readOrCreateVaultJson();
        ConsentRecord record = new ConsentRecord(true, label, Instant.now().toString(), POLICY_VERSION);
        try {
            JSONObject c = new JSONObject();
            c.put("guardian_confirmed_adult", true);
            c.put("guardian_label", record.guardianLabel());
            c.put("consented_at", record.consentedAt());
            c.put("policy_version", record.policyVersion());
            meta.put("consent", c);
        } catch (JSONException exc) {
            throw new IllegalStateException(exc);
        }
        storage.writeMutableBytes("vault.json", toPrettyJsonBytes(meta));
        return record;
    }

    public SnapshotManifest createSnapshot(
            Map<String, byte[]> files,
            String sourceKind,
            String sourceLabel,
            BedrockVersion sourceGameVersion,
            String note,
            boolean includeMedia) {
        requireConsent();
        readOrCreateVaultJson();

        String safeLabel = truncate(sourceLabel == null ? "android" : sourceLabel, MAX_LABEL_LEN);
        String safeNote = truncate(note == null ? "" : note, MAX_NOTE_LEN);
        Map<String, Map<String, byte[]>> worldInner = new TreeMap<>();
        Map<String, byte[]> keptAll = new TreeMap<>();

        for (Map.Entry<String, byte[]> entry : files.entrySet()) {
            String safePath = WorldFileFilter.canonicalizeWorldPrefix(WorldFileFilter.validateSafeRelativePath(entry.getKey()));
            WorldFileFilter.FilterDecision decision =
                    WorldFileFilter.classifyComMojangPath(safePath, includeMedia);
            if (!decision.included()) {
                continue;
            }
            if (keptAll.put(safePath, entry.getValue()) != null) {
                throw new UnsafeArchiveException("Colliding normalized path: " + safePath);
            }
            String[] parts = safePath.split("/", 3);
            if (parts.length >= 3 && "minecraftWorlds".equals(parts[0])) {
                worldInner.computeIfAbsent(parts[1], k -> new TreeMap<>()).put(parts[2], entry.getValue());
            }
        }

        List<WorldMetadata> worlds = new ArrayList<>();
        for (Map.Entry<String, Map<String, byte[]>> entry : worldInner.entrySet()) {
            if (entry.getValue().containsKey("level.dat")) {
                worlds.add(BedrockNbtParser.extractWorldMetadata(entry.getKey(), entry.getValue()));
            }
        }
        if (worlds.isEmpty()) {
            throw new WorldChestException("No valid Minecraft worlds (missing level.dat) found to snapshot.");
        }

        Set<String> validWorldIds = new HashSet<>();
        for (WorldMetadata w : worlds) {
            validWorldIds.add(w.worldId());
        }

        List<SnapshotFileEntry> manifestEntries = new ArrayList<>();
        long newlyStored = 0L;
        long deduplicated = 0L;
        for (Map.Entry<String, byte[]> entry : keptAll.entrySet()) {
            String relPath = entry.getKey();
            String[] parts = relPath.split("/", 3);
            if (parts.length >= 3
                    && "minecraftworlds".equals(parts[0].toLowerCase(Locale.ROOT))
                    && !validWorldIds.contains(parts[1])) {
                continue;
            }
            byte[] payload = entry.getValue();
            BlobStoreResult stored = storeBlob(payload);
            if (stored.isNew()) {
                newlyStored += payload.length;
            } else {
                deduplicated += payload.length;
            }
            String lowered = relPath.toLowerCase(Locale.ROOT);
            boolean isLdb = lowered.endsWith(".ldb") && lowered.contains("/db/");
            manifestEntries.add(new SnapshotFileEntry(
                    relPath, stored.sha256(), stored.rfc1321(), payload.length, isLdb));
        }

        return writeManifest(sourceKind, safeLabel, sourceGameVersion, safeNote, worlds,
                manifestEntries, newlyStored, deduplicated);
    }

    private record BlobStoreResult(String sha256, String rfc1321, boolean isNew) {
    }

    /** Stores a blob, counting it as deduplicated only if the existing copy is intact. */
    private BlobStoreResult storeBlob(byte[] payload) {
        String sha256 = digestHex("SHA-256", payload);
        String rfc1321 = Rfc1321Checksum.computeHex(payload);
        String blobPath = "blobs/" + sha256.substring(0, 2) + "/" + sha256;
        if (storage.exists(blobPath) && isBlobIntact(blobPath, sha256, payload.length)) {
            return new BlobStoreResult(sha256, rfc1321, false);
        }
        storage.writeImmutableBytes(blobPath, payload);
        return new BlobStoreResult(sha256, rfc1321, true);
    }

    private boolean isBlobIntact(String blobPath, String sha256, long expectedSize) {
        try {
            byte[] existing = storage.readBytes(blobPath);
            return existing.length == expectedSize && digestHex("SHA-256", existing).equals(sha256);
        } catch (WorldChestException exc) {
            return false;
        }
    }

    private SnapshotManifest writeManifest(
            String sourceKind,
            String safeLabel,
            BedrockVersion sourceGameVersion,
            String safeNote,
            List<WorldMetadata> worlds,
            List<SnapshotFileEntry> manifestEntries,
            long newlyStored,
            long deduplicated) {
        if (!SOURCE_KINDS.contains(sourceKind)) {
            throw new IllegalArgumentException("Invalid source_kind: " + sourceKind);
        }
        String snapshotId = generateUniqueId("snap", "snapshots");
        SnapshotManifest manifest = new SnapshotManifest(
                snapshotId,
                Instant.now().toString(),
                sourceKind,
                safeLabel,
                sourceGameVersion,
                safeNote,
                worlds,
                manifestEntries,
                newlyStored + deduplicated,
                newlyStored,
                deduplicated);
        storage.writeImmutableBytes(
                "snapshots/" + snapshotId + ".json", toPrettyJsonBytes(snapshotToJson(manifest)));
        return manifest;
    }

    /**
     * Creates a snapshot by streaming staged files from disk one at a time, reading only
     * level.dat / levelname.txt into memory for world metadata.
     */
    public SnapshotManifest createSnapshotFromDirectory(
            File stagedRoot,
            List<String> relativePaths,
            String sourceKind,
            String sourceLabel,
            BedrockVersion sourceGameVersion,
            String note,
            boolean includeMedia) {
        requireConsent();
        readOrCreateVaultJson();
        Path rootPath = stagedRoot.toPath().toAbsolutePath().normalize();
        String safeLabel = truncate(sourceLabel == null ? "android" : sourceLabel, MAX_LABEL_LEN);
        String safeNote = truncate(note == null ? "" : note, MAX_NOTE_LEN);

        Map<String, Path> kept = new TreeMap<>();
        Map<String, Map<String, Path>> worldInner = new TreeMap<>();
        for (String raw : relativePaths) {
            String validatedRaw = WorldFileFilter.validateSafeRelativePath(raw);
            String safePath = WorldFileFilter.canonicalizeWorldPrefix(validatedRaw);
            if (!WorldFileFilter.classifyComMojangPath(safePath, includeMedia).included()) {
                continue;
            }
            Path p = rootPath.resolve(validatedRaw).normalize();
            if (!p.startsWith(rootPath) || !Files.isRegularFile(p) || Files.isSymbolicLink(p)) {
                throw new UnsafeArchiveException("Invalid staged file: " + safePath);
            }
            try {
                // Real-path check rejects symlinked parent directories escaping the staging root.
                if (!p.toRealPath().startsWith(rootPath.toRealPath())) {
                    throw new UnsafeArchiveException("Staged file escapes staging root: " + safePath);
                }
            } catch (java.io.IOException exc) {
                throw new UnsafeArchiveException("Cannot resolve staged file: " + safePath, exc);
            }
            if (kept.put(safePath, p) != null) {
                throw new UnsafeArchiveException("Colliding normalized path: " + safePath);
            }
            String[] parts = safePath.split("/", 3);
            if (parts.length >= 3 && "minecraftWorlds".equals(parts[0])) {
                worldInner.computeIfAbsent(parts[1], k -> new TreeMap<>()).put(parts[2], p);
            }
        }

        List<WorldMetadata> worlds = new ArrayList<>();
        for (Map.Entry<String, Map<String, Path>> entry : worldInner.entrySet()) {
            Map<String, Path> inner = entry.getValue();
            if (!inner.containsKey("level.dat")) {
                continue;
            }
            Map<String, byte[]> metaFiles = new TreeMap<>();
            long total = 0L;
            int ldb = 0;
            try {
                for (Map.Entry<String, Path> f : inner.entrySet()) {
                    total += Files.size(f.getValue());
                    if (f.getKey().toLowerCase(Locale.ROOT).endsWith(".ldb")) {
                        ldb++;
                    }
                    if ("level.dat".equals(f.getKey()) || "levelname.txt".equals(f.getKey())) {
                        metaFiles.put(f.getKey(), Files.readAllBytes(f.getValue()));
                    }
                }
            } catch (IOException exc) {
                throw new WorldChestException("Failed reading staged world " + entry.getKey(), exc);
            }
            WorldMetadata base = BedrockNbtParser.extractWorldMetadata(entry.getKey(), metaFiles);
            worlds.add(new WorldMetadata(
                    base.worldId(), base.levelName(), base.minCompatibleVersion(),
                    base.lastOpenedVersion(), base.lastPlayedEpoch(), base.gameMode(),
                    total, inner.size(), ldb, base.isDefaultMyWorld(), base.hasExperimentalFlags()));
        }
        if (worlds.isEmpty()) {
            throw new WorldChestException("No valid Minecraft worlds (missing level.dat) found to snapshot.");
        }
        Set<String> validWorldIds = new HashSet<>();
        for (WorldMetadata w : worlds) {
            validWorldIds.add(w.worldId());
        }

        List<SnapshotFileEntry> manifestEntries = new ArrayList<>();
        long newlyStored = 0L;
        long deduplicated = 0L;
        for (Map.Entry<String, Path> entry : kept.entrySet()) {
            String relPath = entry.getKey();
            String[] parts = relPath.split("/", 3);
            if (parts.length >= 3 && "minecraftWorlds".equals(parts[0]) && !validWorldIds.contains(parts[1])) {
                continue;
            }
            byte[] payload;
            try {
                payload = Files.readAllBytes(entry.getValue());
            } catch (IOException exc) {
                throw new WorldChestException("Failed reading staged file " + relPath, exc);
            }
            BlobStoreResult stored = storeBlob(payload);
            if (stored.isNew()) {
                newlyStored += payload.length;
            } else {
                deduplicated += payload.length;
            }
            String lowered = relPath.toLowerCase(Locale.ROOT);
            boolean isLdb = lowered.endsWith(".ldb") && lowered.contains("/db/");
            manifestEntries.add(new SnapshotFileEntry(
                    relPath, stored.sha256(), stored.rfc1321(), payload.length, isLdb));
        }
        return writeManifest(sourceKind, safeLabel, sourceGameVersion, safeNote, worlds,
                manifestEntries, newlyStored, deduplicated);
    }

    private static Instant parseInstantOrMin(String ts) {
        try {
            return Instant.parse(ts);
        } catch (RuntimeException exc) {
            return Instant.MIN;
        }
    }

    /** Returns all snapshots newest-first, or fails when any manifest is unreadable. */
    public List<SnapshotManifest> listSnapshots() {
        SnapshotListing listing = scanSnapshots();
        if (!listing.unreadable().isEmpty()) {
            Map.Entry<String, String> first = listing.unreadable().entrySet().iterator().next();
            throw new WorldChestException(
                    "Unreadable snapshot " + first.getKey() + ": " + first.getValue());
        }
        return listing.snapshots();
    }

    /**
     * Returns readable snapshots newest-first together with every unreadable one, so callers can
     * offer an older backup without hiding that a newer one was skipped.
     */
    public SnapshotListing scanSnapshots() {
        requireConsent();
        List<SnapshotManifest> list = new ArrayList<>();
        Map<String, String> unreadable = new TreeMap<>();
        for (String name : storage.listChildren("snapshots")) {
            if (!name.startsWith(".") && name.endsWith(".json")) {
                try {
                    list.add(readSnapshotFile(name));
                } catch (WorldChestException exc) {
                    unreadable.put(name.substring(0, name.length() - 5), exc.getMessage());
                }
            }
        }
        list.sort(Comparator.comparing((SnapshotManifest m) -> parseInstantOrMin(m.createdAt()))
                .thenComparing(SnapshotManifest::snapshotId)
                .reversed());
        return new SnapshotListing(list, unreadable);
    }

    public SnapshotManifest getSnapshot(String snapshotId) {
        requireConsent();
        String safeId = validateId(snapshotId, "snapshot_id");
        String path = "snapshots/" + safeId + ".json";
        if (!storage.exists(path)) {
            throw new SnapshotNotFoundException("Snapshot not found: " + safeId);
        }
        return readSnapshotFile(safeId + ".json");
    }

    public Map<String, byte[]> materializeSnapshot(String snapshotId) {
        requireConsent();
        SnapshotManifest manifest = getSnapshot(snapshotId);
        Map<String, byte[]> out = new LinkedHashMap<>();
        for (SnapshotFileEntry entry : manifest.files()) {
            String safePath = WorldFileFilter.validateSafeRelativePath(entry.relativePath());
            if (out.containsKey(safePath)) {
                throw new UnsafeArchiveException("Colliding normalized path in snapshot: " + safePath);
            }
            out.put(safePath, readVerifiedBlob(entry));
        }
        return out;
    }

    private byte[] readVerifiedBlob(SnapshotFileEntry entry) {
        if (!SHA256_RE.matcher(entry.contentHash()).matches()) {
            throw new IntegrityMismatchException("Invalid SHA-256 for " + entry.relativePath());
        }
        String blobPath = "blobs/" + entry.contentHash().substring(0, 2) + "/" + entry.contentHash();
        if (!storage.exists(blobPath)) {
            throw new IntegrityMismatchException(
                    "Missing blob for " + entry.relativePath() + ": " + entry.contentHash());
        }
        byte[] data = storage.readBytes(blobPath);
        if (data.length != entry.sizeBytes()
                || !digestHex("SHA-256", data).equals(entry.contentHash())
                || !Rfc1321Checksum.computeHex(data).equals(entry.md5Digest())) {
            throw new IntegrityMismatchException("Corrupt blob for " + entry.relativePath());
        }
        return data;
    }

    /**
     * Streams a verified restore tar.gz for the snapshot to outTarGzFile one blob at a time.
     * Returns the set of world IDs included in the archive.
     */
    public Set<String> streamSnapshotToRestoreTarGz(String snapshotId, File outTarGzFile) {
        requireConsent();
        SnapshotManifest manifest = getSnapshot(snapshotId);
        Map<String, SnapshotFileEntry> validated = new TreeMap<>();
        Set<String> worldIds = new TreeSet<>();
        Set<String> worldsWithLevel = new HashSet<>();
        for (SnapshotFileEntry entry : manifest.files()) {
            String safeRel = WorldFileFilter.canonicalizeWorldPrefix(
                    WorldFileFilter.validateSafeRelativePath(entry.relativePath()));
            String[] parts = safeRel.split("/");
            if ("minecraftWorlds".equals(parts[0]) && parts.length < 3) {
                throw new UnsafeArchiveException("Invalid world file path: " + safeRel);
            }
            if (!WorldFileFilter.classifyComMojangPath(safeRel, true).included()) {
                throw new UnsafeArchiveException("Disallowed restore path: " + safeRel);
            }
            if (validated.put(safeRel, entry) != null) {
                throw new UnsafeArchiveException("Duplicate normalized restore path: " + safeRel);
            }
            if ("minecraftWorlds".equals(parts[0])) {
                worldIds.add(parts[1]);
                if (parts.length == 3 && "level.dat".equals(parts[2])) {
                    worldsWithLevel.add(parts[1]);
                }
            }
        }
        if (worldIds.isEmpty()) {
            throw new WorldChestException("Snapshot contains no minecraftWorlds entries");
        }
        for (String wid : worldIds) {
            if (!worldsWithLevel.contains(wid)) {
                throw new WorldChestException("Snapshot missing level.dat for world: " + wid);
            }
        }
        checkPrefixCollisions(validated.keySet());
        File parent = outTarGzFile.getParentFile();
        if (parent != null && !parent.exists() && !parent.mkdirs()) {
            throw new WorldChestException("Failed creating restore staging dir: " + parent);
        }
        try (FileOutputStream fos = new FileOutputStream(outTarGzFile);
             GzipCompressorOutputStream gz = new GzipCompressorOutputStream(fos);
             TarArchiveOutputStream tos = new TarArchiveOutputStream(gz)) {
            tos.setLongFileMode(TarArchiveOutputStream.LONGFILE_POSIX);
            for (Map.Entry<String, SnapshotFileEntry> e : validated.entrySet()) {
                byte[] data = readVerifiedBlob(e.getValue());
                TarArchiveEntry te = new TarArchiveEntry("./" + e.getKey());
                te.setMode(0664);
                te.setSize(data.length);
                tos.putArchiveEntry(te);
                tos.write(data);
                tos.closeArchiveEntry();
            }
            tos.finish();
        } catch (IOException exc) {
            throw new WorldChestException("Failed building restore archive", exc);
        }
        return Collections.unmodifiableSet(worldIds);
    }

    private static void checkPrefixCollisions(Set<String> paths) {
        Set<String> dirPrefixes = new HashSet<>();
        for (String rel : paths) {
            String[] parts = rel.split("/");
            StringBuilder prefix = new StringBuilder();
            for (int i = 0; i < parts.length - 1; i++) {
                if (i > 0) {
                    prefix.append('/');
                }
                prefix.append(parts[i]);
                String p = prefix.toString();
                if (paths.contains(p)) {
                    throw new UnsafeArchiveException("Archive path collision: " + p + " vs " + rel);
                }
                dirPrefixes.add(p);
            }
        }
        for (String file : paths) {
            if (dirPrefixes.contains(file)) {
                throw new UnsafeArchiveException("Archive path collision involving " + file);
            }
        }
    }

    public RestoreReceipt recordRestoreReceipt(
            String snapshotId,
            String targetKind,
            String targetLabel,
            BedrockVersion targetGameVersion,
            List<String> worldIds,
            String stagedBackupPath) {
        return recordRestoreReceipt(
                null, snapshotId, targetKind, targetLabel, targetGameVersion, worldIds, stagedBackupPath);
    }

    /** Chooses a receipt ID before a restore starts, so a retry can find its own receipt. */
    public String newRestoreReceiptId() {
        requireConsent();
        return generateUniqueId("rcpt", "receipts");
    }

    /**
     * Records a restore's receipt under {@code receiptId}, or under a new ID when it is null or
     * empty. An already readable receipt with that ID is returned unchanged, so recovering a
     * restore never writes a second receipt. A receipt that exists but cannot be read is replaced.
     */
    public RestoreReceipt recordRestoreReceipt(
            String receiptId,
            String snapshotId,
            String targetKind,
            String targetLabel,
            BedrockVersion targetGameVersion,
            List<String> worldIds,
            String stagedBackupPath) {
        requireConsent();
        if (!TARGET_KINDS.contains(targetKind)) {
            throw new IllegalArgumentException("Invalid target_kind: " + targetKind);
        }
        if (receiptId == null || receiptId.isEmpty()) {
            receiptId = generateUniqueId("rcpt", "receipts");
        } else {
            validateId(receiptId, "receipt_id");
            if (storage.exists("receipts/" + receiptId + ".json")) {
                try {
                    return readReceiptFile(receiptId + ".json");
                } catch (RuntimeException unreadable) {
                    // Falls through: an unreadable receipt under this restore's own ID is rewritten.
                }
            }
        }
        RestoreReceipt receipt = new RestoreReceipt(
                receiptId,
                Instant.now().toString(),
                snapshotId,
                targetKind,
                truncate(targetLabel == null ? "android" : targetLabel, MAX_LABEL_LEN),
                targetGameVersion,
                List.copyOf(worldIds),
                stagedBackupPath,
                List.of());
        storage.writeMutableBytes(
                "receipts/" + receiptId + ".json", toPrettyJsonBytes(receiptToJson(receipt)));
        return receipt;
    }

    public List<RestoreReceipt> listRestoreReceipts() {
        requireConsent();
        List<RestoreReceipt> list = new ArrayList<>();
        for (String name : storage.listChildren("receipts")) {
            if (!name.startsWith(".") && name.endsWith(".json")) {
                list.add(readReceiptFile(name));
            }
        }
        list.sort(Comparator.comparing((RestoreReceipt r) -> parseInstantOrMin(r.restoredAt()))
                .thenComparing(RestoreReceipt::receiptId)
                .reversed());
        return list;
    }

    public RestoreReceipt confirmWorldsLoaded(String receiptId, List<String> verifiedWorldIds) {
        requireConsent();
        String safeId = validateId(receiptId, "receipt_id");
        if (verifiedWorldIds == null || verifiedWorldIds.isEmpty()) {
            throw new IllegalArgumentException("At least one worldId is required to confirm load");
        }
        RestoreReceipt existing = readReceiptFile(safeId + ".json");
        Set<String> allowed = new HashSet<>(existing.worldIds());
        for (String wid : verifiedWorldIds) {
            if (!allowed.contains(wid)) {
                throw new WorldChestException("Unknown world ID for receipt " + safeId + ": " + wid);
            }
        }
        Set<String> merged = new HashSet<>(existing.verifiedWorldIds());
        merged.addAll(verifiedWorldIds);
        List<String> sortedMerged = new ArrayList<>(merged);
        Collections.sort(sortedMerged);
        RestoreReceipt updated = new RestoreReceipt(
                existing.receiptId(),
                existing.restoredAt(),
                existing.snapshotId(),
                existing.targetKind(),
                existing.targetLabel(),
                existing.targetGameVersion(),
                existing.worldIds(),
                existing.stagedBackupPath(),
                sortedMerged);
        storage.writeMutableBytes(
                "receipts/" + safeId + ".json", toPrettyJsonBytes(receiptToJson(updated)));
        return updated;
    }

    public VerifyReport verifyAll() {
        requireConsent();
        Map<String, List<String>> snapErrors = new TreeMap<>();
        Map<String, String> rcptErrors = new TreeMap<>();
        Map<String, String> blobCheckCache = new HashMap<>();
        Set<String> referenced = new HashSet<>();
        int snapCount = 0;
        int verifiedSnaps = 0;
        for (String name : storage.listChildren("snapshots")) {
            if (name.startsWith(".") || !name.endsWith(".json")) {
                continue;
            }
            snapCount++;
            String key = name.substring(0, name.length() - 5);
            try {
                SnapshotManifest manifest = readSnapshotFile(name);
                List<String> errors = verifySnapshotEntries(manifest, referenced, blobCheckCache);
                if (errors.isEmpty()) {
                    verifiedSnaps++;
                } else {
                    snapErrors.put(manifest.snapshotId(), errors);
                }
            } catch (WorldChestException exc) {
                snapErrors.put(key, List.of(exc.getMessage()));
            }
        }
        int rcptCount = 0;
        for (String name : storage.listChildren("receipts")) {
            if (name.startsWith(".") || !name.endsWith(".json")) {
                continue;
            }
            rcptCount++;
            String key = name.substring(0, name.length() - 5);
            try {
                readReceiptFile(name);
            } catch (WorldChestException exc) {
                rcptErrors.put(key, exc.getMessage());
            }
        }
        int blobCount = 0;
        List<String> orphaned = new ArrayList<>();
        List<String> corrupt = new ArrayList<>();
        List<String> misplaced = new ArrayList<>();
        for (String shard : storage.listChildren("blobs")) {
            if (shard.startsWith(".")) {
                continue;
            }
            if (!SHARD_RE.matcher(shard).matches()) {
                misplaced.add(shard);
                continue;
            }
            for (String entryName : storage.listChildren("blobs/" + shard)) {
                if (entryName.startsWith(".")) {
                    continue;
                }
                if (!SHA256_RE.matcher(entryName).matches() || !entryName.startsWith(shard)) {
                    misplaced.add(shard + "/" + entryName);
                    continue;
                }
                blobCount++;
                String path = "blobs/" + shard + "/" + entryName;
                if (!blobCheckCache.containsKey(entryName)) {
                    try {
                        byte[] raw = storage.readBytes(path);
                        String actualSha = digestHex("SHA-256", raw);
                        blobCheckCache.put(entryName, actualSha.equals(entryName)
                                ? "OK|" + raw.length + "|" + Rfc1321Checksum.computeHex(raw)
                                : "CORRUPT");
                    } catch (WorldChestException exc) {
                        blobCheckCache.put(entryName, "CORRUPT");
                    }
                }
                if (!blobCheckCache.get(entryName).startsWith("OK")) {
                    corrupt.add(entryName);
                } else if (!referenced.contains(entryName)) {
                    orphaned.add(entryName);
                }
            }
        }
        Collections.sort(orphaned);
        Collections.sort(corrupt);
        Collections.sort(misplaced);
        boolean ok = snapErrors.isEmpty() && rcptErrors.isEmpty() && corrupt.isEmpty() && misplaced.isEmpty();
        return new VerifyReport(
                ok, snapCount, verifiedSnaps, snapErrors, rcptCount, rcptErrors,
                blobCount, orphaned, corrupt, misplaced);
    }

    private List<String> verifySnapshotEntries(
            SnapshotManifest manifest,
            Set<String> referenced,
            Map<String, String> blobCheckCache) {
        List<String> errors = new ArrayList<>();
        for (SnapshotFileEntry entry : manifest.files()) {
            try {
                WorldFileFilter.validateSafeRelativePath(entry.relativePath());
            } catch (WorldChestException exc) {
                errors.add(entry.relativePath() + ": unsafe path (" + exc.getMessage() + ")");
                continue;
            }
            if (!SHA256_RE.matcher(entry.contentHash()).matches()) {
                errors.add(entry.relativePath() + ": invalid SHA-256");
                continue;
            }
            referenced.add(entry.contentHash());
            String path = "blobs/" + entry.contentHash().substring(0, 2) + "/" + entry.contentHash();
            String cached = blobCheckCache.get(entry.contentHash());
            if (cached == null) {
                if (!storage.exists(path)) {
                    cached = "MISSING";
                } else {
                    try {
                        byte[] data = storage.readBytes(path);
                        String sha = digestHex("SHA-256", data);
                        cached = sha.equals(entry.contentHash())
                                ? "OK|" + data.length + "|" + Rfc1321Checksum.computeHex(data)
                                : "CORRUPT";
                    } catch (WorldChestException exc) {
                        cached = "CORRUPT";
                    }
                }
                blobCheckCache.put(entry.contentHash(), cached);
            }
            if ("MISSING".equals(cached)) {
                errors.add(entry.relativePath() + ": missing blob " + entry.contentHash());
                continue;
            }
            String expected = "OK|" + entry.sizeBytes() + "|" + entry.md5Digest();
            if (!expected.equals(cached)) {
                errors.add(entry.relativePath() + ": size/hash mismatch");
            }
        }
        return errors;
    }

    /** The backed-up worlds with their pictures, for choosing one. */
    public List<WorldPreview> previewWorlds(SnapshotManifest manifest) {
        requireConsent();
        Map<String, SnapshotFileEntry> icons = new TreeMap<>();
        for (SnapshotFileEntry entry : manifest.files()) {
            String[] parts = WorldFileFilter.canonicalizeWorldPrefix(
                    WorldFileFilter.validateSafeRelativePath(entry.relativePath())).split("/", 3);
            if (parts.length == 3 && "minecraftWorlds".equals(parts[0])
                    && WorldPreview.ICON_FILE.equals(parts[2])
                    && entry.sizeBytes() <= WorldPreview.MAX_ICON_BYTES) {
                icons.put(parts[1], entry);
            }
        }
        List<WorldPreview> previews = new ArrayList<>();
        long retained = 0L;
        for (WorldMetadata world : manifest.worlds()) {
            SnapshotFileEntry iconEntry = icons.get(world.worldId());
            byte[] icon = null;
            if (iconEntry != null && retained + iconEntry.sizeBytes() <= WorldPreview.MAX_TOTAL_ICON_BYTES) {
                icon = readIcon(iconEntry);
                if (icon != null) {
                    retained += icon.length;
                }
            }
            previews.add(new WorldPreview(world.worldId(), world.levelName(), world.lastPlayedEpoch(),
                    world.totalBytes(), icon));
        }
        return previews;
    }

    /** A damaged picture must not stop the parent choosing a world; export and verify still report it. */
    private byte[] readIcon(SnapshotFileEntry entry) {
        if (entry == null) {
            return null;
        }
        try {
            if (!SHA256_RE.matcher(entry.contentHash()).matches()) {
                return null;
            }
            String blobPath = "blobs/" + entry.contentHash().substring(0, 2) + "/" + entry.contentHash();
            if (!storage.exists(blobPath)) {
                return null;
            }
            // Bound the read to the manifest size so an oversized blob is never buffered.
            byte[] data = storage.readBytesBounded(blobPath, entry.sizeBytes());
            if (data == null
                    || data.length != entry.sizeBytes()
                    || !digestHex("SHA-256", data).equals(entry.contentHash())
                    || !Rfc1321Checksum.computeHex(data).equals(entry.md5Digest())) {
                return null;
            }
            return data;
        } catch (WorldChestException exc) {
            return null;
        }
    }

    public File exportWorldToMcworld(String snapshotId, String worldId, File outputFile) {
        requireConsent();
        SnapshotManifest manifest = getSnapshot(snapshotId);
        String safeId = WorldFileFilter.safeWorldCliArg(worldId).substring(2);
        String prefix = "minecraftWorlds/" + safeId + "/";
        Map<String, SnapshotFileEntry> inner = new TreeMap<>();
        for (SnapshotFileEntry entry : manifest.files()) {
            String safeRel = WorldFileFilter.canonicalizeWorldPrefix(
                    WorldFileFilter.validateSafeRelativePath(entry.relativePath()));
            if (safeRel.startsWith(prefix)) {
                String innerPath = WorldFileFilter.validateSafeRelativePath(safeRel.substring(prefix.length()));
                if (inner.put(innerPath, entry) != null) {
                    throw new UnsafeArchiveException("Duplicate export path: " + innerPath);
                }
            }
        }
        if (inner.isEmpty() || !inner.containsKey("level.dat")) {
            throw new WorldChestException("World '" + safeId + "' missing or lacks level.dat");
        }
        checkPrefixCollisions(inner.keySet());
        File parent = outputFile.getParentFile();
        if (parent != null && !parent.exists() && !parent.mkdirs()) {
            throw new WorldChestException("Failed to create export directory: " + parent);
        }
        try (FileOutputStream fos = new FileOutputStream(outputFile);
             ZipOutputStream zos = new ZipOutputStream(fos)) {
            for (Map.Entry<String, SnapshotFileEntry> entry : inner.entrySet()) {
                byte[] data = readVerifiedBlob(entry.getValue());
                ZipEntry ze = new ZipEntry(entry.getKey());
                ze.setTime(DETERMINISTIC_ZIP_EPOCH_MS);
                zos.putNextEntry(ze);
                zos.write(data);
                zos.closeEntry();
            }
        } catch (IOException exc) {
            throw new WorldChestException("Failed to export .mcworld archive", exc);
        }
        return outputFile;
    }

    private SnapshotManifest readSnapshotFile(String filename) {
        JSONObject obj = parseJson(storage.readBytes("snapshots/" + filename), filename);
        if (obj.optInt("schema_version", -1) != SCHEMA_VERSION) {
            throw new WorldChestException("Unsupported schema_version in " + filename);
        }
        String stem = filename.substring(0, filename.length() - 5);
        try {
            String snapId = obj.getString("snapshot_id");
            if (!snapId.equals(stem)) {
                throw new WorldChestException("snapshot_id mismatch in " + filename);
            }
            List<WorldMetadata> worlds = new ArrayList<>();
            JSONArray wArr = obj.getJSONArray("worlds");
            for (int i = 0; i < wArr.length(); i++) {
                JSONObject w = wArr.getJSONObject(i);
                worlds.add(new WorldMetadata(
                        w.getString("world_id"),
                        w.getString("level_name"),
                        parseOptionalVersion(w, "min_compatible_version"),
                        parseOptionalVersion(w, "last_opened_version"),
                        w.isNull("last_played_epoch") ? null : w.getLong("last_played_epoch"),
                        GameMode.fromInt(w.getInt("game_mode")),
                        w.getLong("total_bytes"),
                        w.getInt("file_count"),
                        w.getInt("ldb_file_count"),
                        w.getBoolean("is_default_my_world"),
                        w.getBoolean("has_experimental_flags")));
            }
            List<SnapshotFileEntry> entries = new ArrayList<>();
            JSONArray fArr = obj.getJSONArray("files");
            for (int i = 0; i < fArr.length(); i++) {
                JSONObject f = fArr.getJSONObject(i);
                String hash = f.getString("content_hash");
                String rfc = f.getString("md5_digest");
                long size = f.getLong("size_bytes");
                if (!SHA256_RE.matcher(hash).matches() || !MD5_HEX_RE.matcher(rfc).matches() || size < 0) {
                    throw new WorldChestException("Invalid file entry in " + filename);
                }
                entries.add(new SnapshotFileEntry(
                        f.getString("relative_path"),
                        hash,
                        rfc,
                        size,
                        f.getBoolean("is_immutable_ldb")));
            }
            String sourceKind = obj.getString("source_kind");
            if (!SOURCE_KINDS.contains(sourceKind)) {
                throw new WorldChestException("Invalid source_kind in " + filename);
            }
            return new SnapshotManifest(
                    snapId,
                    obj.getString("created_at"),
                    sourceKind,
                    obj.getString("source_label"),
                    parseOptionalVersion(obj, "source_game_version"),
                    obj.getString("note"),
                    worlds,
                    entries,
                    obj.getLong("total_bytes"),
                    obj.getLong("newly_stored_bytes"),
                    obj.getLong("deduplicated_bytes"));
        } catch (JSONException | IllegalArgumentException exc) {
            throw new WorldChestException("Corrupt snapshot manifest " + filename, exc);
        }
    }

    private RestoreReceipt readReceiptFile(String filename) {
        JSONObject obj = parseJson(storage.readBytes("receipts/" + filename), filename);
        if (obj.optInt("schema_version", -1) != SCHEMA_VERSION) {
            throw new WorldChestException("Unsupported schema_version in " + filename);
        }
        String stem = filename.substring(0, filename.length() - 5);
        try {
            String receiptId = obj.getString("receipt_id");
            if (!receiptId.equals(stem)) {
                throw new WorldChestException("receipt_id mismatch in " + filename);
            }
            return new RestoreReceipt(
                    receiptId,
                    obj.getString("restored_at"),
                    obj.getString("snapshot_id"),
                    obj.getString("target_kind"),
                    obj.getString("target_label"),
                    parseOptionalVersion(obj, "target_game_version"),
                    readStringList(obj.getJSONArray("world_ids")),
                    obj.isNull("staged_backup_path") ? null : obj.getString("staged_backup_path"),
                    readStringList(obj.getJSONArray("verified_world_ids")));
        } catch (JSONException exc) {
            throw new WorldChestException("Corrupt restore receipt " + filename, exc);
        }
    }

    private JSONObject snapshotToJson(SnapshotManifest m) {
        JSONObject o = new JSONObject();
        try {
            o.put("schema_version", SCHEMA_VERSION);
            o.put("snapshot_id", m.snapshotId());
            o.put("created_at", m.createdAt());
            o.put("source_kind", m.sourceKind());
            o.put("source_label", m.sourceLabel());
            o.put("source_game_version", versionToJson(m.sourceGameVersion()));
            o.put("note", m.note());
            JSONArray worlds = new JSONArray();
            for (WorldMetadata w : m.worlds()) {
                JSONObject wo = new JSONObject();
                wo.put("world_id", w.worldId());
                wo.put("level_name", w.levelName());
                wo.put("min_compatible_version", versionToJson(w.minCompatibleVersion()));
                wo.put("last_opened_version", versionToJson(w.lastOpenedVersion()));
                wo.put("last_played_epoch", w.lastPlayedEpoch() == null ? JSONObject.NULL : w.lastPlayedEpoch());
                wo.put("game_mode", w.gameMode().value());
                wo.put("total_bytes", w.totalBytes());
                wo.put("file_count", w.fileCount());
                wo.put("ldb_file_count", w.ldbFileCount());
                wo.put("is_default_my_world", w.isDefaultMyWorld());
                wo.put("has_experimental_flags", w.hasExperimentalFlags());
                worlds.put(wo);
            }
            o.put("worlds", worlds);
            JSONArray files = new JSONArray();
            for (SnapshotFileEntry f : m.files()) {
                JSONObject fo = new JSONObject();
                fo.put("relative_path", f.relativePath());
                fo.put("content_hash", f.contentHash());
                fo.put("md5_digest", f.md5Digest());
                fo.put("size_bytes", f.sizeBytes());
                fo.put("is_immutable_ldb", f.isImmutableLdb());
                files.put(fo);
            }
            o.put("files", files);
            o.put("total_bytes", m.totalBytes());
            o.put("newly_stored_bytes", m.newlyStoredBytes());
            o.put("deduplicated_bytes", m.deduplicatedBytes());
        } catch (JSONException exc) {
            throw new IllegalStateException(exc);
        }
        return o;
    }

    private JSONObject receiptToJson(RestoreReceipt r) {
        JSONObject o = new JSONObject();
        try {
            o.put("schema_version", SCHEMA_VERSION);
            o.put("receipt_id", r.receiptId());
            o.put("restored_at", r.restoredAt());
            o.put("snapshot_id", r.snapshotId());
            o.put("target_kind", r.targetKind());
            o.put("target_label", r.targetLabel());
            o.put("target_game_version", versionToJson(r.targetGameVersion()));
            o.put("world_ids", new JSONArray(r.worldIds()));
            o.put("staged_backup_path", r.stagedBackupPath() == null ? JSONObject.NULL : r.stagedBackupPath());
            o.put("verified_world_ids", new JSONArray(r.verifiedWorldIds()));
        } catch (JSONException exc) {
            throw new IllegalStateException(exc);
        }
        return o;
    }

    private static Object versionToJson(BedrockVersion version) {
        return version == null ? JSONObject.NULL : new JSONArray(version.toList());
    }

    private static BedrockVersion parseOptionalVersion(JSONObject obj, String key)
            throws JSONException {
        if (!obj.has(key) || obj.isNull(key)) {
            return null;
        }
        JSONArray arr = obj.getJSONArray(key);
        List<Integer> parts = new ArrayList<>(arr.length());
        for (int i = 0; i < arr.length(); i++) {
            parts.add(arr.getInt(i));
        }
        try {
            return BedrockVersion.fromList(parts);
        } catch (IllegalArgumentException exc) {
            throw new JSONException("Invalid version for " + key + ": " + exc.getMessage());
        }
    }

    private static List<String> readStringList(JSONArray arr) throws JSONException {
        List<String> out = new ArrayList<>(arr.length());
        for (int i = 0; i < arr.length(); i++) {
            out.add(arr.getString(i));
        }
        return out;
    }

    private String generateUniqueId(String prefix, String dir) {
        String ts = ID_TS.format(Instant.now());
        while (true) {
            byte[] rand = new byte[4];
            RNG.nextBytes(rand);
            String candidate = prefix + "-" + ts + "-" + toHex(rand);
            if (!storage.exists(dir + "/" + candidate + ".json")) {
                return candidate;
            }
        }
    }

    private static String validateId(String id, String field) {
        if (id == null || !ID_RE.matcher(id).matches() || id.contains("..")) {
            throw new UnsafeArchiveException("Invalid " + field + ": " + id);
        }
        return id;
    }

    private static JSONObject parseJson(byte[] bytes, String label) {
        try {
            return new JSONObject(new String(bytes, StandardCharsets.UTF_8));
        } catch (JSONException exc) {
            throw new WorldChestException("Corrupt JSON in " + label, exc);
        }
    }

    private static byte[] toPrettyJsonBytes(JSONObject obj) {
        try {
            return (obj.toString(2) + "\n").getBytes(StandardCharsets.UTF_8);
        } catch (JSONException exc) {
            throw new IllegalStateException(exc);
        }
    }

    private static String digestHex(String alg, byte[] data) {
        try {
            return toHex(MessageDigest.getInstance(alg).digest(data));
        } catch (NoSuchAlgorithmException exc) {
            throw new IllegalStateException(alg + " unavailable", exc);
        }
    }

    private static String toHex(byte[] bytes) {
        StringBuilder sb = new StringBuilder(bytes.length * 2);
        for (byte b : bytes) {
            sb.append(String.format("%02x", b & 0xFF));
        }
        return sb.toString();
    }

    private static String truncate(String s, int maxLen) {
        return s.length() <= maxLen ? s : s.substring(0, maxLen);
    }
}
