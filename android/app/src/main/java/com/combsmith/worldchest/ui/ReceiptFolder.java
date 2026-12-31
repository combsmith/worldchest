package com.combsmith.worldchest.ui;

/** Decides whether a restore's receipt may be written to the backup folder now selected. */
final class ReceiptFolder {
    private ReceiptFolder() {
    }

    /**
     * True when the receipt belongs in the selected folder. A restore noted without a folder
     * label may use any folder. No selected folder (null) never matches.
     */
    static boolean accepts(String entryVaultId, String selectedFolderLabel) {
        if (selectedFolderLabel == null) {
            return false;
        }
        return entryVaultId.isEmpty() || entryVaultId.equals(selectedFolderLabel);
    }
}
