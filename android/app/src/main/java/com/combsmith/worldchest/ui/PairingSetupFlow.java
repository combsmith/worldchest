package com.combsmith.worldchest.ui;

/** Decides what the parent sees between tapping a pairing button and reaching the right page. */
final class PairingSetupFlow {

    /** The phone and its screens. */
    interface Host {
        boolean developerOptionsEnabled();

        boolean needsNotificationPermission();

        boolean canShowNotification();

        void explainDeveloperOptions();

        void requestNotificationPermission();

        void postNotification();

        void explainNotificationsOff(Runnable continueAnyway);

        void openWirelessDebugging();
    }

    private final Host host;
    /** What to do once the permission answer arrives; plain ints so it survives a saved state. */
    static final int NOTHING_PENDING = 0;
    static final int PENDING_POST_ONLY = 1;
    static final int PENDING_OPEN_PAGE = 2;

    private int pending = NOTHING_PENDING;

    PairingSetupFlow(Host host) {
        this.host = host;
    }

    void openWirelessDebugging() {
        if (!host.developerOptionsEnabled()) {
            host.explainDeveloperOptions();
            return;
        }
        withNotification(PENDING_OPEN_PAGE);
    }

    void postNotificationOnly() {
        withNotification(PENDING_POST_ONLY);
    }

    /** Call for either answer: whether the notification can be shown is checked again. */
    void onNotificationPermissionResult() {
        int action = pending;
        pending = NOTHING_PENDING;
        if (action != NOTHING_PENDING) {
            postThen(action);
        }
    }

    /** The action waiting on the permission answer, to be saved with the activity state. */
    int pendingAction() {
        return pending;
    }

    /** Puts back an action saved by {@link #pendingAction()} after the activity is recreated. */
    void restorePendingAction(int action) {
        pending = action == PENDING_POST_ONLY || action == PENDING_OPEN_PAGE ? action : NOTHING_PENDING;
    }

    private void withNotification(int action) {
        if (host.needsNotificationPermission()) {
            pending = action;
            host.requestNotificationPermission();
            return;
        }
        postThen(action);
    }

    private Runnable continuation(int action) {
        return action == PENDING_OPEN_PAGE ? host::openWirelessDebugging : () -> { };
    }

    private void postThen(int action) {
        Runnable next = continuation(action);
        if (!host.canShowNotification()) {
            host.explainNotificationsOff(next);
            return;
        }
        host.postNotification();
        next.run();
    }
}
