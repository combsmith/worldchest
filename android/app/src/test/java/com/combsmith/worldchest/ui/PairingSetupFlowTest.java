package com.combsmith.worldchest.ui;

import static org.junit.Assert.assertEquals;

import java.util.ArrayList;
import java.util.List;
import org.junit.Test;

public class PairingSetupFlowTest {
    private final FakePhone phone = new FakePhone();
    private final PairingSetupFlow flow = new PairingSetupFlow(phone);

    /** Records what the parent would see, in order. */
    private static final class FakePhone implements PairingSetupFlow.Host {
        private final List<String> shown = new ArrayList<>();
        private boolean developerOptions = true;
        private boolean permissionNeeded;
        private boolean notificationsAllowed = true;
        private Runnable continueAnyway;

        @Override
        public boolean developerOptionsEnabled() {
            return developerOptions;
        }

        @Override
        public boolean needsNotificationPermission() {
            return permissionNeeded;
        }

        @Override
        public boolean canShowNotification() {
            return notificationsAllowed;
        }

        @Override
        public void explainDeveloperOptions() {
            shown.add("developer options help");
        }

        @Override
        public void requestNotificationPermission() {
            shown.add("permission request");
        }

        @Override
        public void postNotification() {
            shown.add("notification");
        }

        @Override
        public void explainNotificationsOff(Runnable next) {
            shown.add("notifications help");
            continueAnyway = next;
        }

        @Override
        public void openWirelessDebugging() {
            shown.add("wireless debugging");
        }
    }

    @Test
    public void postsTheNotificationBeforeOpeningThePage() {
        flow.openWirelessDebugging();
        assertEquals(List.of("notification", "wireless debugging"), phone.shown);
    }

    @Test
    public void explainsDeveloperOptionsWhenTheyAreOff() {
        phone.developerOptions = false;
        flow.openWirelessDebugging();
        assertEquals(List.of("developer options help"), phone.shown);
    }

    @Test
    public void continuesOnceTheParentAllowsNotifications() {
        phone.permissionNeeded = true;
        phone.notificationsAllowed = false;
        flow.openWirelessDebugging();
        assertEquals(List.of("permission request"), phone.shown);

        phone.notificationsAllowed = true;
        flow.onNotificationPermissionResult();
        flow.onNotificationPermissionResult();
        assertEquals(List.of("permission request", "notification", "wireless debugging"), phone.shown);
    }

    @Test
    public void refusedPermissionIsExplainedAndTheParentCanStillContinue() {
        phone.permissionNeeded = true;
        phone.notificationsAllowed = false;
        flow.openWirelessDebugging();
        flow.onNotificationPermissionResult();
        assertEquals(List.of("permission request", "notifications help"), phone.shown);

        phone.continueAnyway.run();
        assertEquals("wireless debugging", phone.shown.get(2));
    }

    @Test
    public void blockedNotificationsAreExplainedWithoutAskingForPermission() {
        phone.notificationsAllowed = false;
        flow.openWirelessDebugging();
        assertEquals(List.of("notifications help"), phone.shown);
    }

    @Test
    public void postingAloneDoesNotOpenThePage() {
        flow.postNotificationOnly();
        assertEquals(List.of("notification"), phone.shown);
    }

    @Test
    public void pendingActionSurvivesActivityRecreation() {
        phone.permissionNeeded = true;
        phone.notificationsAllowed = false;
        flow.openWirelessDebugging();
        int saved = flow.pendingAction();

        FakePhone newPhone = new FakePhone();
        newPhone.permissionNeeded = true;
        PairingSetupFlow recreated = new PairingSetupFlow(newPhone);
        recreated.restorePendingAction(saved);
        newPhone.notificationsAllowed = true;
        recreated.onNotificationPermissionResult();
        assertEquals(List.of("notification", "wireless debugging"), newPhone.shown);
    }

    @Test
    public void unknownSavedActionIsIgnored() {
        flow.restorePendingAction(99);
        flow.onNotificationPermissionResult();
        assertEquals(List.of(), phone.shown);
    }
}
