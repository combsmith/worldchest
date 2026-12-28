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
    private Runnable afterPermission;

    PairingSetupFlow(Host host) {
        this.host = host;
    }

    void openWirelessDebugging() {
        if (!host.developerOptionsEnabled()) {
            host.explainDeveloperOptions();
            return;
        }
        withNotification(host::openWirelessDebugging);
    }

    void postNotificationOnly() {
        withNotification(() -> { });
    }

    /** Call for either answer: whether the notification can be shown is checked again. */
    void onNotificationPermissionResult() {
        Runnable next = afterPermission;
        afterPermission = null;
        if (next != null) {
            postThen(next);
        }
    }

    private void withNotification(Runnable next) {
        if (host.needsNotificationPermission()) {
            afterPermission = next;
            host.requestNotificationPermission();
            return;
        }
        postThen(next);
    }

    private void postThen(Runnable next) {
        if (!host.canShowNotification()) {
            host.explainNotificationsOff(next);
            return;
        }
        host.postNotification();
        next.run();
    }
}
