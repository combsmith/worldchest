package com.combsmith.worldchest.ui;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

import org.junit.Test;

public class PairingPanelTest {

    @Test
    public void asksForPairingUntilThePhoneIsPaired() {
        PairingPanel panel = new PairingPanel(false);
        assertTrue(panel.fieldsVisible());
        assertFalse(panel.toggleVisible());
        assertEquals("Not paired yet.", panel.idleStatus());

        panel.onPaired();
        assertFalse(panel.fieldsVisible());
        assertTrue(panel.toggleVisible());
        assertTrue(panel.idleStatus().startsWith("Paired"));
    }

    @Test
    public void aPairedPhoneCanStillBePairedAgain() {
        PairingPanel panel = new PairingPanel(true);
        assertFalse(panel.fieldsVisible());
        panel.toggleFields();
        assertTrue(panel.fieldsVisible());
        panel.onPaired();
        assertFalse(panel.fieldsVisible());
    }

    @Test
    public void theConnectPortReturnsWhenAPairedPhoneCannotConnect() {
        PairingPanel panel = new PairingPanel(true);
        assertFalse(panel.connectPortVisible());
        panel.onConnectFailed();
        assertTrue(panel.connectPortVisible());
        assertFalse(panel.fieldsVisible());
        panel.onConnected();
        assertFalse(panel.connectPortVisible());
    }

    @Test
    public void aFailedConnectionSaysWhatToCheck() {
        assertTrue(new PairingPanel(true).connectFailed("timed out").contains("Wireless debugging is on"));
        assertTrue(new PairingPanel(true).connectFailed("timed out").contains("timed out"));
        assertTrue(new PairingPanel(false).connectFailed("timed out").contains("Pair this phone first"));
    }
}
