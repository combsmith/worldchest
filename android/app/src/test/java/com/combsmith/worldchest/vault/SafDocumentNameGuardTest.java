package com.combsmith.worldchest.vault;

import com.combsmith.worldchest.domain.WorldChestException;

import org.junit.Test;

import java.io.FileNotFoundException;
import java.util.concurrent.atomic.AtomicInteger;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertTrue;
import static org.junit.Assert.fail;

public class SafDocumentNameGuardTest {

    @Test
    public void exactNameIsAcceptedAndDocumentIsKept() {
        AtomicInteger deletes = new AtomicInteger();
        assertEquals("vault.json", SafDocumentNameGuard.requireExactName(
                "vault.json", "vault.json", () -> deletes.incrementAndGet() > 0));
        assertEquals(0, deletes.get());
    }

    @Test
    public void unavailableNameFallsBackToRequestedNameAndDocumentIsKept() {
        AtomicInteger deletes = new AtomicInteger();
        assertEquals("vault.json", SafDocumentNameGuard.requireExactName(
                "vault.json", null, () -> deletes.incrementAndGet() > 0));
        assertEquals("vault.json", SafDocumentNameGuard.requireExactName(
                "vault.json", "", () -> deletes.incrementAndGet() > 0));
        assertEquals(0, deletes.get());
    }

    @Test
    public void suffixedDocumentIsDeletedAndRejected() {
        AtomicInteger deletes = new AtomicInteger();
        try {
            SafDocumentNameGuard.requireExactName(
                    "vault.json", "vault (1).json", () -> deletes.incrementAndGet() > 0);
            fail("Expected suffixed document to be rejected");
        } catch (WorldChestException expected) {
            assertTrue(expected.getMessage().contains("vault (1).json"));
            assertTrue(!expected.getMessage().contains("could not be removed"));
        }
        assertEquals(1, deletes.get());
    }

    @Test
    public void failedCleanupIsReportedByRefusalOrException() {
        try {
            SafDocumentNameGuard.requireExactName("vault.json", "vault (1).json", () -> false);
            fail("Expected suffixed document to be rejected");
        } catch (WorldChestException expected) {
            assertTrue(expected.getMessage().contains("could not be removed"));
        }
        try {
            SafDocumentNameGuard.requireExactName("vault.json", "vault (1).json", () -> {
                throw new FileNotFoundException("gone");
            });
            fail("Expected suffixed document to be rejected");
        } catch (WorldChestException expected) {
            assertTrue(expected.getMessage().contains("could not be removed"));
            assertTrue(expected.getCause() instanceof FileNotFoundException);
        }
    }
}
