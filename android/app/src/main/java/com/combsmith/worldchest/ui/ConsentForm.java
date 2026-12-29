package com.combsmith.worldchest.ui;

/** Step 1's answers. Consent belongs to one folder, so saved answers never carry over to another. */
final class ConsentForm {

    interface Fields {
        void show(String guardianLabel, boolean confirmed);
    }

    private final Fields fields;
    private boolean showsSaved;

    ConsentForm(Fields fields) {
        this.fields = fields;
    }

    void showSaved(String guardianLabel) {
        fields.show(guardianLabel, true);
        showsSaved = true;
    }

    /** The answers on screen were just saved. */
    void markSaved() {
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
