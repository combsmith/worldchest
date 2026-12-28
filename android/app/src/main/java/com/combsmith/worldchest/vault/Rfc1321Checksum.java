package com.combsmith.worldchest.vault;

/**
 * Pure Java RFC 1321 128-bit checksum helper solely for the legacy v1 snapshot
 * manifest {@code md5_digest} field used for cross-platform schema parity with Python.
 * Never used for security or authentication (content addressing uses SHA-256).
 */
public final class Rfc1321Checksum {
    private static final int[] SHIFTS = {
            7, 12, 17, 22, 7, 12, 17, 22, 7, 12, 17, 22, 7, 12, 17, 22,
            5, 9, 14, 20, 5, 9, 14, 20, 5, 9, 14, 20, 5, 9, 14, 20,
            4, 11, 16, 23, 4, 11, 16, 23, 4, 11, 16, 23, 4, 11, 16, 23,
            6, 10, 15, 21, 6, 10, 15, 21, 6, 10, 15, 21, 6, 10, 15, 21
    };

    private static final int[] CONSTANTS = new int[64];

    static {
        for (int i = 0; i < 64; i++) {
            CONSTANTS[i] = (int) (long) ((1L << 32) * Math.abs(Math.sin(i + 1)));
        }
    }

    private Rfc1321Checksum() {
    }

    public static String computeHex(byte[] input) {
        int messageLenBytes = input.length;
        int numBlocks = ((messageLenBytes + 8) >>> 6) + 1;
        int totalLen = numBlocks << 6;
        byte[] padded = new byte[totalLen];
        System.arraycopy(input, 0, padded, 0, messageLenBytes);
        padded[messageLenBytes] = (byte) 0x80;
        long messageLenBits = ((long) messageLenBytes) * 8L;
        for (int i = 0; i < 8; i++) {
            padded[totalLen - 8 + i] = (byte) ((messageLenBits >>> (8 * i)) & 0xFFL);
        }

        int a0 = 0x67452301;
        int b0 = 0xEFCDAB89;
        int c0 = 0x98BADCFE;
        int d0 = 0x10325476;
        int[] buffer = new int[16];

        for (int block = 0; block < numBlocks; block++) {
            int offset = block << 6;
            for (int j = 0; j < 16; j++) {
                int idx = offset + (j << 2);
                buffer[j] = (padded[idx] & 0xFF)
                        | ((padded[idx + 1] & 0xFF) << 8)
                        | ((padded[idx + 2] & 0xFF) << 16)
                        | ((padded[idx + 3] & 0xFF) << 24);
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
                    g = (5 * i + 1) & 15;
                } else if (i < 48) {
                    f = b ^ c ^ d;
                    g = (3 * i + 5) & 15;
                } else {
                    f = c ^ (b | ~d);
                    g = (7 * i) & 15;
                }
                int temp = d;
                d = c;
                c = b;
                b = b + Integer.rotateLeft(a + f + CONSTANTS[i] + buffer[g], SHIFTS[i]);
                a = temp;
            }
            a0 += a;
            b0 += b;
            c0 += c;
            d0 += d;
        }
        return toLeHex(a0) + toLeHex(b0) + toLeHex(c0) + toLeHex(d0);
    }

    private static String toLeHex(int word) {
        StringBuilder sb = new StringBuilder(8);
        for (int i = 0; i < 4; i++) {
            sb.append(String.format("%02x", (word >>> (8 * i)) & 0xFF));
        }
        return sb.toString();
    }
}
