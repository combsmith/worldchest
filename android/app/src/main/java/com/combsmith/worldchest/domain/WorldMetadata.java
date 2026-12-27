package com.combsmith.worldchest.domain;

/** Metadata extracted from a single Bedrock world directory matching snapshot.v1.json. */
public record WorldMetadata(
        String worldId,
        String levelName,
        BedrockVersion minCompatibleVersion,
        BedrockVersion lastOpenedVersion,
        Long lastPlayedEpoch,
        GameMode gameMode,
        long totalBytes,
        int fileCount,
        int ldbFileCount,
        boolean isDefaultMyWorld,
        boolean hasExperimentalFlags) {

    public WorldMetadata {
        if (worldId == null || worldId.trim().isEmpty()) {
            throw new IllegalArgumentException("Field 'world_id' must be a non-empty string");
        }
        if (levelName == null) {
            throw new IllegalArgumentException("Field 'level_name' must not be null");
        }
        if (gameMode == null) {
            throw new IllegalArgumentException("Field 'game_mode' must not be null");
        }
        if (totalBytes < 0 || fileCount < 0 || ldbFileCount < 0) {
            throw new IllegalArgumentException("World counts and byte totals must be non-negative");
        }
    }
}
