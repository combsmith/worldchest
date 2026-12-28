package com.combsmith.worldchest.adb;

import android.app.NotificationManager;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.os.Bundle;

import androidx.core.app.NotificationCompat;
import androidx.core.app.RemoteInput;

import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** Receives inline RemoteInput pairing values (port + 6-digit code) from the notification shade. */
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
        CharSequence rawSeq = remoteInput.getCharSequence(PairingNotificationHelper.KEY_PAIRING_INPUT);
        String raw = rawSeq == null ? "" : rawSeq.toString().trim();
        PendingResult pendingResult = goAsync();
        ExecutorService exec = Executors.newSingleThreadExecutor();
        exec.execute(() -> {
            try {
                String message;
                try {
                    String[] parts = raw.split("\\s+");
                    if (parts.length != 2) {
                        throw new IllegalArgumentException("Expected '<port> <6-digit-code>'");
                    }
                    int port = Integer.parseInt(parts[0]);
                    String code = parts[1];
                    WorldChestAdbManager manager = WorldChestAdbManager.getInstance(context);
                    boolean paired = manager.pairLoopback(port, code);
                    message = paired
                            ? "Paired! Return to WorldChest and tap Connect & Run Doctor."
                            : "Pairing returned false. Open WorldChest to retry.";
                } catch (RuntimeException exc) {
                    message = "Pairing failed: " + exc.getMessage();
                }
                NotificationManager nm = context.getSystemService(NotificationManager.class);
                if (nm != null) {
                    PairingNotificationHelper.ensureChannel(context);
                    nm.notify(
                            PairingNotificationHelper.NOTIFICATION_ID,
                            new NotificationCompat.Builder(context, PairingNotificationHelper.CHANNEL_ID)
                                    .setSmallIcon(android.R.drawable.stat_sys_data_bluetooth)
                                    .setContentTitle("WorldChest Wireless Pairing")
                                    .setContentText(message)
                                    .setSubText(com.combsmith.worldchest.domain.BrandCompliance.OFFICIAL_DISCLAIMER)
                                    .setAutoCancel(true)
                                    .build());
                }
            } finally {
                pendingResult.finish();
                exec.shutdown();
            }
        });
    }
}
