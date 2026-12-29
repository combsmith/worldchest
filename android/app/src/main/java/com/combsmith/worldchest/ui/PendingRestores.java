package com.combsmith.worldchest.ui;

import java.util.concurrent.atomic.AtomicInteger;

/** Counts restores that were confirmed and have not ended, so Minecraft isn't opened meanwhile. */
final class PendingRestores {
    private final AtomicInteger pending = new AtomicInteger();

    /** Counts from now on. The returned task must be run exactly once. */
    Runnable track(Runnable restore) {
        pending.incrementAndGet();
        return () -> {
            try {
                restore.run();
            } finally {
                pending.decrementAndGet();
            }
        };
    }

    boolean any() {
        return pending.get() > 0;
    }
}
