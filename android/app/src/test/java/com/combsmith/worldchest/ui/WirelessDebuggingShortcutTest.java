package com.combsmith.worldchest.ui;

import static org.junit.Assert.assertEquals;

import java.util.ArrayList;
import java.util.List;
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

    @Test
    public void fallsBackToDeveloperOptionsOnlyWhenThePageCannotOpen() {
        List<String> tried = new ArrayList<>();
        assertEquals(WirelessDebuggingShortcut.Opened.WIRELESS_DEBUGGING,
                WirelessDebuggingShortcut.openFirst(() -> tried.add("page"), () -> tried.add("list")));
        assertEquals(List.of("page"), tried);
        assertEquals(WirelessDebuggingShortcut.Opened.DEVELOPER_OPTIONS,
                WirelessDebuggingShortcut.openFirst(() -> false, () -> true));
        assertEquals(WirelessDebuggingShortcut.Opened.NOTHING,
                WirelessDebuggingShortcut.openFirst(() -> false, () -> false));
    }
}
