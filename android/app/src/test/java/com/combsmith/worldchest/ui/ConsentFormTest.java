package com.combsmith.worldchest.ui;

import static org.junit.Assert.assertEquals;

import org.junit.Test;

public class ConsentFormTest {
    private final FakeFields fields = new FakeFields();
    private final ConsentForm form = new ConsentForm(fields);

    private static final class FakeFields implements ConsentForm.Fields {
        private String shown = "typed/false";

        @Override
        public void show(String guardianLabel, boolean confirmed) {
            shown = guardianLabel + "/" + confirmed;
        }
    }

    @Test
    public void savedConsentFillsTheForm() {
        form.showSaved("Parent");
        assertEquals("Parent/true", fields.shown);
    }

    @Test
    public void choosingAnotherFolderClearsTheOldFoldersAnswers() {
        form.showSaved("Parent");
        form.onFolderChanging();
        assertEquals("/false", fields.shown);
    }

    @Test
    public void aFolderWhoseConsentCannotBeReadLeavesTheFormEmpty() {
        form.markSaved();
        form.onFolderChanging();
        // The read then fails, so nothing else touches the form.
        assertEquals("/false", fields.shown);
    }

    @Test
    public void answersTypedBeforeChoosingAFolderAreKept() {
        form.onFolderChanging();
        assertEquals("typed/false", fields.shown);
    }
}
