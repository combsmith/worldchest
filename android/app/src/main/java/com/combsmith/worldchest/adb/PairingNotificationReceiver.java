package com.combsmith.worldchest.adb;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.os.Bundle;

import androidx.core.app.RemoteInput;

import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** Receives the pairing code typed into the notification and reports the result there. */
public final class PairingNotificationReceiver extends BroadcastReceiver {
    @Override
    public void onReceive(Context context, Intent intent) {
        if (!PairingNotificationHelper.ACTION_SUBMIT_PAIRING.equals(intent.getAction())) {
            return;
        }
        Bundle remoteInput = RemoteInput.getResultsFromIntent(intent);
        if (remoteInput == null) {
            return;
        }
        CharSequence typed = remoteInput.getCharSequence(PairingNotificationHelper.KEY_PAIRING_INPUT);
        String reply = typed == null ? "" : typed.toString();
        PendingResult pendingResult = goAsync();
        ExecutorService exec = Executors.newSingleThreadExecutor();
        exec.execute(() -> {
            try {
                PairingNotificationHelper.postProgress(context);
                PairingAttempt.Result result = pair(context, reply);
                if (result.paired()) {
                    new PairingMemory(context).markPairedOutsideApp();
                }
                PairingNotificationHelper.postResult(context, result);
            } finally {
                pendingResult.finish();
                exec.shutdown();
            }
        });
    }

    private static PairingAttempt.Result pair(Context context, String reply) {
        try {
            return WorldChestAdbManager.getInstance(context).pairFromReply(reply);
        } catch (RuntimeException exc) {
            return new PairingAttempt.Result(false, "Pairing couldn't start: " + exc.getMessage());
        }
    }
}
