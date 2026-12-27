package com.combsmith.worldchest.domain;

import org.junit.Test;

import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;
import static org.junit.Assert.fail;

public class BedrockNbtParserTest {

    @Test
    public void parsesAndExtractsMetadataFromBuiltLevelDat() {
        Map<String, Boolean> experiments = new LinkedHashMap<>();
        experiments.put("data_driven_items", true);
        byte[] levelDat = BedrockNbtParser.buildBedrockLevelDat(
                "S22 Test Castle",
                new int[]{1, 26, 71, 1, 0},
                new int[]{1, 26, 71, 1, 0},
                1766700123L,
                1,
                99L,
                experiments,
                10);

        Map<String, byte[]> files = new LinkedHashMap<>();
        files.put("level.dat", levelDat);
        files.put("db/000005.ldb", new byte[]{1, 2, 3, 4});

        WorldMetadata meta = BedrockNbtParser.extractWorldMetadata("-HMER0M9SSU=", files);
        assertEquals("-HMER0M9SSU=", meta.worldId());
        assertEquals("S22 Test Castle", meta.levelName());
        assertEquals("1.26.71.1", meta.minCompatibleVersion().toString());
        assertEquals(List.of(1, 26, 71, 1, 0), meta.minCompatibleVersion().toList());
        assertEquals(Long.valueOf(1766700123L), meta.lastPlayedEpoch());
        assertEquals(GameMode.CREATIVE, meta.gameMode());
        assertEquals(1, meta.ldbFileCount());
        assertEquals(2, meta.fileCount());
        assertFalse(meta.isDefaultMyWorld());
        assertTrue(meta.hasExperimentalFlags());
    }

    @Test
    public void corruptLevelDatFallsBackToLevelnameTxtAndRecordsWarning() {
        Map<String, byte[]> files = new LinkedHashMap<>();
        files.put("level.dat", new byte[]{1, 2, 3});
        files.put("levelname.txt", "Fallback Island\n".getBytes(StandardCharsets.UTF_8));

        BedrockNbtParser.MetadataResult result =
                BedrockNbtParser.extractWorldMetadataWithWarnings("w1", files);
        assertEquals("Fallback Island", result.metadata().levelName());
        assertNull(result.metadata().minCompatibleVersion());
        assertEquals(GameMode.UNKNOWN, result.metadata().gameMode());
        assertEquals(1, result.warnings().size());
    }

    @Test
    public void rejectsTruncatedAndTrailingPayloads() {
        byte[] valid = BedrockNbtParser.buildBedrockLevelDat(
                "Castle", new int[]{1, 21, 0, 0, 0}, null, 0L, 0, 1L, null, 10);
        byte[] trailing = Arrays.copyOf(valid, valid.length + 1);
        try {
            BedrockNbtParser.parseBedrockLevelDat(trailing);
            fail("Expected UnsafeArchiveError on trailing bytes");
        } catch (UnsafeArchiveException expected) {
            assertTrue(expected.getMessage().contains("trailing"));
        }

        byte[] truncated = Arrays.copyOf(valid, valid.length - 2);
        try {
            BedrockNbtParser.parseBedrockLevelDat(truncated);
            fail("Expected UnsafeArchiveError on truncated payload");
        } catch (UnsafeArchiveException expected) {
            assertTrue(expected.getMessage().contains("truncated"));
        }
    }

    @Test
    public void compatibilityAndSixFlagClutterChecksMatchPython() {
        WorldMetadata newerWorld = new WorldMetadata(
                "wNew",
                "My World",
                BedrockVersion.parse("26.71.1"),
                BedrockVersion.parse("26.71.1"),
                100L,
                GameMode.SURVIVAL,
                1024L,
                2,
                1,
                true,
                false);
        WorldMetadata dupA = new WorldMetadata(
                "wA", "Home", BedrockVersion.parse("1.21.0"), BedrockVersion.parse("1.21.0"),
                10L, GameMode.SURVIVAL, 1_000_000L, 4, 2, false, false);
        WorldMetadata dupB = new WorldMetadata(
                "wB", " home ", BedrockVersion.parse("1.21.0"), BedrockVersion.parse("1.21.0"),
                20L, GameMode.SURVIVAL, 200L, 2, 0, false, false);
        WorldMetadata blank = new WorldMetadata(
                "wBlank", "   ", null, null, null, GameMode.UNKNOWN, 100L, 1, 0, false, false);

        CompatibilityChecker.CompatibilityReport compat = CompatibilityChecker.checkRestoreCompatibility(
                List.of(newerWorld, dupA, blank), BedrockVersion.parse("26.70"));
        assertFalse(compat.compatible());
        assertFalse(compat.fullyVerified());
        assertEquals(1, compat.issues().size());
        assertEquals("wNew", compat.issues().get(0).worldId());
        assertEquals(List.of("wBlank"), compat.unverifiedWorldIds());

        List<CompatibilityChecker.WorldClutterFinding> clutter = CompatibilityChecker.analyzeClutter(
                List.of(newerWorld, dupA, dupB, blank),
                List.of(
                        new CompatibilityChecker.UnreadableWorldDir("wMiss", "missing_level_dat", "missing", 12L),
                        new CompatibilityChecker.UnreadableWorldDir("wBad", "corrupt_level_dat", "bad", 20L)),
                524_288L,
                List.of());

        Map<String, List<String>> flagsById = new LinkedHashMap<>();
        for (CompatibilityChecker.WorldClutterFinding finding : clutter) {
            flagsById.put(finding.worldId(), finding.flags());
        }
        assertEquals(List.of("duplicate_name"), flagsById.get("wA"));
        assertEquals(List.of("duplicate_name", "tiny_save"), flagsById.get("wB"));
        assertEquals(List.of("corrupt_level_dat"), flagsById.get("wBad"));
        assertEquals(List.of("blank_name", "tiny_save"), flagsById.get("wBlank"));
        assertEquals(List.of("missing_level_dat"), flagsById.get("wMiss"));
        assertEquals(List.of("default_name", "tiny_save"), flagsById.get("wNew"));
    }

    @Test
    public void bedrockVersionTrimsTrailingZerosDownToThreeParts() {
        assertEquals("1.21.0", BedrockVersion.parse("1.21").toString());
        assertEquals("1.26.71.1", BedrockVersion.parse("1.26.71.1").toString());
        assertEquals(List.of(1, 21, 0, 0, 0), BedrockVersion.parse("1.21").toList());
    }
}
