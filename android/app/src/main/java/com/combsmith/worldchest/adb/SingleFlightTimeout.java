package com.combsmith.worldchest.adb;

import com.combsmith.worldchest.domain.DeviceAccessException;

import java.util.concurrent.Callable;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.FutureTask;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;

/** Runs one blocking call at a time on a daemon thread and stops waiting after a timeout. */
final class SingleFlightTimeout {
    private final Object lock = new Object();
    private final String threadName;
    private final String stillRunningMessage;
    private final String timeoutMessage;
    private Thread worker;

    SingleFlightTimeout(String threadName, String stillRunningMessage, String timeoutMessage) {
        this.threadName = threadName;
        this.stillRunningMessage = stillRunningMessage;
        this.timeoutMessage = timeoutMessage;
    }

    boolean run(Callable<Boolean> call, long timeout, TimeUnit unit) {
        FutureTask<Boolean> task = new FutureTask<>(call);
        Thread thread = new Thread(task, threadName);
        thread.setDaemon(true);
        synchronized (lock) {
            // A stuck call can't be interrupted, so never start another behind it.
            if (worker != null && worker.isAlive()) {
                throw new DeviceAccessException(stillRunningMessage);
            }
            worker = thread;
            thread.start();
        }
        try {
            return task.get(timeout, unit);
        } catch (TimeoutException exc) {
            throw new DeviceAccessException(timeoutMessage, exc);
        } catch (ExecutionException exc) {
            throw new DeviceAccessException(exc.getCause().getMessage(), exc.getCause());
        } catch (InterruptedException exc) {
            Thread.currentThread().interrupt();
            throw new DeviceAccessException("Pairing was interrupted", exc);
        }
    }
}
