package com.combsmith.worldchest.adb;

import com.combsmith.worldchest.domain.DeviceAccessException;

import java.io.Closeable;
import java.io.FilterInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.util.concurrent.ScheduledFuture;
import java.util.concurrent.ScheduledThreadPoolExecutor;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;

/**
 * Bounds how long each read may wait by closing the owning ADB stream when the deadline passes.
 *
 * <p>libadb-android 3.1.1's AdbStream.read() can wait forever once the peer closes with data still
 * queued (mPendingClose). Closing the stream from another thread is what releases that reader.
 */
final class IdleTimeoutInputStream extends FilterInputStream {
    private static final ScheduledThreadPoolExecutor WATCHDOG = newWatchdog();

    private final Closeable owner;
    private final long idleMillis;
    private long nextTimeoutMillis;

    IdleTimeoutInputStream(InputStream in, Closeable owner, long idleMillis) {
        this(in, owner, idleMillis, idleMillis);
    }

    /** firstReadMillis covers remote work done before any output, such as building an archive. */
    IdleTimeoutInputStream(InputStream in, Closeable owner, long firstReadMillis, long idleMillis) {
        super(in);
        if (firstReadMillis <= 0 || idleMillis <= 0) {
            throw new IllegalArgumentException("Read timeouts must be positive");
        }
        this.owner = owner;
        this.idleMillis = idleMillis;
        this.nextTimeoutMillis = firstReadMillis;
    }

    private static ScheduledThreadPoolExecutor newWatchdog() {
        ScheduledThreadPoolExecutor executor = new ScheduledThreadPoolExecutor(1, task -> {
            Thread thread = new Thread(task, "worldchest-adb-watchdog");
            thread.setDaemon(true);
            return thread;
        });
        executor.setRemoveOnCancelPolicy(true);
        return executor;
    }

    @Override
    public int read() throws IOException {
        byte[] single = new byte[1];
        int n;
        do {
            n = read(single, 0, 1);
        } while (n == 0);
        return n < 0 ? -1 : single[0] & 0xFF;
    }

    @Override
    public int read(byte[] buf, int off, int len) throws IOException {
        long timeoutMillis = nextTimeoutMillis;
        // Whoever sets this first decides the outcome. Future.cancel() cannot: it still succeeds
        // while the watchdog is inside close(), which would hide the timeout.
        AtomicBoolean settled = new AtomicBoolean();
        ScheduledFuture<?> deadline = WATCHDOG.schedule(() -> {
            if (settled.compareAndSet(false, true)) {
                owner.close();
            }
            return null;
        }, timeoutMillis, TimeUnit.MILLISECONDS);
        int n;
        try {
            n = in.read(buf, off, len);
        } catch (IOException exc) {
            if (!settled.compareAndSet(false, true)) {
                throw stalled(timeoutMillis, exc);
            }
            throw exc;
        } finally {
            deadline.cancel(false);
        }
        if (!settled.compareAndSet(false, true)) {
            throw stalled(timeoutMillis, null);
        }
        nextTimeoutMillis = idleMillis;
        return n;
    }

    private static DeviceAccessException stalled(long timeoutMillis, IOException cause) {
        return new DeviceAccessException(
                "The device stopped responding for " + TimeUnit.MILLISECONDS.toSeconds(timeoutMillis)
                        + " seconds. Reconnect Wireless Debugging and try again.", cause);
    }
}
