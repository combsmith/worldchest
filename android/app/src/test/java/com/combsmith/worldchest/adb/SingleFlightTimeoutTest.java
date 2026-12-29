package com.combsmith.worldchest.adb;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertTrue;
import static org.junit.Assert.assertThrows;

import com.combsmith.worldchest.domain.DeviceAccessException;

import org.junit.Test;

import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;

public class SingleFlightTimeoutTest {
    private static SingleFlightTimeout newGuard() {
        return new SingleFlightTimeout("test-worker", "still waiting", "no answer");
    }

    @Test
    public void retryWhileFirstWorkerIsStuckStartsNoSecondWorker() throws Exception {
        SingleFlightTimeout guard = newGuard();
        CountDownLatch release = new CountDownLatch(1);
        CountDownLatch started = new CountDownLatch(1);
        AtomicInteger starts = new AtomicInteger();

        DeviceAccessException timeout = assertThrows(DeviceAccessException.class, () ->
                guard.run(() -> {
                    starts.incrementAndGet();
                    started.countDown();
                    release.await();
                    return true;
                }, 50, TimeUnit.MILLISECONDS));
        assertEquals("no answer", timeout.getMessage());
        assertTrue(started.await(1, TimeUnit.SECONDS));

        DeviceAccessException retry = assertThrows(DeviceAccessException.class, () ->
                guard.run(() -> {
                    starts.incrementAndGet();
                    return true;
                }, 50, TimeUnit.MILLISECONDS));
        assertEquals("still waiting", retry.getMessage());
        assertEquals(1, starts.get());

        release.countDown();
    }

    @Test
    public void laterRetryStartsOnceTheFirstWorkerFinished() throws Exception {
        SingleFlightTimeout guard = newGuard();
        CountDownLatch release = new CountDownLatch(1);
        assertThrows(DeviceAccessException.class, () ->
                guard.run(() -> {
                    release.await();
                    return true;
                }, 50, TimeUnit.MILLISECONDS));
        release.countDown();

        boolean result = false;
        long deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(5);
        while (System.nanoTime() < deadline) {
            try {
                result = guard.run(() -> true, 1, TimeUnit.SECONDS);
                break;
            } catch (DeviceAccessException exc) {
                if (!"still waiting".equals(exc.getMessage())) {
                    throw exc;
                }
                Thread.sleep(10);
            }
        }
        assertTrue(result);
    }

    @Test
    public void workerFailureKeepsItsMessage() {
        SingleFlightTimeout guard = newGuard();
        DeviceAccessException exc = assertThrows(DeviceAccessException.class, () ->
                guard.run(() -> {
                    throw new IllegalStateException("bad code");
                }, 1, TimeUnit.SECONDS));
        assertEquals("bad code", exc.getMessage());
    }
}
