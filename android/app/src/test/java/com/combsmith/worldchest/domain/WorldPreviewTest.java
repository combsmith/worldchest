package com.combsmith.worldchest.domain;

import static org.junit.Assert.assertEquals;

import java.time.Instant;
import java.time.ZoneOffset;
import java.util.List;
import java.util.Locale;
import org.junit.Test;

public class WorldPreviewTest {
    @Test
    public void detailsTellWorldsWithTheSameNameApart() {
        long played = Instant.parse("2026-12-27T15:20:00Z").getEpochSecond();
        WorldPreview world = new WorldPreview("abc=", "My World", played, 2_621_440L, null);
        assertEquals("Last played Dec 27, 2026 · 2.5 MB", world.details(ZoneOffset.UTC, Locale.US));
        assertEquals("512 KB", new WorldPreview("abc=", "My World", null, 524_288L, null)
                .details(ZoneOffset.UTC, Locale.US));
        assertEquals("1 KB", new WorldPreview("abc=", "My World", 0L, 10L, null)
                .details(ZoneOffset.UTC, Locale.US));
    }

    @Test
    public void anImpossibleLastPlayedDateIsLeftOut() {
        for (long played : new long[]{Long.MAX_VALUE, Instant.MAX.getEpochSecond()}) {
            assertEquals("512 KB", new WorldPreview("abc=", "My World", played, 524_288L, null)
                    .details(ZoneOffset.ofHours(14), Locale.US));
        }
    }

    @Test
    public void onlyWorldsThatLookTheSameShowTheirId() {
        List<String> details = WorldPreview.distinctDetails(List.of(
                new WorldPreview("abc=", "My World", null, 524_288L, null),
                new WorldPreview("def=", "My World", null, 524_300L, null),
                new WorldPreview("ghi=", "Castle", null, 524_288L, null)), ZoneOffset.UTC, Locale.US);
        assertEquals(List.of("512 KB · abc=", "512 KB · def=", "512 KB"), details);
    }
}
