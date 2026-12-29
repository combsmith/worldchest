package com.combsmith.worldchest.adb;

import java.util.ArrayList;
import java.util.List;

/** Reads the parent's pairing reply, pairs, and says in plain words what happened. */
public final class PairingAttempt {
    private static final String HOW_TO_REPLY = "Type the 6-digit code from the Pair with device screen.";

    /** The wireless debugging service on this phone. */
    interface Phone {
        /** The port of the open Pair with device screen, or -1 when it can't be found. */
        int findPairingPort();

        boolean pair(int port, String code);
    }

    public record Result(boolean paired, String message) {
    }

    private PairingAttempt() {
    }

    static Result run(String reply, Phone phone) {
        String code = null;
        String port = null;
        List<String> tokens = tokens(reply);
        for (String token : tokens) {
            if (token.matches("[0-9]{6}")) {
                code = token;
            } else {
                port = token.substring(token.lastIndexOf(':') + 1);
            }
        }
        boolean portReadable = port == null || (port.matches("[0-9]{1,5}")
                && Integer.parseInt(port) >= 1 && Integer.parseInt(port) <= 65_535);
        if (code == null || !portReadable || tokens.size() > 2) {
            return new Result(false, "That reply couldn't be read. " + HOW_TO_REPLY);
        }
        try {
            int target = port == null ? phone.findPairingPort() : Integer.parseInt(port);
            if (target < 1) {
                return new Result(false, "No pairing screen was found. In Wireless debugging, tap Pair device "
                        + "with pairing code and leave it open, then try again. If it is open, type its port "
                        + "and the code, such as 37123 123456.");
            }
            if (phone.pair(target, code)) {
                return new Result(true, "Paired! Tap here to return to WorldChest, which connects by itself.");
            }
            return new Result(false, "The phone refused that code. Check it and try again.");
        } catch (RuntimeException exc) {
            return new Result(false, "Pairing failed. Check the code on the Pair with device screen and try "
                    + "again. (" + exc.getMessage() + ")");
        }
    }

    private static List<String> tokens(String reply) {
        String text = reply == null ? "" : reply.trim();
        if (text.matches("[0-9]{3}[ -][0-9]{3}")) {
            return List.of(text.substring(0, 3) + text.substring(4));
        }
        List<String> tokens = new ArrayList<>();
        for (String token : text.split("[\\s,]+")) {
            if (!token.isEmpty()) {
                tokens.add(token);
            }
        }
        return tokens;
    }
}
