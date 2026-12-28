package com.combsmith.worldchest.adb;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.attribute.FileTime;
import java.util.List;
import org.junit.Test;

public class TemporaryWorldCopiesTest {
    private static final long NOW = 1_800_000_000_000L;
    private static final long HOUR = 60L * 60L * 1000L;

    private static Path write(Path file, long modifiedAt) throws IOException {
        Files.createDirectories(file.getParent());
        Files.write(file, new byte[]{1});
        Files.setLastModifiedTime(file, FileTime.fromMillis(modifiedAt));
        return file;
    }

    @Test
    public void purgeRemovesCopiesLeftByAStoppedProcess() throws Exception {
        Path cache = Files.createTempDirectory("wc-cache");
        for (String name : List.of("scan-1", "backup-1", "restore-1")) {
            write(cache.resolve(name + "/minecraftWorlds/w1/level.dat"), NOW);
        }
        write(cache.resolve("wc-pull-1.tar"), NOW);
        write(cache.resolve("wc-restore-1.tar.gz"), NOW);
        Path unrelated = write(cache.resolve("other/file"), NOW);

        assertEquals(List.of(), TemporaryWorldCopies.purge(cache.toFile(), NOW));

        assertEquals(1, cache.toFile().list().length);
        assertTrue(Files.exists(unrelated));
    }

    @Test
    public void purgeKeepsRecentExportsForRecipientsStillReadingThem() throws Exception {
        Path cache = Files.createTempDirectory("wc-cache");
        Path recent = write(cache.resolve("exports/new.mcworld"), NOW - HOUR);
        Path stale = write(cache.resolve("exports/old.mcworld"), NOW - 25 * HOUR);

        assertEquals(List.of(), TemporaryWorldCopies.purge(cache.toFile(), NOW));

        assertTrue(Files.exists(recent));
        assertFalse(Files.exists(stale));
    }

    @Test
    public void purgeDoesNotFollowSymbolicLinks() throws Exception {
        Path cache = Files.createTempDirectory("wc-cache");
        Path outside = write(Files.createTempDirectory("wc-outside").resolve("keep"), NOW);
        Files.createDirectories(cache.resolve("scan-1"));
        Files.createSymbolicLink(cache.resolve("scan-1/link"), outside.getParent());

        assertEquals(List.of(), TemporaryWorldCopies.purge(cache.toFile(), NOW));

        assertTrue(Files.exists(outside));
        assertFalse(Files.exists(cache.resolve("scan-1")));
    }

    @Test
    public void purgeAcceptsAMissingCacheFolder() throws Exception {
        Path missing = Files.createTempDirectory("wc-cache").resolve("missing");
        assertEquals(List.of(), TemporaryWorldCopies.purge(missing.toFile(), NOW));
    }
}
