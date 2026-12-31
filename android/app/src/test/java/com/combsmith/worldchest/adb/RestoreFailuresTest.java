package com.combsmith.worldchest.adb;

import com.combsmith.worldchest.domain.DeviceAccessException;

import org.junit.Test;

import java.io.IOException;

import static org.junit.Assert.assertSame;
import static org.junit.Assert.assertTrue;

public class RestoreFailuresTest {
    private static final String STAGED = "/sdcard/staged";

    private static DeviceAccessException lost() {
        return new ConnectionLostException("ADB shell command failed: Stream closed.", new IOException("x"));
    }

    @Test
    public void lostConnectionBeforeTheScriptSaysWorldsWereNotChanged() {
        String msg = RestoreFailures.describe(RestoreFailures.Stage.BEFORE_SCRIPT, lost(), STAGED).getMessage();
        assertTrue(msg, msg.startsWith("Lost contact with the device"));
        assertTrue(msg, msg.contains("your worlds were not changed"));
    }

    @Test
    public void lostConnectionDuringTheScriptSaysResultIsUnknown() {
        String msg = RestoreFailures.describe(RestoreFailures.Stage.DURING_SCRIPT, lost(), STAGED).getMessage();
        assertTrue(msg, msg.startsWith("Lost contact with the device"));
        assertTrue(msg, msg.contains("unknown") && msg.contains(STAGED));
    }

    @Test
    public void lostConnectionAfterTheScriptSaysItRanButWasNotChecked() {
        String msg = RestoreFailures.describe(RestoreFailures.Stage.AFTER_SCRIPT, lost(), STAGED).getMessage();
        assertTrue(msg, msg.startsWith("Lost contact with the device"));
        assertTrue(msg, msg.contains("ran, but it could not be checked"));
    }

    @Test
    public void aCommandThatRanKeepsItsOwnError() {
        DeviceAccessException failed = new DeviceAccessException("Remote push failed with exit code 1: x");
        for (RestoreFailures.Stage stage : RestoreFailures.Stage.values()) {
            assertSame(failed, RestoreFailures.describe(stage, failed, STAGED));
        }
    }

    @Test
    public void wordingIsNotRepeatedOnAnErrorThatAlreadyHasIt() {
        DeviceAccessException once = RestoreFailures.describe(RestoreFailures.Stage.BEFORE_SCRIPT, lost(), STAGED);
        assertSame(once, RestoreFailures.describe(RestoreFailures.Stage.DURING_SCRIPT, once, STAGED));
    }
}
