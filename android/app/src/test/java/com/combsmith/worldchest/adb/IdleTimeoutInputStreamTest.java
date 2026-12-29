package com.combsmith.worldchest.adb;

import com.combsmith.worldchest.domain.DeviceAccessException;

import org.junit.Test;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.Closeable;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.atomic.AtomicBoolean;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;
import static org.junit.Assert.fail;

public class IdleTimeoutInputStreamTest {

    /** Mimics libadb AdbStream: drains its bytes, then waits until close() releases the reader. */
    private static final class StallingStream extends InputStream {
        private final ByteArrayInputStream data;
        private boolean closed;

        StallingStream(String text) {
            data = new ByteArrayInputStream(text.getBytes(StandardCharsets.UTF_8));
        }

        @Override
        public int read() throws IOException {
            byte[] one = new byte[1];
            return read(one, 0, 1) < 0 ? -1 : one[0] & 0xFF;
        }

        @Override
        public synchronized int read(byte[] b, int off, int len) throws IOException {
            if (data.available() > 0) {
                return data.read(b, off, len);
            }
            while (!closed) {
                try {
                    wait();
                } catch (InterruptedException exc) {
                    throw new IOException(exc);
                }
            }
            throw new IOException("Stream closed.");
        }

        @Override
        public synchronized void close() {
            closed = true;
            notifyAll();
        }
    }

    @Test(timeout = 10_000)
    public void truncatedTarPullFailsInsteadOfWaitingForever() throws Exception {
        StallingStream remote = new StallingStream("WC_TAR_LEN:10240\nonly-a-few-bytes");
        try (IdleTimeoutInputStream in = new IdleTimeoutInputStream(remote, remote, 100L)) {
            AdbScripts.copyFramedTarToStream(in, new ByteArrayOutputStream(), 1L << 20);
            fail("Expected a stalled transfer to time out");
        } catch (DeviceAccessException expected) {
            assertTrue(expected.getMessage().contains("stopped responding"));
        }
    }

    @Test(timeout = 10_000)
    public void deadlineRestartsForEachReadAndNeverFiresBetweenReads() throws Exception {
        AtomicBoolean ownerClosed = new AtomicBoolean();
        InputStream slow = new InputStream() {
            private int remaining = 4;

            @Override
            public int read() throws IOException {
                try {
                    Thread.sleep(100L);
                } catch (InterruptedException exc) {
                    throw new IOException(exc);
                }
                return remaining-- > 0 ? 'x' : -1;
            }
        };
        try (IdleTimeoutInputStream in =
                     new IdleTimeoutInputStream(slow, () -> ownerClosed.set(true), 350L)) {
            for (int i = 0; i < 4; i++) {
                assertEquals('x', in.read());
            }
            Thread.sleep(500L);
            assertFalse(ownerClosed.get());
            assertEquals(-1, in.read());
        }
        assertFalse(ownerClosed.get());
    }

    @Test(timeout = 10_000)
    public void firstReadMayWaitLongerThanLaterReads() throws Exception {
        StallingStream remote = new StallingStream("ab");
        InputStream delayedStart = new InputStream() {
            private boolean started;

            @Override
            public int read() throws IOException {
                if (!started) {
                    started = true;
                    try {
                        Thread.sleep(300L);
                    } catch (InterruptedException exc) {
                        throw new IOException(exc);
                    }
                }
                return remote.read();
            }
        };
        try (IdleTimeoutInputStream in =
                     new IdleTimeoutInputStream(delayedStart, remote, 5_000L, 100L)) {
            assertEquals('a', in.read());
            assertEquals('b', in.read());
            in.read();
            fail("Expected the later read to use the short deadline");
        } catch (DeviceAccessException expected) {
            assertTrue(expected.getMessage().contains("stopped responding"));
        }
    }

    @Test(timeout = 10_000)
    public void timeoutIsReportedEvenWhileTheWatchdogIsStillClosing() throws Exception {
        StallingStream remote = new StallingStream("");
        CountDownLatch readFinished = new CountDownLatch(1);
        CountDownLatch closeFinished = new CountDownLatch(1);
        // Releases the reader first and only returns from close() later, as a real socket may.
        Closeable slowToClose = () -> {
            remote.close();
            try {
                readFinished.await();
            } catch (InterruptedException exc) {
                throw new IOException(exc);
            } finally {
                closeFinished.countDown();
            }
        };
        try {
            new IdleTimeoutInputStream(remote, slowToClose, 100L).read();
            fail("Expected a stalled read to time out");
        } catch (DeviceAccessException expected) {
            assertTrue(expected.getMessage().contains("stopped responding"));
        } finally {
            readFinished.countDown();
            // The watchdog thread is shared, so free it for the other tests.
            closeFinished.await();
        }
    }

    @Test
    public void rejectsNonPositiveTimeout() {
        InputStream empty = new ByteArrayInputStream(new byte[0]);
        try {
            new IdleTimeoutInputStream(empty, empty, 0L);
            fail("Expected non-positive timeout to be rejected");
        } catch (IllegalArgumentException expected) {
            assertTrue(expected.getMessage().contains("positive"));
        }
    }
}
