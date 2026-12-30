package com.combsmith.worldchest.adb;

import com.combsmith.worldchest.domain.BedrockVersion;
import com.combsmith.worldchest.domain.DeviceAccessException;
import com.combsmith.worldchest.domain.StorageLocation;
import com.combsmith.worldchest.domain.UnsafeArchiveException;

import org.apache.commons.compress.archivers.tar.TarArchiveEntry;
import org.apache.commons.compress.archivers.tar.TarArchiveOutputStream;
import org.junit.Test;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.List;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Set;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;
import static org.junit.Assert.fail;

public class AdbScriptsTest {

    @Test
    public void parsesDumpsysAndClassifiesStorageLocation() {
        String dumpsys = "Package [com.mojang.minecraftpe] (deadbeef):\n"
                + "  versionName=1.26.71.1\n"
                + "  flags=[ HAS_CODE ALLOW_CLEAR_USER_DATA ALLOW_BACKUP ]\n"
                + "  dataExtractionRules=null\n";
        AdbScripts.DumpsysInfo info = AdbScripts.parseDumpsysPackage(dumpsys);
        assertTrue(info.installed());
        assertEquals(BedrockVersion.parse("1.26.71.1"), info.version());
        assertTrue(Boolean.TRUE.equals(info.allowBackup()));

        AdbScripts.WorldsProbe ext = AdbScripts.classifyWorldsProbe(0, "-HMER0M9SSU=\nrqci3DSTAGU=\n", "");
        assertEquals(StorageLocation.EXTERNAL, ext.storageLocation());
        assertEquals(2, ext.worldIds().size());

        AdbScripts.WorldsProbe app = AdbScripts.classifyWorldsProbe(
                1, "", "ls: /sdcard/.../minecraftWorlds: No such file or directory");
        assertEquals(StorageLocation.APPLICATION, app.storageLocation());
        assertTrue(app.warning().contains("does not move"));
    }

    @Test
    public void extractTarStreamFiltersUnsafeFilesAndRejectsSymlinksAndTraversal() throws Exception {
        ByteArrayOutputStream tarOut = new ByteArrayOutputStream();
        try (TarArchiveOutputStream tos = new TarArchiveOutputStream(tarOut)) {
            addTarFile(tos, "./minecraftWorlds/-HMER0M9SSU=/level.dat", new byte[]{1, 2, 3});
            addTarFile(tos, "./minecraftpe/options.txt", new byte[]{9});
            addTarFile(tos, "./minecraftWorlds/-HMER0M9SSU=/db/LOCK", new byte[]{8});
        }
        Map<String, byte[]> files = AdbScripts.extractTarStream(
                new ByteArrayInputStream(tarOut.toByteArray()), false, 1024 * 1024);
        assertEquals(Set.of("minecraftWorlds/-HMER0M9SSU=/level.dat"), files.keySet());

        ByteArrayOutputStream badTar = new ByteArrayOutputStream();
        try (TarArchiveOutputStream tos = new TarArchiveOutputStream(badTar)) {
            TarArchiveEntry symlink = new TarArchiveEntry("./minecraftWorlds/w1/evil", TarArchiveEntry.LF_SYMLINK);
            symlink.setLinkName("/etc/passwd");
            tos.putArchiveEntry(symlink);
            tos.closeArchiveEntry();
        }
        try {
            AdbScripts.extractTarStream(new ByteArrayInputStream(badTar.toByteArray()), false, 1024 * 1024);
            fail("Expected UnsafeArchiveException on symlink entry");
        } catch (UnsafeArchiveException expected) {
            assertTrue(expected.getMessage().toLowerCase().contains("link"));
        }
    }

    @Test
    public void buildsRestoreTarGzAndStageScriptWithLeadingHyphenSafety() throws Exception {
        Map<String, byte[]> payload = new LinkedHashMap<>();
        payload.put("minecraftWorlds/-HMER0M9SSU=/level.dat", "lvl".getBytes(StandardCharsets.UTF_8));
        AdbScripts.RestoreBundle bundle = AdbScripts.buildRestoreTarGz(payload);
        assertTrue(bundle.tarGzBytes().length > 0);
        assertEquals(Set.of("-HMER0M9SSU="), bundle.worldIds());

        String script = AdbScripts.buildStageAndRestoreScript(
                "20261227T150000Z-abc123", bundle.worldIds(), true);
        assertTrue(script.contains("games_pre_worldchest_20261227T150000Z-abc123"));
        assertTrue(script.contains("WORLDCHEST_STAGED=1"));
        assertTrue(script.contains("cp -R --"));
        assertTrue(script.contains("'-HMER0M9SSU='"));
        assertTrue(script.contains("chmod -R g+rwX"));
        assertFalse(script.contains("rm -rf"));
    }

    @Test
    public void readsExactFramedTarBytesWithoutCallingReadPastPayloadEnd() throws Exception {
        byte[] payload = "0123456789abcdef".getBytes(StandardCharsets.UTF_8);
        String header = "WC_TAR_LEN:" + payload.length + "\n";
        byte[] framed = new byte[header.length() + payload.length];
        System.arraycopy(header.getBytes(StandardCharsets.UTF_8), 0, framed, 0, header.length());
        System.arraycopy(payload, 0, framed, header.length(), payload.length);

        InputStream guardStream = new InputStream() {
            int pos = 0;

            @Override
            public int read() throws IOException {
                if (pos >= framed.length) {
                    throw new AssertionError("read() called past exact framed payload end");
                }
                return framed[pos++] & 0xFF;
            }

            @Override
            public int read(byte[] b, int off, int len) throws IOException {
                if (pos >= framed.length) {
                    throw new AssertionError("read() called past exact framed payload end");
                }
                int count = Math.min(len, framed.length - pos);
                System.arraycopy(framed, pos, b, off, count);
                pos += count;
                return count;
            }
        };
        byte[] actual = AdbScripts.readFramedTarBytes(guardStream, 1024);
        assertEquals("0123456789abcdef", new String(actual, StandardCharsets.UTF_8));
        assertTrue(AdbScripts.buildFramedPullTarCommand().contains("WC_TAR_LEN:"));
    }

    @Test
    public void streamsFramedTarToDiskAndCanonicalizesWorldPrefix() throws Exception {
        ByteArrayOutputStream tarOut = new ByteArrayOutputStream();
        try (TarArchiveOutputStream tos = new TarArchiveOutputStream(tarOut)) {
            addTarFile(tos, "./MinecraftWorlds/w1/level.dat", new byte[]{1, 2, 3});
            addTarFile(tos, "./minecraftpe/options.txt", new byte[]{9});
        }
        byte[] tar = tarOut.toByteArray();
        byte[] header = ("WC_TAR_LEN:" + tar.length + "\n").getBytes(StandardCharsets.UTF_8);
        byte[] framed = new byte[header.length + tar.length];
        System.arraycopy(header, 0, framed, 0, header.length);
        System.arraycopy(tar, 0, framed, header.length, tar.length);

        ByteArrayOutputStream copied = new ByteArrayOutputStream();
        long n = AdbScripts.copyFramedTarToStream(new ByteArrayInputStream(framed), copied, 1L << 20);
        assertEquals(tar.length, n);

        File outDir = java.nio.file.Files.createTempDirectory("wc-extract").toFile();
        List<String> paths = AdbScripts.extractTarStreamToDirectory(
                new ByteArrayInputStream(copied.toByteArray()), outDir, false, 1L << 20);
        assertEquals(List.of("minecraftWorlds/w1/level.dat"), paths);
        assertTrue(new File(outDir, "minecraftWorlds/w1/level.dat").isFile());
        assertFalse(new File(outDir, "minecraftpe/options.txt").exists());
        assertTrue(AdbScripts.buildFramedPullTarCommand().contains("umask 077"));
        assertTrue(AdbScripts.buildFramedPullTarCommand().contains("2>/dev/null"));
        Files.walk(outDir.toPath()).sorted(java.util.Comparator.reverseOrder())
                .forEach(p -> p.toFile().delete());
    }

    @Test
    public void classifiesMinecraftProcessProbe() {
        assertTrue(AdbScripts.isMinecraftRunning(0, "12345\n"));
        assertTrue(AdbScripts.isMinecraftRunning(0, "12345 23456"));
        assertFalse(AdbScripts.isMinecraftRunning(1, ""));
        assertTrue(AdbScripts.buildMinecraftPidCommand().contains("pidof 'com.mojang.minecraftpe'"));
        for (int code : new int[]{0, 1, 127}) {
            String output = code == 0 ? "" : "pidof: not found";
            try {
                AdbScripts.isMinecraftRunning(code, output);
                fail("Expected an unreadable process probe to be rejected, exit " + code);
            } catch (DeviceAccessException expected) {
                assertTrue(expected.getMessage().contains("Minecraft"));
            }
        }
    }

    /** Runs the generated restore script with device paths mapped into a temporary directory. */
    private static String runRestoreScript(java.nio.file.Path root, byte[] tarGz, String tag, int expectedExit)
            throws Exception {
        return runRestoreScript(root, tarGz, tag, expectedExit, "");
    }

    private static String runRestoreScript(
            java.nio.file.Path root, byte[] tarGz, String tag, int expectedExit, String redirect)
            throws Exception {
        return runRestoreScript(root, tarGz, tag, expectedExit, redirect, Files.createDirectories(root.resolve("bin")));
    }

    /** Commands in {@code bin} replace the real ones, so a test can act in the middle of the script. */
    private static String runRestoreScript(
            java.nio.file.Path root, byte[] tarGz, String tag, int expectedExit, String redirect,
            java.nio.file.Path bin) throws Exception {
        java.nio.file.Path tmp = Files.createDirectories(root.resolve("tmp"));
        Files.write(tmp.resolve("worldchest-restore-" + tag + ".tar.gz"), tarGz);
        String script = AdbScripts.buildStageAndRestoreScript(tag, Set.of("w1"), false)
                .replace(AdbScripts.REMOTE_FILES_DIR, root.resolve("files").toString())
                .replace(AdbScripts.REMOTE_TMP_DIR, tmp.toString());
        ProcessBuilder builder = new ProcessBuilder("/bin/sh", "-c", "(\n" + script + "\n)" + redirect)
                .redirectErrorStream(true);
        builder.environment().put("PATH", bin + File.pathSeparator + System.getenv("PATH"));
        Process process = builder.start();
        String output = new String(process.getInputStream().readAllBytes(), StandardCharsets.UTF_8);
        assertEquals(output, expectedExit, process.waitFor());
        assertFalse("the pushed world archive must not be left behind",
                Files.exists(tmp.resolve("worldchest-restore-" + tag + ".tar.gz")));
        return output;
    }

    @Test
    public void failedRestorePutsOriginalLibraryBack() throws Exception {
        java.nio.file.Path root = Files.createTempDirectory("wc-restore");
        java.nio.file.Path world = root.resolve("files/games/com.mojang/minecraftWorlds/old/level.dat");
        Files.createDirectories(world.getParent());
        Files.write(world, "original".getBytes(StandardCharsets.UTF_8));

        String output = runRestoreScript(root, "not a tar".getBytes(StandardCharsets.UTF_8), "bad1", 1);

        assertTrue(output, AdbScripts.parseRolledBackMarker(output));
        assertEquals("original", new String(Files.readAllBytes(world), StandardCharsets.UTF_8));
        assertFalse(Files.exists(root.resolve("files/games_pre_worldchest_bad1")));
    }

    /** Makes Minecraft recreate its games folder just before the library is moved back. */
    private static java.nio.file.Path recreateGamesBeforeMoveBack(java.nio.file.Path root, boolean blockMoveOut)
            throws Exception {
        java.nio.file.Path bin = Files.createDirectories(root.resolve("bin"));
        java.nio.file.Path mv = bin.resolve("mv");
        String games = root.resolve("files/games").toString();
        writeText(mv, "#!/bin/sh\n"
                + "case \"$1>$2\" in\n"
                + "*games_pre_worldchest_*\">" + games + "\") mkdir -p '" + games + "';;\n"
                + "'" + games + "/games_pre_'*) " + (blockMoveOut ? "exit 1" : ":") + ";;\n"
                + "esac\n"
                + "exec /bin/mv \"$@\"\n");
        assertTrue(mv.toFile().setExecutable(true));
        return bin;
    }

    @Test
    public void rollbackNeverNestsTheLibraryWhenMinecraftRecreatesItsFolder() throws Exception {
        java.nio.file.Path root = Files.createTempDirectory("wc-restore");
        java.nio.file.Path old = root.resolve("files/games/com.mojang/minecraftWorlds/old/level.dat");
        Files.createDirectories(old.getParent());
        writeText(old, "original");

        String output = runRestoreScript(root, "not a tar".getBytes(StandardCharsets.UTF_8), "race1", 1, "",
                recreateGamesBeforeMoveBack(root, false));

        assertFalse(output, AdbScripts.parseRolledBackMarker(output));
        assertFalse(Files.exists(root.resolve("files/games/games_pre_worldchest_race1")));
        assertEquals("original", readText(
                root.resolve("files/games_pre_worldchest_race1/com.mojang/minecraftWorlds/old/level.dat")));
        assertTrue(AdbScripts.describeFailedRestore(output, "race1")
                .contains(AdbScripts.REMOTE_FILES_DIR + "/games_pre_worldchest_race1"));
    }

    @Test
    public void failedRollbackNamesTheNestedFolderWhenTheLibraryCannotBeMovedOut() throws Exception {
        java.nio.file.Path root = Files.createTempDirectory("wc-restore");
        java.nio.file.Path old = root.resolve("files/games/com.mojang/minecraftWorlds/old/level.dat");
        Files.createDirectories(old.getParent());
        writeText(old, "original");

        String output = runRestoreScript(root, "not a tar".getBytes(StandardCharsets.UTF_8), "race2", 1, "",
                recreateGamesBeforeMoveBack(root, true));

        assertTrue(Files.exists(root.resolve("files/games/games_pre_worldchest_race2")));
        assertTrue(AdbScripts.describeFailedRestore(output, "race2")
                .contains(AdbScripts.REMOTE_GAMES_DIR + "/games_pre_worldchest_race2"));
    }

    @Test
    public void failedRestoreWithoutPriorLibraryLeavesNoPartialLibrary() throws Exception {
        java.nio.file.Path root = Files.createTempDirectory("wc-restore");
        Files.createDirectories(root.resolve("files"));

        String output = runRestoreScript(root, "not a tar".getBytes(StandardCharsets.UTF_8), "bad2", 1);

        assertTrue(output, AdbScripts.parseRolledBackMarker(output));
        assertFalse(Files.exists(root.resolve("files/games")));
    }

    @Test
    public void restoreAndRollbackStillRunWhenOutputIsLostAfterStaging() throws Exception {
        // A dropped ADB connection makes every write to stdout and stderr fail.
        String lostOutput = " >&- 2>&-";
        java.nio.file.Path root = Files.createTempDirectory("wc-restore");
        java.nio.file.Path old = root.resolve("files/games/com.mojang/minecraftWorlds/old/level.dat");
        Files.createDirectories(old.getParent());
        Files.write(old, "original".getBytes(StandardCharsets.UTF_8));

        runRestoreScript(root, "not a tar".getBytes(StandardCharsets.UTF_8), "lost1", 1, lostOutput);
        assertTrue("failed restore must put the library back", Files.exists(old));

        byte[] tarGz = AdbScripts.buildRestoreTarGz(
                Map.of("minecraftWorlds/w1/level.dat", "new".getBytes(StandardCharsets.UTF_8))).tarGzBytes();
        runRestoreScript(root, tarGz, "lost2", 0, lostOutput);
        assertTrue("good restore must finish",
                Files.exists(root.resolve("files/games/com.mojang/minecraftWorlds/w1/level.dat")));
    }

    @Test
    public void successfulRestoreKeepsOriginalLibraryInStagedFolder() throws Exception {
        java.nio.file.Path root = Files.createTempDirectory("wc-restore");
        java.nio.file.Path old = root.resolve("files/games/com.mojang/minecraftWorlds/old/level.dat");
        Files.createDirectories(old.getParent());
        Files.write(old, "original".getBytes(StandardCharsets.UTF_8));
        byte[] tarGz = AdbScripts.buildRestoreTarGz(
                Map.of("minecraftWorlds/w1/level.dat", "new".getBytes(StandardCharsets.UTF_8))).tarGzBytes();

        String output = runRestoreScript(root, tarGz, "good", 0);

        assertTrue(output, AdbScripts.parseStagedMarker(output));
        assertFalse(output, AdbScripts.parseRolledBackMarker(output));
        assertTrue(Files.exists(root.resolve("files/games/com.mojang/minecraftWorlds/w1/level.dat")));
        assertTrue(Files.exists(root.resolve(
                "files/games_pre_worldchest_good/com.mojang/minecraftWorlds/old/level.dat")));
    }

    private static final byte[] NOT_A_TAR = {'n', 'o'};

    private static String mapPaths(java.nio.file.Path root, String script) {
        return script.replace(AdbScripts.REMOTE_FILES_DIR, root.resolve("files").toString())
                .replace(AdbScripts.REMOTE_TMP_DIR, root.resolve("tmp").toString());
    }

    private static String runScript(String script) throws Exception {
        Process process = new ProcessBuilder("/bin/sh", "-c", "(\n" + script + "\n)")
                .redirectErrorStream(true).start();
        String output = new String(process.getInputStream().readAllBytes(), StandardCharsets.UTF_8);
        assertEquals(output, 0, process.waitFor());
        return output;
    }

    private static AdbScripts.RestoreState inspect(java.nio.file.Path root, String tag) throws Exception {
        return AdbScripts.parseRestoreState(
                0, runScript(mapPaths(root, AdbScripts.buildInspectRestoreCommand(tag))));
    }

    private static byte[] restoreArchive() {
        return AdbScripts.buildRestoreTarGz(
                Map.of("minecraftWorlds/w1/level.dat", "new".getBytes(StandardCharsets.UTF_8))).tarGzBytes();
    }

    private static java.nio.file.Path libraryWithOldWorld(java.nio.file.Path root) throws Exception {
        java.nio.file.Path old = root.resolve("files/games/com.mojang/minecraftWorlds/old/level.dat");
        Files.createDirectories(old.getParent());
        writeText(old, "original");
        return old;
    }

    /** Starts the restore with a tar that extracts one world and then runs {@code afterExtract}. */
    private static Process startRestore(java.nio.file.Path root, String tag, String afterExtract) throws Exception {
        java.nio.file.Path tar = Files.createDirectories(root.resolve("bin")).resolve("tar");
        writeText(tar, "#!/bin/sh\nmkdir -p '" + root + "/files/games/com.mojang/minecraftWorlds/w1'\n"
                + "echo partial > '" + root + "/files/games/com.mojang/minecraftWorlds/w1/level.dat'\n"
                + afterExtract + "\n");
        assertTrue(tar.toFile().setExecutable(true));
        Files.createDirectories(root.resolve("tmp"));
        ProcessBuilder builder = new ProcessBuilder("/bin/sh", "-c", "(\n" + mapPaths(root,
                AdbScripts.buildStageAndRestoreScript(tag, Set.of("w1"), false)) + "\n)")
                .redirectErrorStream(true).redirectOutput(root.resolve("out").toFile());
        builder.environment().put("PATH", tar.getParent() + File.pathSeparator + System.getenv("PATH"));
        return builder.start();
    }

    /** Kills every shell of the job, as turning off Wireless debugging or a reboot does. */
    private static String killJob(String tag) {
        return "p=$PPID; all=; while ps -ww -o args= -p $p | grep -q 'worldchest-restore-job-" + tag
                + "'; do all=\"$all $p\"; p=$(ps -o ppid= -p $p | tr -d ' '); done; kill -9 $all";
    }

    @Test
    public void inspectReportsHowFinishedRestoresEnded() throws Exception {
        java.nio.file.Path root = Files.createTempDirectory("wc-restore");
        libraryWithOldWorld(root);
        assertEquals("nothing started", AdbScripts.RestoreState.UNCHANGED, inspect(root, "never"));

        runRestoreScript(root, NOT_A_TAR, "bad", 1, " >&- 2>&-");
        assertEquals(AdbScripts.RestoreState.UNCHANGED, inspect(root, "bad"));

        runRestoreScript(root, restoreArchive(), "good", 0, " >&- 2>&-");
        assertEquals(AdbScripts.RestoreState.RESTORED_KEPT_PREVIOUS, inspect(root, "good"));

        java.nio.file.Path fresh = Files.createTempDirectory("wc-restore");
        Files.createDirectories(fresh.resolve("files"));
        runRestoreScript(fresh, NOT_A_TAR, "bad", 1);
        assertEquals(AdbScripts.RestoreState.UNCHANGED, inspect(fresh, "bad"));
        runRestoreScript(fresh, restoreArchive(), "good", 0);
        assertEquals(AdbScripts.RestoreState.RESTORED, inspect(fresh, "good"));

        runScript(mapPaths(fresh, AdbScripts.buildForgetRestoreCommand("good")));
        assertFalse(Files.exists(fresh.resolve("tmp/worldchest-restore-good.state")));
        assertTrue(Files.exists(fresh.resolve("files/games/com.mojang/minecraftWorlds/w1/level.dat")));
    }

    @Test
    public void inspectSeesARestoreThatIsStillRunning() throws Exception {
        java.nio.file.Path root = Files.createTempDirectory("wc-restore");
        libraryWithOldWorld(root);
        Process job = startRestore(root, "slow",
                "while [ ! -e '" + root + "/go' ]; do sleep 0.1; done");
        try {
            java.nio.file.Path partial = root.resolve("files/games/com.mojang/minecraftWorlds/w1/level.dat");
            for (int i = 0; i < 100 && !Files.exists(partial); i++) {
                Thread.sleep(50);
            }
            assertEquals(AdbScripts.RestoreState.RUNNING, inspect(root, "slow"));
            assertEquals("another restore's job", AdbScripts.RestoreState.UNCHANGED, inspect(root, "slo"));
        } finally {
            writeText(root.resolve("go"), "");
        }
        assertEquals(0, job.waitFor());
        assertEquals(AdbScripts.RestoreState.RESTORED_KEPT_PREVIOUS, inspect(root, "slow"));
    }

    @Test
    public void killedRestoreIsInterruptedAndUndoPutsTheLibraryBack() throws Exception {
        java.nio.file.Path root = Files.createTempDirectory("wc-restore");
        java.nio.file.Path old = libraryWithOldWorld(root);
        assertTrue(startRestore(root, "kill1", killJob("kill1")).waitFor() != 0);
        assertFalse("the script must not have rolled back", Files.exists(old));
        assertEquals(AdbScripts.RestoreState.INTERRUPTED, inspect(root, "kill1"));

        String output = runScript(mapPaths(root, AdbScripts.buildUndoRestoreScript("kill1")));

        assertTrue(output, AdbScripts.parseRolledBackMarker(output));
        assertEquals("original", readText(old));
        assertEquals("partial\n", readText(root.resolve(
                "files/games_failed_worldchest_kill1/com.mojang/minecraftWorlds/w1/level.dat")));
        assertEquals(AdbScripts.RestoreState.UNCHANGED, inspect(root, "kill1"));
    }

    @Test
    public void killedRestoreWithoutPriorLibraryCanBeUndone() throws Exception {
        java.nio.file.Path root = Files.createTempDirectory("wc-restore");
        Files.createDirectories(root.resolve("files"));
        assertTrue(startRestore(root, "kill2", killJob("kill2")).waitFor() != 0);
        assertEquals(AdbScripts.RestoreState.INTERRUPTED, inspect(root, "kill2"));

        runScript(mapPaths(root, AdbScripts.buildUndoRestoreScript("kill2")));

        assertFalse(Files.exists(root.resolve("files/games")));
        assertEquals(AdbScripts.RestoreState.UNCHANGED, inspect(root, "kill2"));
    }

    @Test
    public void undoRecoversANestedLibraryAndKeepsEarlierPartialCopies() throws Exception {
        java.nio.file.Path root = Files.createTempDirectory("wc-restore");
        java.nio.file.Path nested = root.resolve(
                "files/games/games_pre_worldchest_nest/com.mojang/minecraftWorlds/old/level.dat");
        Files.createDirectories(nested.getParent());
        writeText(nested, "original");
        java.nio.file.Path earlier = root.resolve("files/games_failed_worldchest_nest/keep");
        Files.createDirectories(earlier.getParent());
        writeText(earlier, "first partial copy");
        assertEquals(AdbScripts.RestoreState.INTERRUPTED_NESTED, inspect(root, "nest"));

        runScript(mapPaths(root, AdbScripts.buildUndoRestoreScript("nest")));

        assertEquals("original", readText(
                root.resolve("files/games/com.mojang/minecraftWorlds/old/level.dat")));
        assertEquals("first partial copy", readText(earlier));
        assertTrue(Files.exists(root.resolve("files/games_failed_worldchest_nest-1")));
    }

    @Test
    public void unreadableRestoreStateIsNeverTakenAsUnchanged() throws Exception {
        for (String output : new String[]{"", "WORLDCHEST_RESTORE_STATE="}) {
            try {
                AdbScripts.parseRestoreState(0, output);
                fail("Expected an unreadable state to be rejected");
            } catch (DeviceAccessException expected) {
                assertTrue(expected.getMessage().contains("last restore"));
            }
        }
        java.nio.file.Path missing = Files.createTempDirectory("wc-restore");
        Process process = new ProcessBuilder("/bin/sh", "-c",
                mapPaths(missing, AdbScripts.buildInspectRestoreCommand("x"))).start();
        assertEquals("Minecraft's folder is missing", 1, process.waitFor());
    }

    @Test
    public void staleArchiveSweepRemovesOnlyOldRestoreArchives() throws Exception {
        java.nio.file.Path tmp = Files.createTempDirectory("wc-sweep");
        java.nio.file.Path stale = Files.write(tmp.resolve("worldchest-restore-a.tar.gz"), new byte[]{1});
        java.nio.file.Path active = Files.write(tmp.resolve("worldchest-restore-b.tar.gz"), new byte[]{1});
        java.nio.file.Path other = Files.write(tmp.resolve("other.tar.gz"), new byte[]{1});
        java.nio.file.attribute.FileTime old =
                java.nio.file.attribute.FileTime.fromMillis(System.currentTimeMillis() - 7_200_000L);
        Files.setLastModifiedTime(stale, old);
        Files.setLastModifiedTime(other, old);
        String command = AdbScripts.buildSweepStaleArchivesCommand()
                .replace(AdbScripts.REMOTE_TMP_DIR, tmp.toRealPath().toString());

        assertEquals(0, new ProcessBuilder("/bin/sh", "-c", command).inheritIO().start().waitFor());

        assertFalse(Files.exists(stale));
        assertTrue(Files.exists(active));
        assertTrue(Files.exists(other));
    }

    // The Android API used to compile the tests has no Files.writeString or Files.readString.
    private static void writeText(java.nio.file.Path file, String text) throws IOException {
        Files.write(file, text.getBytes(StandardCharsets.UTF_8));
    }

    private static String readText(java.nio.file.Path file) throws IOException {
        return new String(Files.readAllBytes(file), StandardCharsets.UTF_8);
    }

    private static void addTarFile(TarArchiveOutputStream tos, String name, byte[] data) throws Exception {
        TarArchiveEntry entry = new TarArchiveEntry(name);
        entry.setSize(data.length);
        tos.putArchiveEntry(entry);
        tos.write(data);
        tos.closeArchiveEntry();
    }
}
