package com.combsmith.worldchest.adb;

import static org.junit.Assert.assertArrayEquals;
import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNull;

import com.combsmith.worldchest.domain.WorldPreview;

import java.io.File;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.List;
import org.junit.Rule;
import org.junit.Test;
import org.junit.rules.TemporaryFolder;

public class StagedWorldPreviewsTest {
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

        List<WorldPreview> worlds = StagedWorldPreviews.read(folder.getRoot(), List.of(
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
        List<WorldPreview> worlds = StagedWorldPreviews.read(folder.getRoot(), List.of(
                "minecraftWorlds/abc=/level.dat", "minecraftWorlds/abc=/world_icon.jpeg"));
        assertNull(worlds.get(0).icon());
    }

    @Test
    public void picturesStopOnceTheTotalMemoryBudgetIsSpent() throws Exception {
        int each = WorldPreview.MAX_ICON_BYTES;
        int fit = (int) (WorldPreview.MAX_TOTAL_ICON_BYTES / each);
        java.util.ArrayList<String> paths = new java.util.ArrayList<>();
        for (int i = 0; i < fit + 1; i++) {
            String id = String.format("w%02d", i);
            write("minecraftWorlds/" + id + "/level.dat", new byte[0]);
            write("minecraftWorlds/" + id + "/world_icon.jpeg", new byte[each]);
            paths.add("minecraftWorlds/" + id + "/level.dat");
            paths.add("minecraftWorlds/" + id + "/world_icon.jpeg");
        }
        List<WorldPreview> worlds = StagedWorldPreviews.read(folder.getRoot(), paths);
        assertEquals(fit + 1, worlds.size());
        for (int i = 0; i < fit; i++) {
            assertEquals(each, worlds.get(i).icon().length);
        }
        assertNull(worlds.get(fit).icon());
    }
}
