package com.combsmith.worldchest.domain;

import java.time.DateTimeException;
import java.time.Instant;
import java.time.ZoneId;
import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;

/** What a parent sees for one world: its name, its picture from Minecraft, and when it was played. */
public record WorldPreview(String worldId, String name, Long lastPlayedEpoch, long sizeBytes, byte[] icon) {
    public static final String ICON_FILE = "world_icon.jpeg";
    public static final int MAX_ICON_BYTES = 4 * 1024 * 1024;
    /** Across all worlds in one list, so a large library cannot exhaust the heap; later worlds show no picture. */
    public static final long MAX_TOTAL_ICON_BYTES = 16L * 1024L * 1024L;

    /** One line that helps tell worlds with the same name apart. */
    public String details(ZoneId zone, Locale locale) {
        String size = sizeBytes >= 1024L * 1024L
                ? String.format(locale, "%.1f MB", sizeBytes / (1024.0 * 1024.0))
                : Math.max(1L, sizeBytes / 1024L) + " KB";
        if (lastPlayedEpoch == null || lastPlayedEpoch <= 0L) {
            return size;
        }
        try {
            String day = DateTimeFormatter.ofPattern("MMM d, yyyy", locale)
                    .withZone(zone).format(Instant.ofEpochSecond(lastPlayedEpoch));
            return "Last played " + day + " · " + size;
        } catch (DateTimeException exc) {
            // A damaged level.dat can hold a date Java can't represent.
            return size;
        }
    }

    /** Each world's details, plus its ID when another world would otherwise look the same. */
    public static List<String> distinctDetails(List<WorldPreview> worlds, ZoneId zone, Locale locale) {
        Map<List<String>, Integer> looks = new HashMap<>();
        for (WorldPreview world : worlds) {
            looks.merge(List.of(world.name(), world.details(zone, locale)), 1, Integer::sum);
        }
        List<String> result = new ArrayList<>();
        for (WorldPreview world : worlds) {
            String details = world.details(zone, locale);
            boolean ambiguous = looks.get(List.of(world.name(), details)) > 1;
            result.add(ambiguous ? details + " · " + world.worldId() : details);
        }
        return result;
    }
}
