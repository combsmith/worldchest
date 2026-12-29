package com.combsmith.worldchest.ui;

/** Step 1's answers. Consent belongs to one folder, so saved answers never carry over to another. */
final class ConsentForm {

    interface Fields {
        void show(String guardianLabel, boolean confirmed);

        void showStatus(String status);
    }

    private final Fields fields;
    private boolean showsSaved;

    ConsentForm(Fields fields) {
        this.fields = fields;
    }

    /** The new folder was read. The label is null when it holds no active consent. */
    void onFolderRead(String savedGuardianLabel) {
        if (savedGuardianLabel == null) {
            fields.showStatus("Folder ready. Save Step 1 parent consent.");
            return;
        }
        fields.show(savedGuardianLabel, true);
        fields.showStatus("Consent active for " + savedGuardianLabel);
        showsSaved = true;
    }

    void onFolderReadFailed() {
        fields.showStatus("Saved consent can't be read. Choose the Step 2 folder again.");
    }

    /** The answers on screen were just saved. */
    void onSaved(String guardianLabel) {
        fields.showStatus("Consent saved for " + guardianLabel);
        showsSaved = true;
    }

    /** Call before reading the new folder. Answers not saved yet are kept for it. */
    void onFolderChanging() {
        if (showsSaved) {
            fields.show("", false);
            showsSaved = false;
        }
    }
}
