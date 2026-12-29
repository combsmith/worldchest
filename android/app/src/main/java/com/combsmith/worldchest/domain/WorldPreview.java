package com.combsmith.worldchest.domain;

import java.io.File;
import java.io.IOException;
import java.nio.file.Files;
import java.time.Instant;
import java.time.ZoneId;
import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.TreeMap;

/** What a parent sees for one world: its name, its picture from Minecraft, and when it was played. */
public record WorldPreview(String worldId, String name, Long lastPlayedEpoch, long sizeBytes, byte[] icon) {
    public static final String ICON_FILE = "world_icon.jpeg";
    public static final int MAX_ICON_BYTES = 4 * 1024 * 1024;

    /** Reads the worlds in a staged com.mojang copy, ordered by world ID. */
    public static List<WorldPreview> fromStagedFiles(File root, List<String> relativePaths) {
        Map<String, Map<String, File>> byWorld = new TreeMap<>();
        for (String raw : relativePaths) {
            String path = WorldFileFilter.canonicalizeWorldPrefix(WorldFileFilter.validateSafeRelativePath(raw));
            String[] parts = path.split("/", 3);
            if (parts.length == 3 && "minecraftWorlds".equals(parts[0])) {
                byWorld.computeIfAbsent(parts[1], id -> new TreeMap<>()).put(parts[2], new File(root, raw));
            }
        }
        List<WorldPreview> worlds = new ArrayList<>();
        for (Map.Entry<String, Map<String, File>> entry : byWorld.entrySet()) {
            if (entry.getValue().containsKey("level.dat")) {
                worlds.add(read(entry.getKey(), entry.getValue()));
            }
        }
        return worlds;
    }

    private static WorldPreview read(String worldId, Map<String, File> files) {
        Map<String, byte[]> metaFiles = new TreeMap<>();
        byte[] icon = null;
        long total = 0L;
        try {
            for (Map.Entry<String, File> file : files.entrySet()) {
                long size = file.getValue().length();
                total += size;
                if ("level.dat".equals(file.getKey()) || "levelname.txt".equals(file.getKey())) {
                    metaFiles.put(file.getKey(), Files.readAllBytes(file.getValue().toPath()));
                } else if (ICON_FILE.equals(file.getKey()) && size <= MAX_ICON_BYTES) {
                    icon = Files.readAllBytes(file.getValue().toPath());
                }
            }
        } catch (IOException exc) {
            throw new WorldChestException("Failed reading world " + worldId, exc);
        }
        WorldMetadata metadata = BedrockNbtParser.extractWorldMetadata(worldId, metaFiles);
        return new WorldPreview(worldId, metadata.levelName(), metadata.lastPlayedEpoch(), total, icon);
    }

    /** One line that helps tell worlds with the same name apart. */
    public String details(ZoneId zone, Locale locale) {
        String size = sizeBytes >= 1024L * 1024L
                ? String.format(locale, "%.1f MB", sizeBytes / (1024.0 * 1024.0))
                : Math.max(1L, sizeBytes / 1024L) + " KB";
        if (lastPlayedEpoch == null || lastPlayedEpoch <= 0L) {
            return size;
        }
        String day = DateTimeFormatter.ofPattern("MMM d, yyyy", locale)
                .withZone(zone).format(Instant.ofEpochSecond(lastPlayedEpoch));
        return "Last played " + day + " · " + size;
    }
}
