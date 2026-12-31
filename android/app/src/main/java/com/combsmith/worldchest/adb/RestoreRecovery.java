package com.combsmith.worldchest.adb;

import com.combsmith.worldchest.domain.DeviceAccessException;

import java.util.function.Consumer;

/** Finds out how a restore ended when its result never arrived, and undoes one that stopped partway. */
public final class RestoreRecovery {
    public enum Outcome {
        /** No restore is waiting for a result. */
        NONE,
        RUNNING,
        /** The restored worlds are in place and verified. */
        RESTORED,
        /** The library is the one from before the restore. */
        UNCHANGED,
        /** The restore stopped partway, so the worlds in the game may be incomplete. */
        INTERRUPTED
    }

    /** {@code stagedPath} is where the previous library is kept, or null when there was none. */
    public record Result(Outcome outcome, RestoreJournal.Entry entry, String stagedPath) {
    }

    /** The commands recovery needs from the device. */
    public interface Device {
        AdbScripts.RestoreState inspectRestore(String tag);

        void undoRestore(String tag);

        /** Removes the restore's temporary files. Never touches worlds. */
        void forgetRestore(String tag);
    }

    private final RestoreJournal journal;
    private final Device device;

    public RestoreRecovery(RestoreJournal journal, Device device) {
        this.journal = journal;
        this.device = device;
    }

    /** Reads the state only. The entry stays until {@link #settle} is called. */
    public Result check() {
        RestoreJournal.Entry entry = journal.load();
        if (entry == null) {
            return new Result(Outcome.NONE, null, null);
        }
        String staged = AdbScripts.stagedPath(entry.tag());
        return switch (device.inspectRestore(entry.tag())) {
            case RUNNING -> new Result(Outcome.RUNNING, entry, staged);
            case RESTORED_KEPT_PREVIOUS -> new Result(Outcome.RESTORED, entry, staged);
            case RESTORED -> new Result(Outcome.RESTORED, entry, null);
            case UNCHANGED -> new Result(Outcome.UNCHANGED, entry, null);
            case INTERRUPTED -> new Result(Outcome.INTERRUPTED, entry, staged);
            case INTERRUPTED_NESTED ->
                    new Result(Outcome.INTERRUPTED, entry, AdbScripts.nestedPath(entry.tag()));
        };
    }

    /** Puts the device back to how it was before the restore. The entry stays if that fails. */
    public void undo(RestoreJournal.Entry entry) {
        Result now = check();
        if (now.outcome() != Outcome.INTERRUPTED || !now.entry().equals(entry)) {
            throw new DeviceAccessException(
                    "The last restore's state changed, so nothing was moved. Connect again to see it.");
        }
        device.undoRestore(entry.tag());
        settle(entry);
    }

    /** The result is known and handled: stop tracking the restore. False if the journal holds another entry. */
    public boolean settle(RestoreJournal.Entry entry) {
        // A late tap about an older restore must not stop tracking a newer one.
        if (!entry.equals(journal.load())) {
            return false;
        }
        journal.clear();
        device.forgetRestore(entry.tag());
        return true;
    }

    /**
     * Settles a restore whose worlds are verified and whose receipt is saved. A failure here is
     * only cleanup, so it is reported through {@code log} and never as a failed restore. Returns
     * true when the note is gone, false when it remains and the next connection will finish it.
     */
    public boolean settleCompleted(RestoreJournal.Entry entry, Consumer<String> log) {
        try {
            settle(entry);
        } catch (RuntimeException exc) {
            log.accept("The restore is complete; only the cleanup failed: " + exc.getMessage());
        }
        try {
            return !entry.equals(journal.load());
        } catch (RuntimeException unreadable) {
            return false;
        }
    }
}
