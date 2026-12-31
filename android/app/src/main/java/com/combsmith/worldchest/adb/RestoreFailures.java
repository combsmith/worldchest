package com.combsmith.worldchest.adb;

import com.combsmith.worldchest.domain.DeviceAccessException;

/** Chooses the message a user sees when a restore fails, so a dropped connection reads the same everywhere. */
public final class RestoreFailures {
    /** Where in the restore the connection was lost. */
    public enum Stage {
        /** Before the restore script started: the worlds were not changed. */
        BEFORE_SCRIPT,
        /** While the script ran: its result is unknown. */
        DURING_SCRIPT,
        /** After the script succeeded: the restore ran but could not be checked. */
        AFTER_SCRIPT
    }

    private RestoreFailures() {
    }

    /**
     * The error to raise for {@code failure} at {@code stage}. A real connection loss gets the
     * "Lost contact with the device" wording plus what is known at that stage. Any other failure,
     * including a command that ran and returned a nonzero exit code, is returned unchanged, and
     * so is a failure that already carries the wording.
     */
    public static DeviceAccessException describe(
            Stage stage, DeviceAccessException failure, String stagedPath) {
        if (!(failure instanceof ConnectionLostException)) {
            return failure;
        }
        String known = switch (stage) {
            case BEFORE_SCRIPT -> "The restore had not started, so your worlds were not changed.";
            case DURING_SCRIPT -> "Its result is unknown. The previous worlds are either still in place or kept at "
                    + stagedPath + ".";
            case AFTER_SCRIPT -> "The restore ran, but it could not be checked.";
        };
        return new DeviceAccessException("Lost contact with the device. " + known, failure);
    }
}
