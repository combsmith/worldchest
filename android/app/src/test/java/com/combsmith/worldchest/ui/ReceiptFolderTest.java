package com.combsmith.worldchest.ui;

import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

import org.junit.Test;

public class ReceiptFolderTest {
    @Test
    public void originalFolderReceivesTheReceipt() {
        assertTrue(ReceiptFolder.accepts("folder-a", "folder-a"));
    }

    @Test
    public void differentFolderDoesNot() {
        assertFalse(ReceiptFolder.accepts("folder-a", "folder-b"));
    }

    @Test
    public void noSelectedFolderDoesNot() {
        assertFalse(ReceiptFolder.accepts("folder-a", null));
        assertFalse(ReceiptFolder.accepts("", null));
    }

    @Test
    public void noteWithoutFolderLabelAcceptsAnyFolder() {
        assertTrue(ReceiptFolder.accepts("", "folder-b"));
    }
}
