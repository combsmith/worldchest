package com.combsmith.worldchest.domain;

/** Minecraft Bedrock Android storage mode matching src/worldchest/domain/models.py. */
public enum StorageLocation {
    EXTERNAL("external"),
    APPLICATION("application"),
    UNKNOWN("unknown");

    private final String value;

    StorageLocation(String value) {
        this.value = value;
    }

    public String value() {
        return value;
    }
}
