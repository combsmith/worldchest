package com.combsmith.worldchest.domain;

import static org.junit.Assert.assertArrayEquals;
import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNull;

import java.io.File;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.time.Instant;
import java.time.ZoneOffset;
import java.util.List;
import java.util.Locale;
import org.junit.Rule;
import org.junit.Test;
import org.junit.rules.TemporaryFolder;

public class WorldPreviewTest {
    @Rule
    public final TemporaryFolder folder = new TemporaryFolder();

    private void write(String path, byte[] data) throws Exception {
        File file = new File(folder.getRoot(), path);
        Files.createDirectories(file.getParentFile().toPath());
        Files.write(file.toPath(), data);
    }

    @Test
    public void listsEachWorldWithItsNamePictureAndSize() throws Exception {
        byte[] icon = {1, 2, 3};
        write("minecraftWorlds/abc=/level.dat", new byte[0]);
        write("minecraftWorlds/abc=/levelname.txt", "Castle".getBytes(StandardCharsets.UTF_8));
        write("minecraftWorlds/abc=/world_icon.jpeg", icon);
        write("minecraftWorlds/def=/level.dat", new byte[0]);
        write("minecraftWorlds/broken/levelname.txt", "No level".getBytes(StandardCharsets.UTF_8));

        List<WorldPreview> worlds = WorldPreview.fromStagedFiles(folder.getRoot(), List.of(
                "minecraftWorlds/abc=/level.dat",
                "minecraftWorlds/abc=/levelname.txt",
                "minecraftWorlds/abc=/world_icon.jpeg",
                "minecraftWorlds/def=/level.dat",
                "minecraftWorlds/broken/levelname.txt"));

        assertEquals(2, worlds.size());
        assertEquals("Castle", worlds.get(0).name());
        assertArrayEquals(icon, worlds.get(0).icon());
        assertEquals(9L, worlds.get(0).sizeBytes());
        assertEquals("def=", worlds.get(1).worldId());
        assertNull(worlds.get(1).icon());
    }

    @Test
    public void anOversizedPictureIsLeftOut() throws Exception {
        write("minecraftWorlds/abc=/level.dat", new byte[0]);
        write("minecraftWorlds/abc=/world_icon.jpeg", new byte[WorldPreview.MAX_ICON_BYTES + 1]);
        List<WorldPreview> worlds = WorldPreview.fromStagedFiles(folder.getRoot(), List.of(
                "minecraftWorlds/abc=/level.dat", "minecraftWorlds/abc=/world_icon.jpeg"));
        assertNull(worlds.get(0).icon());
    }

    @Test
    public void detailsTellWorldsWithTheSameNameApart() {
        long played = Instant.parse("2026-12-27T15:20:00Z").getEpochSecond();
        WorldPreview world = new WorldPreview("abc=", "My World", played, 2_621_440L, null);
        assertEquals("Last played Dec 27, 2026 · 2.5 MB", world.details(ZoneOffset.UTC, Locale.US));
        assertEquals("512 KB", new WorldPreview("abc=", "My World", null, 524_288L, null)
                .details(ZoneOffset.UTC, Locale.US));
        assertEquals("1 KB", new WorldPreview("abc=", "My World", 0L, 10L, null)
                .details(ZoneOffset.UTC, Locale.US));
    }
}
