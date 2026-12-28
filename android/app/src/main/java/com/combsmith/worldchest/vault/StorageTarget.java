package com.combsmith.worldchest.vault;

import java.util.List;

/** Pluggable storage backend for WorldChest v1 vault layouts (JVM file or Android SAF). */
public interface StorageTarget {
    String getDisplayLabel();

    boolean exists(String relativeVaultPath);

    byte[] readBytes(String relativeVaultPath);

    void writeImmutableBytes(String relativeVaultPath, byte[] data);

    void writeMutableBytes(String relativeVaultPath, byte[] data);

    List<String> listChildren(String relativeDirPath);

    default void invalidateCache() {
    }
}
