package com.combsmith.worldchest.domain;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertTrue;

import org.junit.Test;

public class PyTextTest {
    @Test
    public void stripRemovesUnicodeWhitespaceLikePython() {
        assertEquals("", PyText.strip("\u00a0"));
        assertEquals("Castle", PyText.strip("\u2003Castle\u00a0"));
    }

    @Test
    public void casefoldFoldsSharpS() {
        assertEquals(PyText.casefold("STRASSE"), PyText.casefold("Stra\u00dfe"));
        assertTrue(PyText.casefold("Stra\u00dfe").equals("strasse"));
    }

    @Test
    public void casefoldKeepsDotlessIDistinctAndFoldsCapitalSharpS() {
        assertTrue(!PyText.casefold("I").equals(PyText.casefold("\u0131")));
        assertEquals("ss", PyText.casefold("\u1e9e"));
        assertEquals(PyText.casefold("\u1e9e"), PyText.casefold("\u00df"));
    }
}
