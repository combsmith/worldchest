package com.combsmith.worldchest.ui;

import static org.junit.Assert.assertEquals;

import org.junit.Test;

public class ConsentFormTest {
    private final FakeFields fields = new FakeFields();
    private final ConsentForm form = new ConsentForm(fields);

    private static final class FakeFields implements ConsentForm.Fields {
        private String shown = "typed/false";
        private String status = "";

        @Override
        public void show(String guardianLabel, boolean confirmed) {
            shown = guardianLabel + "/" + confirmed;
        }

        @Override
        public void showStatus(String text) {
            status = text;
        }
    }

    @Test
    public void savedConsentFillsTheForm() {
        form.onFolderChanging();
        form.onFolderRead("Parent");
        assertEquals("Parent/true", fields.shown);
        assertEquals("Consent active for Parent", fields.status);
    }

    @Test
    public void aFolderWithoutConsentClearsTheOldFoldersAnswers() {
        form.onFolderRead("Parent");
        form.onFolderChanging();
        form.onFolderRead(null);
        assertEquals("/false", fields.shown);
        assertEquals("Folder ready. Save Step 1 parent consent.", fields.status);
    }

    @Test
    public void aFailedReadLeavesNoOldAnswersAndSaysSo() {
        form.onSaved("Parent");
        assertEquals("Consent saved for Parent", fields.status);
        form.onFolderChanging();
        form.onFolderReadFailed();
        assertEquals("/false", fields.shown);
        assertEquals("Saved consent can't be read. Choose the Step 2 folder again.", fields.status);
    }

    @Test
    public void answersTypedBeforeChoosingAFolderAreKept() {
        form.onFolderChanging();
        form.onFolderRead(null);
        assertEquals("typed/false", fields.shown);
    }
}
