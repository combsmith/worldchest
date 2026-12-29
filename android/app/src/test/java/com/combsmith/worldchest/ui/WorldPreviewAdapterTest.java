package com.combsmith.worldchest.ui;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertTrue;

import org.junit.Test;

public class WorldPreviewAdapterTest {
    @Test
    public void picturesAreShrunkOnBothSides() {
        assertEquals(1, WorldPreviewAdapter.sampleSize(320, 180));
        assertEquals(2, WorldPreviewAdapter.sampleSize(800, 450));
        for (int[] size : new int[][]{{600, 60_000}, {60_000, 600}, {60_000, 60_000}}) {
            int sample = WorldPreviewAdapter.sampleSize(size[0], size[1]);
            assertTrue(size[0] / sample < 640 && size[1] / sample < 640);
        }
    }
}
