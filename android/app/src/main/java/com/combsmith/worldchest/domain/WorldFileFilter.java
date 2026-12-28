package com.combsmith.worldchest.domain;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.TreeMap;
import java.util.regex.Pattern;

/** Path safety validation, Include/Skip filtering, and CLI argument hardening. */
public final class WorldFileFilter {
    private static final Pattern DRIVE_PREFIX = Pattern.compile("^[A-Za-z]:");
    private static final Set<String> EXCLUDED_MOJANG_DIRS = Set.of(
            "resource_packs",
            "behavior_packs",
            "skin_packs",
            "world_templates",
            "premium_cache",
            "persona",
            "treatments");
    private static final Map<String, String[]> MEDIA_SPECS = new LinkedHashMap<>();

    static {
        MEDIA_SPECS.put("screenshots", new String[]{"screenshot", "screenshot"});
        MEDIA_SPECS.put("custom_skins", new String[]{"custom_skin", "custom skin"});
    }

    public record FilterDecision(boolean included, String reason, String category) {
    }

    public record SkipSummary(int count, long bytes, String reason) {
    }

    private WorldFileFilter() {
    }

    private static boolean hasControlChars(String value) {
        for (int i = 0; i < value.length(); i++) {
            char ch = value.charAt(i);
            if (ch < 32 || ch == 127) {
                return true;
            }
        }
        return false;
    }

    public static String validateSafeRelativePath(String relPath) {
        if (relPath == null || relPath.trim().isEmpty() || relPath.indexOf('\0') >= 0 || hasControlChars(relPath)) {
            throw new UnsafeArchiveException("Unsafe control character in path: " + relPath);
        }
        String normalized = relPath.replace('\\', '/');
        if (normalized.startsWith("/") || DRIVE_PREFIX.matcher(normalized).find()) {
            throw new UnsafeArchiveException(
                    "Absolute or drive-prefixed path is not allowed: " + relPath);
        }
        List<String> cleaned = new ArrayList<>();
        for (String segment : normalized.split("/", -1)) {
            if ("..".equals(segment)) {
                throw new UnsafeArchiveException(
                        "Path traversal segment '..' is not allowed: " + relPath);
            }
            if (segment.isEmpty() || ".".equals(segment)) {
                continue;
            }
            cleaned.add(segment);
        }
        if (cleaned.isEmpty()) {
            throw new UnsafeArchiveException("Relative path cannot be empty: " + relPath);
        }
        if (DRIVE_PREFIX.matcher(cleaned.get(0)).find()) {
            throw new UnsafeArchiveException("Drive-prefixed path is not allowed: " + relPath);
        }
        return String.join("/", cleaned);
    }

    private static boolean isExcludedMojangDir(String segLower) {
        return EXCLUDED_MOJANG_DIRS.contains(segLower) || segLower.endsWith("_packs");
    }

    private static FilterDecision classifyHardExcluded(String[] parts) {
        String top = parts[0];
        String topLower = top.toLowerCase(Locale.ROOT);
        String filenameLower = parts[parts.length - 1].toLowerCase(Locale.ROOT);

        if (filenameLower.startsWith("ud") && filenameLower.endsWith(".dat")) {
            return new FilterDecision(
                    false,
                    "Crash-prone account metadata file (ud*.dat)",
                    "crash_account_file");
        }
        int nestedStart = "minecraftworlds".equals(topLower) ? 2 : 1;
        int nestedDirEnd = parts.length - 1;
        if ("minecraftpe".equals(topLower)) {
            return new FilterDecision(
                    false,
                    "Crash-prone client settings directory (minecraftpe/)",
                    "crash_settings_dir");
        }
        for (int i = nestedStart; i < parts.length; i++) {
            if ("minecraftpe".equals(parts[i].toLowerCase(Locale.ROOT))) {
                return new FilterDecision(
                        false,
                        "Crash-prone client settings directory (minecraftpe/)",
                        "crash_settings_dir");
            }
        }
        if ("archive.zip".equals(filenameLower)) {
            return new FilterDecision(
                    false,
                    "Excluded pre-existing archive.zip bundle",
                    "excluded_archive");
        }
        if (filenameLower.endsWith(".ent")) {
            return new FilterDecision(
                    false,
                    "Excluded Marketplace entitlement file (*.ent)",
                    "excluded_entitlement");
        }
        String matchedExcludedDir = null;
        if (isExcludedMojangDir(topLower)) {
            matchedExcludedDir = top;
        } else {
            for (int i = nestedStart; i < nestedDirEnd; i++) {
                if (isExcludedMojangDir(parts[i].toLowerCase(Locale.ROOT))) {
                    matchedExcludedDir = parts[i];
                    break;
                }
            }
        }
        if (matchedExcludedDir != null) {
            return new FilterDecision(
                    false,
                    "Excluded Mojang/Marketplace asset directory (" + matchedExcludedDir + "/)",
                    "excluded_mojang_asset");
        }
        if ("minecraftworlds".equals(topLower)
                && parts.length >= 4
                && "db".equals(parts[parts.length - 2].toLowerCase(Locale.ROOT))
                && "lock".equals(filenameLower)) {
            return new FilterDecision(
                    false,
                    "Excluded LevelDB runtime LOCK file",
                    "excluded_lock_file");
        }
        return null;
    }

    public static FilterDecision classifyComMojangPath(String relPath, boolean includeMedia) {
        String safePath = validateSafeRelativePath(relPath);
        String[] parts = safePath.split("/", -1);
        FilterDecision excluded = classifyHardExcluded(parts);
        if (excluded != null) {
            return excluded;
        }
        String topLower = parts[0].toLowerCase(Locale.ROOT);
        if ("minecraftworlds".equals(topLower) && parts.length >= 3) {
            return new FilterDecision(true, "Included Minecraft world file", "world");
        }
        String[] mediaSpec = MEDIA_SPECS.get(topLower);
        if (mediaSpec != null && parts.length >= 2) {
            if (includeMedia) {
                return new FilterDecision(true, "Included player " + mediaSpec[1], mediaSpec[0]);
            }
            return new FilterDecision(
                    false,
                    "Skipped " + mediaSpec[1] + " (media backup disabled)",
                    mediaSpec[0]);
        }
        return new FilterDecision(false, "Unrecognized com.mojang path", "unrecognized_path");
    }

    public static Map<String, SkipSummary> summarizeSkippedPaths(
            Map<String, Long> entries, boolean includeMedia) {
        Map<String, SkipSummary> totals = new TreeMap<>();
        for (Map.Entry<String, Long> entry : entries.entrySet()) {
            long sizeBytes = entry.getValue();
            if (sizeBytes < 0) {
                throw new IllegalArgumentException(
                        "Expected non-negative size_bytes, got " + sizeBytes);
            }
            FilterDecision decision = classifyComMojangPath(entry.getKey(), includeMedia);
            if (decision.included()) {
                continue;
            }
            SkipSummary prev = totals.get(decision.category());
            if (prev == null) {
                totals.put(decision.category(), new SkipSummary(1, sizeBytes, decision.reason()));
            } else {
                totals.put(
                        decision.category(),
                        new SkipSummary(prev.count() + 1, prev.bytes() + sizeBytes, prev.reason()));
            }
        }
        return totals;
    }

    /** Canonicalizes a case-variant minecraftWorlds/ prefix to "minecraftWorlds/" like Python. */
    public static String canonicalizeWorldPrefix(String safeRel) {
        String[] parts = safeRel.split("/", 3);
        if (parts.length >= 3 && "minecraftworlds".equals(parts[0].toLowerCase(Locale.ROOT))) {
            return "minecraftWorlds/" + parts[1] + "/" + parts[2];
        }
        return safeRel;
    }

    public static String safeWorldCliArg(String worldId) {
        if (worldId == null
                || worldId.isEmpty()
                || ".".equals(worldId)
                || "..".equals(worldId)
                || worldId.indexOf('/') >= 0
                || worldId.indexOf('\\') >= 0
                || worldId.indexOf('\0') >= 0
                || hasControlChars(worldId)) {
            throw new UnsafeArchiveException("Unsafe world directory ID: " + worldId);
        }
        return "./" + worldId;
    }
}
