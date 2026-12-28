package com.combsmith.worldchest.adb;

import java.io.File;
import java.nio.file.Files;
import java.util.ArrayList;
import java.util.List;

/** Removes copies of a child's worlds that an interrupted run left in the app's cache. */
public final class TemporaryWorldCopies {
    private static final List<String> PREFIXES =
            List.of("scan-", "backup-", "restore-", "wc-pull-", "wc-restore-");
    private static final long EXPORT_LIFETIME_MS = 24L * 60L * 60L * 1000L;

    private TemporaryWorldCopies() {
    }

    /**
     * Deletes every temporary copy and every stale export, returning the names that could not be
     * deleted. Call only while no backup, scan or restore is running.
     */
    public static List<String> purge(File cacheDir, long nowMillis) {
        List<String> failed = new ArrayList<>();
        for (File file : children(cacheDir)) {
            if (PREFIXES.stream().anyMatch(file.getName()::startsWith) && !delete(file)) {
                failed.add(file.getName());
            }
        }
        failed.addAll(pruneStaleExports(new File(cacheDir, "exports"), nowMillis));
        return failed;
    }

    /** Deletes exports older than a day, leaving recent ones for recipients still reading them. */
    public static List<String> pruneStaleExports(File exportDir, long nowMillis) {
        List<String> failed = new ArrayList<>();
        for (File file : children(exportDir)) {
            if (file.isFile()
                    && file.lastModified() < nowMillis - EXPORT_LIFETIME_MS
                    && !file.delete()) {
                failed.add(file.getName());
            }
        }
        return failed;
    }

    /** Deletes a file or folder without following symbolic links; true when nothing is left. */
    public static boolean delete(File file) {
        if (!Files.isSymbolicLink(file.toPath())) {
            for (File child : children(file)) {
                delete(child);
            }
        }
        return file.delete() || !file.exists();
    }

    private static File[] children(File dir) {
        File[] files = dir.listFiles();
        return files == null ? new File[0] : files;
    }
}
