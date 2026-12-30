package com.combsmith.worldchest.adb;

import com.combsmith.worldchest.domain.BedrockNbtParser;
import com.combsmith.worldchest.domain.WorldChestException;
import com.combsmith.worldchest.domain.WorldFileFilter;
import com.combsmith.worldchest.domain.WorldMetadata;
import com.combsmith.worldchest.domain.WorldPreview;

import java.io.File;
import java.io.IOException;
import java.nio.file.Files;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;

/** Reads world previews from files pulled off the device. */
public final class StagedWorldPreviews {
    private StagedWorldPreviews() {
    }

    /** Reads the worlds in a staged com.mojang copy, ordered by world ID. */
    public static List<WorldPreview> read(File root, List<String> relativePaths) {
        Map<String, Map<String, File>> byWorld = new TreeMap<>();
        for (String raw : relativePaths) {
            String path = WorldFileFilter.canonicalizeWorldPrefix(WorldFileFilter.validateSafeRelativePath(raw));
            String[] parts = path.split("/", 3);
            if (parts.length == 3 && "minecraftWorlds".equals(parts[0])) {
                byWorld.computeIfAbsent(parts[1], id -> new TreeMap<>()).put(parts[2], new File(root, raw));
            }
        }
        List<WorldPreview> worlds = new ArrayList<>();
        long[] iconBudget = {WorldPreview.MAX_TOTAL_ICON_BYTES};
        for (Map.Entry<String, Map<String, File>> entry : byWorld.entrySet()) {
            if (entry.getValue().containsKey("level.dat")) {
                worlds.add(read(entry.getKey(), entry.getValue(), iconBudget));
            }
        }
        return worlds;
    }

    private static WorldPreview read(String worldId, Map<String, File> files, long[] iconBudget) {
        Map<String, byte[]> metaFiles = new TreeMap<>();
        byte[] icon = null;
        long total = 0L;
        try {
            for (Map.Entry<String, File> file : files.entrySet()) {
                long size = file.getValue().length();
                total += size;
                if ("level.dat".equals(file.getKey()) || "levelname.txt".equals(file.getKey())) {
                    metaFiles.put(file.getKey(), Files.readAllBytes(file.getValue().toPath()));
                } else if (WorldPreview.ICON_FILE.equals(file.getKey()) && size <= WorldPreview.MAX_ICON_BYTES
                        && size <= iconBudget[0]) {
                    icon = Files.readAllBytes(file.getValue().toPath());
                    iconBudget[0] -= icon.length;
                }
            }
        } catch (IOException exc) {
            throw new WorldChestException("Failed reading world " + worldId, exc);
        }
        WorldMetadata metadata = BedrockNbtParser.extractWorldMetadata(worldId, metaFiles);
        return new WorldPreview(worldId, metadata.levelName(), metadata.lastPlayedEpoch(), total, icon);
    }
}
