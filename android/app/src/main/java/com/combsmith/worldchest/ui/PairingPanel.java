package com.combsmith.worldchest.ui;

/** What Step 3 shows: the pairing fields are only needed until this phone is paired. */
final class PairingPanel {
    private boolean paired;
    private boolean fieldsRequested;
    private boolean connectPortNeeded;

    PairingPanel(boolean paired) {
        this.paired = paired;
    }

    boolean isPaired() {
        return paired;
    }

    void onPaired() {
        paired = true;
        fieldsRequested = false;
    }

    void onConnected() {
        onPaired();
        connectPortNeeded = false;
    }

    /** The port is found automatically, so it is only worth asking for after that failed. */
    void onConnectFailed() {
        connectPortNeeded = true;
    }

    void toggleFields() {
        fieldsRequested = !fieldsRequested;
    }

    boolean fieldsVisible() {
        return !paired || fieldsRequested;
    }

    boolean connectPortVisible() {
        return fieldsVisible() || connectPortNeeded;
    }

    /** Hidden before pairing, when the fields are always shown. */
    boolean toggleVisible() {
        return paired;
    }

    String idleStatus() {
        return paired ? "Paired with this phone. Tap Connect & Run Doctor." : "Not paired yet.";
    }

    String connectFailed(String reason) {
        String help = paired
                ? "Check that Wireless debugging is on, then try again. If that doesn't help, enter "
                        + "the port shown there under IP address & Port as the Connect port."
                : "Pair this phone first.";
        return "Couldn't connect. " + help + " (" + reason + ")";
    }
}
