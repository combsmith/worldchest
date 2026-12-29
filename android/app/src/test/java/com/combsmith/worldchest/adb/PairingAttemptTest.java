package com.combsmith.worldchest.adb;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

import com.combsmith.worldchest.domain.DeviceAccessException;
import java.util.ArrayList;
import java.util.List;
import org.junit.Test;

public class PairingAttemptTest {
    private final List<String> tried = new ArrayList<>();
    private int discovered = 37123;
    private boolean accepted = true;
    private RuntimeException failure;

    private PairingAttempt.Result submit(String reply) {
        return PairingAttempt.run(reply, new PairingAttempt.Phone() {
            @Override
            public int findPairingPort() {
                return discovered;
            }

            @Override
            public boolean pair(int port, String code) {
                tried.add(port + "/" + code);
                if (failure != null) {
                    throw failure;
                }
                return accepted;
            }
        });
    }

    @Test
    public void theCodeAloneIsEnough() {
        assertTrue(submit("482910").paired());
        assertTrue(submit(" 482 910 ").paired());
        assertEquals(List.of("37123/482910", "37123/482910"), tried);
    }

    @Test
    public void aTypedPortIsUsedInsteadOfDiscovery() {
        for (String reply : List.of("40001 482910", "482910 40001", "40001,482910", "10.0.0.5:40001 482910")) {
            assertTrue(reply, submit(reply).paired());
        }
        assertEquals(List.of("40001/482910", "40001/482910", "40001/482910", "40001/482910"), tried);
    }

    @Test
    public void unreadableRepliesAreExplainedWithoutPairing() {
        for (String reply : List.of("", "hello", "12345", "99999 482910", "1 2 482910")) {
            PairingAttempt.Result result = submit(reply);
            assertFalse(reply, result.paired());
            assertTrue(result.message(), result.message().contains("6-digit code"));
        }
        assertEquals(List.of(), tried);
    }

    @Test
    public void aMissingPairingScreenIsExplained() {
        discovered = -1;
        PairingAttempt.Result result = submit("482910");
        assertFalse(result.paired());
        assertTrue(result.message(), result.message().contains("Pair device with pairing code"));
        assertEquals(List.of(), tried);
    }

    @Test
    public void aRefusedCodeSaysToTryAgain() {
        accepted = false;
        PairingAttempt.Result result = submit("482910");
        assertFalse(result.paired());
        assertTrue(result.message(), result.message().contains("try again"));
    }

    @Test
    public void aFailureKeepsItsReasonButNeverTheCode() {
        failure = new DeviceAccessException("connection refused");
        PairingAttempt.Result result = submit("482910");
        assertFalse(result.paired());
        assertTrue(result.message(), result.message().contains("connection refused"));
        assertFalse(result.message().contains("482910"));
    }
}
