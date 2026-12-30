package com.combsmith.worldchest.vault;

import java.util.Map;

/** Minimal document-tree operations backing SafTreeStorageTarget for Android SAF and tests. */
public interface DocumentNodeOps {
    record DocRef(String uri, String name, boolean isDirectory) {
    }

    DocRef root();

    Map<String, DocRef> listDir(DocRef dir);

    DocRef createDir(DocRef parent, String name);

    DocRef createFile(DocRef parent, String mimeType, String name);

    byte[] readDoc(DocRef file);

    /**
     * Reads at most maxBytes; returns null when the document is larger. Implementations should stop
     * reading as soon as the limit is exceeded instead of buffering the whole document.
     */
    default byte[] readDocBounded(DocRef file, long maxBytes) {
        byte[] data = readDoc(file);
        return data.length > maxBytes ? null : data;
    }

    void writeDocTruncate(DocRef file, byte[] bytes);

    default boolean deleteDoc(DocRef file) {
        return false;
    }
}
