package com.combsmith.worldchest.domain;

import java.util.ArrayList;
import java.util.Collection;
import java.util.Collections;
import java.util.Comparator;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;

/** Bedrock restore compatibility checks and 6-flag clutter analysis. */
public final class CompatibilityChecker {
    public static final long DEFAULT_TINY_SAVE_MAX_BYTES = 524_288L;
    private static final Set<String> UNREADABLE_REASONS =
            Set.of("missing_level_dat", "corrupt_level_dat");

    public record UnreadableWorldDir(String worldId, String reason, String detail, long totalBytes) {
        public UnreadableWorldDir {
            if (worldId == null || worldId.trim().isEmpty()) {
                throw new IllegalArgumentException("worldId must be non-empty");
            }
            if (!UNREADABLE_REASONS.contains(reason)) {
                throw new IllegalArgumentException("Invalid unreadable reason: " + reason);
            }
            if (totalBytes < 0) {
                throw new IllegalArgumentException("totalBytes must be non-negative");
            }
        }
    }

    public record WorldClutterFinding(
            String worldId, String levelName, long totalBytes, List<String> flags, String detail) {
    }

    public record CompatibilityIssue(
            String worldId,
            String levelName,
            BedrockVersion requiredVersion,
            BedrockVersion targetVersion,
            String message) {
    }

    public record CompatibilityReport(
            boolean compatible,
            BedrockVersion targetVersion,
            List<CompatibilityIssue> issues,
            List<String> unverifiedWorldIds) {
        public boolean fullyVerified() {
            return targetVersion != null && unverifiedWorldIds.isEmpty();
        }
    }

    private CompatibilityChecker() {
    }

    public static CompatibilityReport checkRestoreCompatibility(
            List<WorldMetadata> worlds, BedrockVersion targetVersion) {
        List<CompatibilityIssue> issues = new ArrayList<>();
        List<String> unverified = new ArrayList<>();
        for (WorldMetadata world : worlds) {
            if (world.minCompatibleVersion() == null) {
                unverified.add(world.worldId());
            } else if (targetVersion != null
                    && world.minCompatibleVersion().compareTo(targetVersion) > 0) {
                BedrockVersion required = world.minCompatibleVersion();
                String msg = "'" + world.levelName() + "' (" + world.worldId()
                        + ") requires Minecraft " + required
                        + " or newer, but the destination device is running " + targetVersion
                        + ". Update Minecraft on the destination device before restoring.";
                issues.add(new CompatibilityIssue(
                        world.worldId(), world.levelName(), required, targetVersion, msg));
            }
        }
        return new CompatibilityReport(
                issues.isEmpty(),
                targetVersion,
                List.copyOf(issues),
                List.copyOf(unverified));
    }

    public static List<WorldClutterFinding> analyzeClutter(
            List<WorldMetadata> worlds,
            List<UnreadableWorldDir> unreadableWorlds,
            long tinySaveMaxBytes,
            Collection<String> blankNameWorldIds) {
        if (tinySaveMaxBytes < 0) {
            throw new IllegalArgumentException("tinySaveMaxBytes must be non-negative");
        }
        Set<String> blankIds = new HashSet<>(blankNameWorldIds);
        Map<String, Integer> nameCounts = new HashMap<>();
        for (WorldMetadata world : worlds) {
            String normalized = world.levelName().trim().toLowerCase(Locale.ROOT);
            if (!normalized.isEmpty() && !blankIds.contains(world.worldId())) {
                nameCounts.merge(normalized, 1, Integer::sum);
            }
        }
        List<WorldClutterFinding> findings = new ArrayList<>();
        for (WorldMetadata world : worlds) {
            List<String> flags = new ArrayList<>();
            String normalized = world.levelName().trim().toLowerCase(Locale.ROOT);
            if (world.isDefaultMyWorld()) {
                flags.add("default_name");
            }
            if (normalized.isEmpty() || blankIds.contains(world.worldId())) {
                flags.add("blank_name");
            }
            if (!normalized.isEmpty()
                    && !blankIds.contains(world.worldId())
                    && nameCounts.getOrDefault(normalized, 0) > 1) {
                flags.add("duplicate_name");
            }
            if (world.totalBytes() <= tinySaveMaxBytes) {
                flags.add("tiny_save");
            }
            if (!flags.isEmpty()) {
                Collections.sort(flags);
                findings.add(new WorldClutterFinding(
                        world.worldId(),
                        blankIds.contains(world.worldId()) ? "" : world.levelName(),
                        world.totalBytes(),
                        List.copyOf(flags),
                        ""));
            }
        }
        for (UnreadableWorldDir unreadable : unreadableWorlds) {
            findings.add(new WorldClutterFinding(
                    unreadable.worldId(),
                    "",
                    unreadable.totalBytes(),
                    List.of(unreadable.reason()),
                    unreadable.detail()));
        }
        findings.sort(Comparator.comparing(WorldClutterFinding::worldId));
        return findings;
    }
}
