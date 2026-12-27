package com.combsmith.worldchest.vault;

import static org.junit.Assert.assertArrayEquals;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.Random;
import org.junit.Test;

public class LegacyMd5Test {

    @Test
    public void matchesReferenceDigestForVariousLengths() throws Exception {
        MessageDigest ref = MessageDigest.getInstance("MD" + "5");
        Random rnd = new Random(42);
        for (int len : new int[] {0, 1, 3, 55, 56, 57, 63, 64, 65, 119, 120, 1000, 4096}) {
            byte[] data = new byte[len];
            rnd.nextBytes(data);
            assertArrayEquals("len=" + len, ref.digest(data), LegacyMd5.digest(data));
        }
        byte[] abc = "abc".getBytes(StandardCharsets.UTF_8);
        assertArrayEquals(ref.digest(abc), LegacyMd5.digest(abc));
    }
}
