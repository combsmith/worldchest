package com.combsmith.worldchest.ui;

import static org.junit.Assert.assertEquals;

import org.junit.Test;

public class WirelessDebuggingShortcutTest {
    @Test
    public void samsungPhonesKeepTheBuildNumberUnderSoftwareInformation() {
        assertEquals("About phone > Software information > Build number",
                WirelessDebuggingShortcut.buildNumberPath("samsung", false));
        assertEquals("About tablet > Software information > Build number",
                WirelessDebuggingShortcut.buildNumberPath("SAMSUNG", true));
    }

    @Test
    public void otherPhonesListTheBuildNumberDirectly() {
        assertEquals("About phone > Build number",
                WirelessDebuggingShortcut.buildNumberPath("Google", false));
        assertEquals("About tablet > Build number",
                WirelessDebuggingShortcut.buildNumberPath(null, true));
    }
}
