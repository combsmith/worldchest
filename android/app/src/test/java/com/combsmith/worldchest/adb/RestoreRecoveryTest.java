package com.combsmith.worldchest.adb;

import com.combsmith.worldchest.domain.DeviceAccessException;

import org.junit.Before;
import org.junit.Test;

import java.io.File;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.ArrayList;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertThrows;
import static org.junit.Assert.assertTrue;

public class RestoreRecoveryTest {
    private static final RestoreJournal.Entry ENTRY = new RestoreJournal.Entry(
            "tag1", "snap-1", "SM-S901U", "1.26.71", List.of("-HMER0M9SSU=", "w=2"));

    private File dir;
    private RestoreJournal journal;
    private FakeDevice device;
    private RestoreRecovery recovery;

    private static final class FakeDevice implements RestoreRecovery.Device {
        AdbScripts.RestoreState state = AdbScripts.RestoreState.UNCHANGED;
        boolean undoFails;
        final List<String> calls = new ArrayList<>();

        @Override
        public AdbScripts.RestoreState inspectRestore(String tag) {
            calls.add("inspect " + tag);
            return state;
        }

        @Override
        public void undoRestore(String tag) {
            calls.add("undo " + tag);
            if (undoFails) {
                throw new DeviceAccessException("undo failed");
            }
        }

        @Override
        public void forgetRestore(String tag) {
            calls.add("forget " + tag);
        }
    }

    @Before
    public void setUp() throws IOException {
        dir = Files.createTempDirectory("wc-journal").toFile();
        journal = new RestoreJournal(dir);
        device = new FakeDevice();
        recovery = new RestoreRecovery(journal, device);
    }

    @Test
    public void aNoteWithAnInvalidTagIsReportedAsUnreadable() throws IOException {
        Files.write(new File(dir, "pending-restore.properties").toPath(), "tag=../../x\n".getBytes(StandardCharsets.UTF_8));
        assertThrows(DeviceAccessException.class, () -> journal.load());
    }

    @Test
    public void aNoteWithoutATagIsReportedAsUnreadable() throws IOException {
        Files.write(new File(dir, "pending-restore.properties").toPath(), "snapshot_id=s\n".getBytes(StandardCharsets.UTF_8));
        assertThrows(DeviceAccessException.class, () -> journal.load());
    }

    @Test
    public void withoutAStartedRestoreTheDeviceIsNotAsked() {
        assertEquals(RestoreRecovery.Outcome.NONE, recovery.check().outcome());
        assertTrue(device.calls.isEmpty());
    }

    @Test
    public void entrySurvivesAnAppRestartUntilSettled() {
        journal.save(ENTRY);
        RestoreJournal reopened = new RestoreJournal(dir);
        assertTrue(reopened.hasEntry());
        assertEquals(ENTRY, reopened.load());

        assertTrue(recovery.settle(ENTRY));

        assertFalse(reopened.hasEntry());
        assertNull(reopened.load());
        assertEquals(List.of("forget tag1"), device.calls);
    }

    @Test
    public void everyDeviceStateIsReportedAndKeepsTheEntry() {
        journal.save(ENTRY);
        String staged = AdbScripts.stagedPath("tag1");
        Object[][] cases = {
                {AdbScripts.RestoreState.RUNNING, RestoreRecovery.Outcome.RUNNING, staged},
                {AdbScripts.RestoreState.RESTORED_KEPT_PREVIOUS, RestoreRecovery.Outcome.RESTORED, staged},
                {AdbScripts.RestoreState.RESTORED, RestoreRecovery.Outcome.RESTORED, null},
                {AdbScripts.RestoreState.UNCHANGED, RestoreRecovery.Outcome.UNCHANGED, null},
                {AdbScripts.RestoreState.INTERRUPTED, RestoreRecovery.Outcome.INTERRUPTED, staged},
                {AdbScripts.RestoreState.INTERRUPTED_NESTED, RestoreRecovery.Outcome.INTERRUPTED,
                        AdbScripts.nestedPath("tag1")},
        };
        for (Object[] c : cases) {
            device.state = (AdbScripts.RestoreState) c[0];
            RestoreRecovery.Result result = recovery.check();
            assertEquals(c[1], result.outcome());
            assertEquals(ENTRY, result.entry());
            assertEquals(c[2], result.stagedPath());
            assertTrue(journal.hasEntry());
        }
    }

    @Test
    public void settlingAnOlderRestoreLeavesANewerEntryTracked() {
        RestoreJournal.Entry newer = new RestoreJournal.Entry(
                "tag2", "snap-2", "SM-S901U", "1.26.71", List.of("w=2"));
        journal.save(newer);

        assertFalse(recovery.settle(ENTRY));

        assertEquals(newer, journal.load());
        assertTrue(device.calls.isEmpty());
    }

    @Test
    public void undoRunsOnlyWhileTheRestoreIsStillInterrupted() {
        journal.save(ENTRY);
        device.state = AdbScripts.RestoreState.RESTORED_KEPT_PREVIOUS;
        assertThrows(DeviceAccessException.class, () -> recovery.undo(ENTRY));
        assertFalse(device.calls.contains("undo tag1"));

        device.state = AdbScripts.RestoreState.INTERRUPTED;
        recovery.undo(ENTRY);
        assertTrue(device.calls.contains("undo tag1"));
        assertFalse(journal.hasEntry());
    }

    @Test
    public void failedUndoCanBeTriedAgain() {
        journal.save(ENTRY);
        device.state = AdbScripts.RestoreState.INTERRUPTED;
        device.undoFails = true;

        assertThrows(DeviceAccessException.class, () -> recovery.undo(ENTRY));

        assertEquals(ENTRY, journal.load());
        assertFalse(device.calls.contains("forget tag1"));
    }

    @Test
    public void damagedEntryIsReportedInsteadOfIgnored() throws IOException {
        Files.write(new File(dir, "pending-restore.properties").toPath(),
                "tag=../../x\n".getBytes(StandardCharsets.UTF_8));
        assertThrows(RuntimeException.class, () -> recovery.check());
        assertTrue(device.calls.isEmpty());
    }

    @Test
    public void entryKeepsTheBackupFolderItWasStartedFor() {
        RestoreJournal.Entry withVault = new RestoreJournal.Entry(
                "tag1", "snap-1", "SM-S901U", "1.26.71", List.of("w=2"), "content://vault/a");
        journal.save(withVault);

        assertEquals("content://vault/a", journal.load().vaultId());
        assertEquals("", ENTRY.vaultId());
    }
}
