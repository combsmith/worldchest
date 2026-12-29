package com.combsmith.worldchest.ui;

/** What Step 3 shows: the pairing fields are only needed until this phone is paired. */
final class PairingPanel {
    private boolean paired;
    private boolean fieldsRequested;

    PairingPanel(boolean paired) {
        this.paired = paired;
    }

    void onPaired() {
        paired = true;
        fieldsRequested = false;
    }

    void toggleFields() {
        fieldsRequested = !fieldsRequested;
    }

    boolean fieldsVisible() {
        return !paired || fieldsRequested;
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
                ? "Check that Wireless debugging is on, then try again. If that doesn't help, use Pairing options."
                : "Pair this phone first.";
        return "Couldn't connect. " + help + " (" + reason + ")";
    }
}
