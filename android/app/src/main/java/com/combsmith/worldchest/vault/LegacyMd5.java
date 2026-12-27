package com.combsmith.worldchest.vault;

/**
 * Self-contained MD5 (RFC 1321) used only to populate and compare the legacy
 * {@code md5_digest} field of the v1 snapshot manifest schema, which must stay
 * byte-compatible with the Python vault. It is a non-security checksum: content
 * addressing and integrity decisions rely on SHA-256.
 */
final class LegacyMd5 {

    private static final int[] SHIFTS = {
        7, 12, 17, 22, 7, 12, 17, 22, 7, 12, 17, 22, 7, 12, 17, 22,
        5, 9, 14, 20, 5, 9, 14, 20, 5, 9, 14, 20, 5, 9, 14, 20,
        4, 11, 16, 23, 4, 11, 16, 23, 4, 11, 16, 23, 4, 11, 16, 23,
        6, 10, 15, 21, 6, 10, 15, 21, 6, 10, 15, 21, 6, 10, 15, 21
    };

    private static final int[] K = new int[64];

    static {
        for (int i = 0; i < 64; i++) {
            K[i] = (int) (long) Math.floor(Math.abs(Math.sin(i + 1)) * 4294967296.0);
        }
    }

    private LegacyMd5() {}

    static byte[] digest(byte[] data) {
        int a0 = 0x67452301;
        int b0 = 0xefcdab89;
        int c0 = 0x98badcfe;
        int d0 = 0x10325476;

        int padded = ((data.length + 8) / 64 + 1) * 64;
        byte[] msg = new byte[padded];
        System.arraycopy(data, 0, msg, 0, data.length);
        msg[data.length] = (byte) 0x80;
        long bitLen = (long) data.length * 8L;
        for (int i = 0; i < 8; i++) {
            msg[padded - 8 + i] = (byte) (bitLen >>> (8 * i));
        }

        int[] m = new int[16];
        for (int off = 0; off < padded; off += 64) {
            for (int i = 0; i < 16; i++) {
                int p = off + i * 4;
                m[i] = (msg[p] & 0xFF)
                        | (msg[p + 1] & 0xFF) << 8
                        | (msg[p + 2] & 0xFF) << 16
                        | (msg[p + 3] & 0xFF) << 24;
            }
            int a = a0;
            int b = b0;
            int c = c0;
            int d = d0;
            for (int i = 0; i < 64; i++) {
                int f;
                int g;
                if (i < 16) {
                    f = (b & c) | (~b & d);
                    g = i;
                } else if (i < 32) {
                    f = (d & b) | (~d & c);
                    g = (5 * i + 1) % 16;
                } else if (i < 48) {
                    f = b ^ c ^ d;
                    g = (3 * i + 5) % 16;
                } else {
                    f = c ^ (b | ~d);
                    g = (7 * i) % 16;
                }
                int tmp = d;
                d = c;
                c = b;
                b = b + Integer.rotateLeft(a + f + K[i] + m[g], SHIFTS[i]);
                a = tmp;
            }
            a0 += a;
            b0 += b;
            c0 += c;
            d0 += d;
        }

        byte[] out = new byte[16];
        int[] words = {a0, b0, c0, d0};
        for (int w = 0; w < 4; w++) {
            for (int i = 0; i < 4; i++) {
                out[w * 4 + i] = (byte) (words[w] >>> (8 * i));
            }
        }
        return out;
    }
}
