package com.combsmith.worldchest.vault;

import com.combsmith.worldchest.domain.WorldChestException;

import java.io.IOException;

/** Rejects documents that a SAF provider renamed, such as "vault (1).json", when creating them. */
final class SafDocumentNameGuard {
    /** Deletes the wrongly named document; returns false when the provider refuses. */
    interface Cleanup {
        boolean delete() throws IOException;
    }

    private SafDocumentNameGuard() {
    }

    /**
     * Returns the name to track. A provider that reports no name is trusted to have used the
     * requested one; a different name is deleted and rejected.
     */
    static String requireExactName(String requested, String actual, Cleanup cleanup) {
        if (actual == null || actual.isEmpty() || requested.equals(actual)) {
            return requested;
        }
        String message = "SAF provider created suffixed document '" + actual
                + "' instead of '" + requested + "'";
        boolean deleted;
        try {
            deleted = cleanup.delete();
        } catch (IOException | RuntimeException exc) {
            throw new WorldChestException(message + "; the extra document could not be removed", exc);
        }
        if (!deleted) {
            throw new WorldChestException(message + "; the extra document could not be removed");
        }
        throw new WorldChestException(message);
    }
}
