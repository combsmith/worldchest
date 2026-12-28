package com.combsmith.worldchest.domain;

import org.junit.Test;

import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;
import static org.junit.Assert.fail;

public class BrandAndFilterTest {

    @Test
    public void brandConstantsAndCopyValidationMatchPolicy() {
        assertEquals("WorldChest", BrandCompliance.BRAND_NAME);
        assertEquals("CombSmith LLC", BrandCompliance.PUBLISHER_NAME);
        assertEquals("support@combsmith.com", BrandCompliance.SUPPORT_EMAIL);
        assertEquals("https://worldchest.combsmith.com/", BrandCompliance.CANONICAL_SITE_URL);
        assertTrue(BrandCompliance.validateBrandCopy(BrandCompliance.formatBrandBanner(), true).isEmpty());

        List<String> violations = BrandCompliance.validateBrandCopy(
                "MinecraftWorldChest at https://minecraftbackup.com @minecraft_chest",
                true);
        assertTrue(violations.size() >= 5);
    }

    @Test
    public void validateSafeRelativePathNormalizesValidPaths() {
        assertEquals(
                "minecraftWorlds/-HMER0M9SSU=/level.dat",
                WorldFileFilter.validateSafeRelativePath("./minecraftWorlds\\-HMER0M9SSU=//level.dat"));
        assertEquals("a/b.txt", WorldFileFilter.validateSafeRelativePath("a/./b.txt"));
    }

    @Test
    public void validateSafeRelativePathRejectsUnsafeInputs() {
        String[] badPaths = {
                "",
                "   ",
                "/",
                "/etc/passwd",
                "C:\\Windows\\System32",
                "./C:/bar",
                "minecraftWorlds/../secret",
                "a/\u0000b",
                "a/\nb",
                "a/\u007fb",
                "."
        };
        for (String bad : badPaths) {
            try {
                WorldFileFilter.validateSafeRelativePath(bad);
                fail("Expected UnsafeArchiveException for: " + bad);
            } catch (UnsafeArchiveException expected) {
                assertFalse(expected.getMessage().isEmpty());
            }
        }
    }

    @Test
    public void classifyComMojangPathMirrorsPythonFilterRules() {
        WorldFileFilter.FilterDecision world =
                WorldFileFilter.classifyComMojangPath("minecraftWorlds/-HMER0M9SSU=/level.dat", false);
        assertTrue(world.included());
        assertEquals("world", world.category());

        WorldFileFilter.FilterDecision ud =
                WorldFileFilter.classifyComMojangPath("minecraftWorlds/abc/ud12345.dat", false);
        assertFalse(ud.included());
        assertEquals("crash_account_file", ud.category());

        WorldFileFilter.FilterDecision mcpe =
                WorldFileFilter.classifyComMojangPath("minecraftpe/options.txt", false);
        assertFalse(mcpe.included());
        assertEquals("crash_settings_dir", mcpe.category());

        WorldFileFilter.FilterDecision nestedMcpe =
                WorldFileFilter.classifyComMojangPath("minecraftWorlds/abc/minecraftpe/options.txt", false);
        assertFalse(nestedMcpe.included());
        assertEquals("crash_settings_dir", nestedMcpe.category());

        WorldFileFilter.FilterDecision lock =
                WorldFileFilter.classifyComMojangPath("minecraftWorlds/abc/db/LOCK", false);
        assertFalse(lock.included());
        assertEquals("excluded_lock_file", lock.category());

        WorldFileFilter.FilterDecision ent =
                WorldFileFilter.classifyComMojangPath("minecraftWorlds/abc/store.ent", false);
        assertFalse(ent.included());
        assertEquals("excluded_entitlement", ent.category());

        WorldFileFilter.FilterDecision archive =
                WorldFileFilter.classifyComMojangPath("minecraftWorlds/abc/archive.zip", false);
        assertFalse(archive.included());
        assertEquals("excluded_archive", archive.category());

        WorldFileFilter.FilterDecision pack =
                WorldFileFilter.classifyComMojangPath("minecraftWorlds/abc/custom_packs/x.json", false);
        assertFalse(pack.included());
        assertEquals("excluded_mojang_asset", pack.category());

        WorldFileFilter.FilterDecision topPack =
                WorldFileFilter.classifyComMojangPath("resource_packs/base/manifest.json", false);
        assertFalse(topPack.included());
        assertEquals("excluded_mojang_asset", topPack.category());

        WorldFileFilter.FilterDecision shotOff =
                WorldFileFilter.classifyComMojangPath("screenshots/pic.png", false);
        assertFalse(shotOff.included());
        assertEquals("screenshot", shotOff.category());

        WorldFileFilter.FilterDecision shotOn =
                WorldFileFilter.classifyComMojangPath("screenshots/pic.png", true);
        assertTrue(shotOn.included());
        assertEquals("screenshot", shotOn.category());

        WorldFileFilter.FilterDecision unknown =
                WorldFileFilter.classifyComMojangPath("logs/latest.txt", true);
        assertFalse(unknown.included());
        assertEquals("unrecognized_path", unknown.category());
    }

    @Test
    public void safeWorldCliArgPrefixesLeadingHyphenAndRejectsTraversal() {
        assertEquals("./-HMER0M9SSU=", WorldFileFilter.safeWorldCliArg("-HMER0M9SSU="));
        assertEquals("./abc123", WorldFileFilter.safeWorldCliArg("abc123"));

        String[] badIds = {"", ".", "..", "a/b", "a\\b", "a\u0000b", "a\rb"};
        for (String bad : badIds) {
            try {
                WorldFileFilter.safeWorldCliArg(bad);
                fail("Expected UnsafeArchiveException for worldId: " + bad);
            } catch (UnsafeArchiveException expected) {
                assertFalse(expected.getMessage().isEmpty());
            }
        }
    }
}
