package com.combsmith.worldchest.domain;

import java.util.Locale;

/** Python-compatible str.strip() and str.casefold() approximations for domain parity. */
public final class PyText {
    private PyText() {
    }

    /** Mirrors Python str.isspace() for a single code point. */
    static boolean isPySpace(int cp) {
        if (cp >= 0x1C && cp <= 0x1F) {
            return true;
        }
        return Character.isWhitespace(cp) || Character.isSpaceChar(cp) || cp == 0x85;
    }

    /** Equivalent of Python str.strip() with no arguments. */
    public static String strip(String value) {
        int start = 0;
        int end = value.length();
        while (start < end && isPySpace(value.codePointAt(start))) {
            start += Character.charCount(value.codePointAt(start));
        }
        while (end > start && isPySpace(value.codePointBefore(end))) {
            end -= Character.charCount(value.codePointBefore(end));
        }
        return value.substring(start, end);
    }

    /** Approximates Python str.casefold() (full folding: sharp s becomes "ss"). */
    public static String casefold(String value) {
        // Lowercase keeps dotless i (U+0131) distinct from I like Python; then apply the
        // full-folding expansions that lowercasing alone misses (sharp s, capital sharp s, long s).
        return value.toLowerCase(Locale.ROOT)
                .replace("\u00DF", "ss")
                .replace("\u017F", "s");
    }
}
