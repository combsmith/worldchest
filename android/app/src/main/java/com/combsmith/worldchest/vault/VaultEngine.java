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

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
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
            String safePath = WorldFileFilter.validateSafeRelativePath(entry.getKey());
            WorldFileFilter.FilterDecision decision =
                    WorldFileFilter.classifyComMojangPath(safePath, includeMedia);
            if (!decision.included()) {
                continue;
            }
            keptAll.put(safePath, entry.getValue());
            String[] parts = safePath.split("/", 3);
            if (parts.length >= 3 && "minecraftworlds".equals(parts[0].toLowerCase(Locale.ROOT))) {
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
            String sha256 = digestHex("SHA-256", payload);
            String md5 = toHex(LegacyMd5.digest(payload));
            String blobPath = "blobs/" + sha256.substring(0, 2) + "/" + sha256;
            if (blobMatches(blobPath, payload)) {
                deduplicated += payload.length;
            } else {
                storage.writeImmutableBytes(blobPath, payload);
                newlyStored += payload.length;
            }
            String lowered = relPath.toLowerCase(Locale.ROOT);
            boolean isLdb = lowered.endsWith(".ldb") && lowered.contains("/db/");
            manifestEntries.add(new SnapshotFileEntry(relPath, sha256, md5, payload.length, isLdb));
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

    public List<SnapshotManifest> listSnapshots() {
        requireConsent();
        List<SnapshotManifest> list = new ArrayList<>();
        for (String name : storage.listChildren("snapshots")) {
            if (!name.startsWith(".") && name.endsWith(".json")) {
                list.add(readSnapshotFile(name));
            }
        }
        list.sort(Comparator.comparing(SnapshotManifest::createdAt)
                .thenComparing(SnapshotManifest::snapshotId)
                .reversed());
        return list;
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
            String blobPath = "blobs/" + entry.contentHash().substring(0, 2) + "/" + entry.contentHash();
            if (!storage.exists(blobPath)) {
                throw new IntegrityMismatchException("Missing blob for " + safePath + ": " + entry.contentHash());
            }
            byte[] data = storage.readBytes(blobPath);
            if (data.length != entry.sizeBytes() || !digestHex("SHA-256", data).equals(entry.contentHash())) {
                throw new IntegrityMismatchException("Corrupt blob during materialize: " + safePath);
            }
            if (out.put(safePath, data) != null) {
                throw new IntegrityMismatchException("Duplicate normalized snapshot path: " + safePath);
            }
        }
        return out;
    }

    public RestoreReceipt recordRestoreReceipt(
            String snapshotId,
            String targetKind,
            String targetLabel,
            BedrockVersion targetGameVersion,
            List<String> worldIds,
            String stagedBackupPath) {
        requireConsent();
        String receiptId = generateUniqueId("rcpt", "receipts");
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
        list.sort(Comparator.comparing(RestoreReceipt::restoredAt)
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
                    byte[] raw = storage.readBytes(path);
                    String actualSha = digestHex("SHA-256", raw);
                    blobCheckCache.put(entryName, actualSha.equals(entryName) ? "OK" : "CORRUPT");
                }
                if (!"OK".equals(blobCheckCache.get(entryName))) {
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

    private boolean blobMatches(String blobPath, byte[] payload) {
        if (!storage.exists(blobPath)) {
            return false;
        }
        try {
            return java.util.Arrays.equals(storage.readBytes(blobPath), payload);
        } catch (WorldChestException exc) {
            return false;
        }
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
            if (!storage.exists(path)) {
                errors.add(entry.relativePath() + ": missing blob " + entry.contentHash());
                continue;
            }
            byte[] data = storage.readBytes(path);
            String sha = digestHex("SHA-256", data);
            String md5 = toHex(LegacyMd5.digest(data));
            boolean match = data.length == entry.sizeBytes()
                    && sha.equals(entry.contentHash())
                    && md5.equals(entry.md5Digest());
            blobCheckCache.put(entry.contentHash(), sha.equals(entry.contentHash()) ? "OK" : "CORRUPT");
            if (!match) {
                errors.add(entry.relativePath() + ": size/hash mismatch");
            }
        }
        return errors;
    }

    public File exportWorldToMcworld(String snapshotId, String worldId, File outputFile) {
        Map<String, byte[]> snapFiles = materializeSnapshot(snapshotId);
        String safeId = WorldFileFilter.safeWorldCliArg(worldId).substring(2);
        String prefix = "minecraftWorlds/" + safeId + "/";
        Map<String, byte[]> inner = new TreeMap<>();
        for (Map.Entry<String, byte[]> entry : snapFiles.entrySet()) {
            if (entry.getKey().startsWith(prefix)) {
                inner.put(entry.getKey().substring(prefix.length()), entry.getValue());
            }
        }
        if (inner.isEmpty() || !inner.containsKey("level.dat")) {
            throw new WorldChestException("World '" + safeId + "' missing or lacks level.dat");
        }
        File parent = outputFile.getParentFile();
        if (parent != null && !parent.exists() && !parent.mkdirs()) {
            throw new WorldChestException("Failed to create export directory: " + parent);
        }
        try (FileOutputStream fos = new FileOutputStream(outputFile);
             ZipOutputStream zos = new ZipOutputStream(fos)) {
            for (Map.Entry<String, byte[]> entry : inner.entrySet()) {
                ZipEntry ze = new ZipEntry(entry.getKey());
                ze.setTime(DETERMINISTIC_ZIP_EPOCH_MS);
                zos.putNextEntry(ze);
                zos.write(entry.getValue());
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
                entries.add(new SnapshotFileEntry(
                        f.getString("relative_path"),
                        f.getString("content_hash"),
                        f.getString("md5_digest"),
                        f.getLong("size_bytes"),
                        f.getBoolean("is_immutable_ldb")));
            }
            return new SnapshotManifest(
                    snapId,
                    obj.getString("created_at"),
                    obj.getString("source_kind"),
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
