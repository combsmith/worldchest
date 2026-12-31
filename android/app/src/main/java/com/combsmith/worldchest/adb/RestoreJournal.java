package com.combsmith.worldchest.adb;

import com.combsmith.worldchest.domain.DeviceAccessException;
import com.combsmith.worldchest.domain.UnsafeArchiveException;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.StandardCopyOption;
import java.util.List;
import java.util.Properties;
import java.util.regex.Pattern;

/**
 * Remembers the restore that was started and whose result isn't settled yet, so it survives a lost
 * connection or a closed app.
 */
public final class RestoreJournal {
    private static final String FILE_NAME = "pending-restore.properties";

    /**
     * A started restore. {@code gameVersion} is empty when Minecraft's version was unknown, and
     * {@code vaultId} is empty when the backup folder was not noted, and {@code receiptId} is
     * empty for a note saved before the receipt ID was chosen up front.
     */
    public record Entry(
            String tag, String snapshotId, String model, String gameVersion, List<String> worldIds,
            String vaultId, String receiptId) {
        private static final Pattern RECEIPT_ID_RE = Pattern.compile("^[A-Za-z0-9][A-Za-z0-9._-]{2,80}$");

        public Entry {
            AdbScripts.validateTimestampTag(tag);
            worldIds = List.copyOf(worldIds);
            vaultId = vaultId == null ? "" : vaultId;
            receiptId = receiptId == null ? "" : receiptId;
            if (!receiptId.isEmpty()
                    && (!RECEIPT_ID_RE.matcher(receiptId).matches() || receiptId.contains(".."))) {
                throw new UnsafeArchiveException("Invalid receipt id: " + receiptId);
            }
        }

        public Entry(String tag, String snapshotId, String model, String gameVersion,
                List<String> worldIds, String vaultId) {
            this(tag, snapshotId, model, gameVersion, worldIds, vaultId, "");
        }

        public Entry(String tag, String snapshotId, String model, String gameVersion,
                List<String> worldIds) {
            this(tag, snapshotId, model, gameVersion, worldIds, "", "");
        }
    }

    private final File file;

    public RestoreJournal(File dir) {
        this.file = new File(dir, FILE_NAME);
    }

    public boolean hasEntry() {
        return file.exists();
    }

    /** Returns only once the entry is on disk, because the restore starts right after. */
    public void save(Entry entry) {
        Properties props = new Properties();
        props.setProperty("tag", entry.tag());
        props.setProperty("snapshot_id", entry.snapshotId());
        props.setProperty("model", entry.model());
        props.setProperty("game_version", entry.gameVersion());
        props.setProperty("world_ids", String.join("\n", entry.worldIds()));
        props.setProperty("vault_id", entry.vaultId());
        props.setProperty("receipt_id", entry.receiptId());
        File tmp = new File(file.getPath() + ".tmp");
        try {
            try (FileOutputStream out = new FileOutputStream(tmp)) {
                props.store(out, null);
                out.getFD().sync();
            }
            Files.move(tmp.toPath(), file.toPath(),
                    StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING);
        } catch (IOException exc) {
            throw new DeviceAccessException("Could not note the restore before starting it", exc);
        }
    }

    /** The unsettled restore, or null when there is none. */
    public Entry load() {
        if (!file.exists()) {
            return null;
        }
        Properties props = new Properties();
        try (FileInputStream in = new FileInputStream(file)) {
            props.load(in);
        } catch (IOException | IllegalArgumentException exc) {
            throw new DeviceAccessException("The note about the last restore could not be read", exc);
        }
        String worldIdsStr = props.getProperty("world_ids", "");
        try {
            return new Entry(
                    props.getProperty("tag"),
                    props.getProperty("snapshot_id", ""),
                    props.getProperty("model", ""),
                    props.getProperty("game_version", ""),
                    worldIdsStr.isEmpty() ? List.of() : List.of(worldIdsStr.split("\n")),
                    props.getProperty("vault_id", ""),
                    props.getProperty("receipt_id", ""));
        } catch (UnsafeArchiveException exc) {
            throw new DeviceAccessException("The note about the last restore could not be read", exc);
        }
    }

    public void clear() {
        try {
            Files.deleteIfExists(file.toPath());
        } catch (IOException exc) {
            throw new DeviceAccessException("Could not remove the note about the last restore", exc);
        }
    }
}
