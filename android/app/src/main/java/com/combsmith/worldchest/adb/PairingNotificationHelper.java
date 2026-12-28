package com.combsmith.worldchest.adb;

import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.os.Build;

import androidx.core.app.NotificationCompat;
import androidx.core.app.RemoteInput;

import com.combsmith.worldchest.R;
import com.combsmith.worldchest.domain.BrandCompliance;

/** Builds and posts the inline RemoteInput notification for Wireless Debugging pairing. */
public final class PairingNotificationHelper {
    public static final String CHANNEL_ID = "worldchest_pairing";
    public static final String ACTION_SUBMIT_PAIRING = "com.combsmith.worldchest.SUBMIT_PAIRING";
    public static final String KEY_PAIRING_INPUT = "pairing_input";
    public static final int NOTIFICATION_ID = 4101;

    private PairingNotificationHelper() {
    }

    public static void ensureChannel(Context context) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            NotificationChannel channel = new NotificationChannel(
                    CHANNEL_ID,
                    context.getString(R.string.pairing_channel_name),
                    NotificationManager.IMPORTANCE_HIGH);
            channel.setDescription(context.getString(R.string.pairing_channel_desc));
            NotificationManager manager = context.getSystemService(NotificationManager.class);
            if (manager != null) {
                manager.createNotificationChannel(channel);
            }
        }
    }

    /** False when the app's notifications, or this one kind, are turned off in Settings. */
    public static boolean canShow(Context context) {
        ensureChannel(context);
        NotificationManager manager = context.getSystemService(NotificationManager.class);
        if (manager == null || !manager.areNotificationsEnabled()) {
            return false;
        }
        NotificationChannel channel = manager.getNotificationChannel(CHANNEL_ID);
        return channel != null && channel.getImportance() != NotificationManager.IMPORTANCE_NONE;
    }

    public static void postPairingNotification(Context context) {
        ensureChannel(context);
        Intent intent = new Intent(context, PairingNotificationReceiver.class);
        intent.setAction(ACTION_SUBMIT_PAIRING);
        int flags = PendingIntent.FLAG_UPDATE_CURRENT;
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            flags |= PendingIntent.FLAG_MUTABLE;
        }
        PendingIntent pendingIntent = PendingIntent.getBroadcast(context, 0, intent, flags);
        RemoteInput remoteInput = new RemoteInput.Builder(KEY_PAIRING_INPUT)
                .setLabel("port code (example: 37123 482910)")
                .build();
        NotificationCompat.Action action = new NotificationCompat.Action.Builder(
                android.R.drawable.ic_menu_send,
                "Pair Device",
                pendingIntent)
                .addRemoteInput(remoteInput)
                .build();
        NotificationCompat.Builder builder = new NotificationCompat.Builder(context, CHANNEL_ID)
                .setSmallIcon(android.R.drawable.stat_sys_data_bluetooth)
                .setContentTitle("WorldChest Wireless Pairing")
                .setContentText("Enter pairing port and 6-digit code separated by a space.")
                .setSubText(BrandCompliance.OFFICIAL_DISCLAIMER)
                .setPriority(NotificationCompat.PRIORITY_HIGH)
                .setAutoCancel(true)
                .addAction(action);
        NotificationManager manager = context.getSystemService(NotificationManager.class);
        if (manager != null) {
            manager.notify(NOTIFICATION_ID, builder.build());
        }
    }
}
