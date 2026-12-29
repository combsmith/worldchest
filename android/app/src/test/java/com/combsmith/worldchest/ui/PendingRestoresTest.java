package com.combsmith.worldchest.ui;

import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertThrows;
import static org.junit.Assert.assertTrue;

import org.junit.Test;

public class PendingRestoresTest {
    private final PendingRestores restores = new PendingRestores();

    @Test
    public void pendingFromTheConfirmationUntilTheRestoreEnds() {
        assertFalse(restores.any());
        Runnable restore = restores.track(() -> assertTrue(restores.any()));
        assertTrue(restores.any());
        restore.run();
        assertFalse(restores.any());
    }

    @Test
    public void aQueuedSecondRestoreStaysPending() {
        Runnable first = restores.track(() -> { });
        Runnable second = restores.track(() -> { });
        first.run();
        assertTrue(restores.any());
        second.run();
        assertFalse(restores.any());
    }

    @Test
    public void aFailedRestoreIsNoLongerPending() {
        Runnable restore = restores.track(() -> {
            throw new IllegalStateException("failed");
        });
        assertThrows(IllegalStateException.class, restore::run);
        assertFalse(restores.any());
    }
}
