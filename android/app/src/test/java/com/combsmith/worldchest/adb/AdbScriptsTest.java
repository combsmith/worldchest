package com.combsmith.worldchest.adb;

import com.combsmith.worldchest.domain.BedrockVersion;
import com.combsmith.worldchest.domain.StorageLocation;
import com.combsmith.worldchest.domain.UnsafeArchiveException;

import org.apache.commons.compress.archivers.tar.TarArchiveEntry;
import org.apache.commons.compress.archivers.tar.TarArchiveOutputStream;
import org.junit.Test;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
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

    private static void addTarFile(TarArchiveOutputStream tos, String name, byte[] data) throws Exception {
        TarArchiveEntry entry = new TarArchiveEntry(name);
        entry.setSize(data.length);
        tos.putArchiveEntry(entry);
        tos.write(data);
        tos.closeArchiveEntry();
    }
}
