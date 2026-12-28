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

    /** Asks for the pairing code. */
    public static void postPairingNotification(Context context) {
        post(context, context.getString(R.string.pairing_notification_text), true);
    }

    static void postProgress(Context context) {
        post(context, context.getString(R.string.pairing_notification_progress), false);
    }

    /** A failure keeps the reply button, so the parent can try again from the same place. */
    static void postResult(Context context, PairingAttempt.Result result) {
        post(context, result.message(), !result.paired());
    }

    private static void post(Context context, String text, boolean canReply) {
        ensureChannel(context);
        NotificationManager manager = context.getSystemService(NotificationManager.class);
        if (manager == null) {
            return;
        }
        NotificationCompat.Builder builder = new NotificationCompat.Builder(context, CHANNEL_ID)
                .setSmallIcon(android.R.drawable.stat_sys_data_bluetooth)
                .setContentTitle("WorldChest Wireless Pairing")
                .setContentText(text)
                .setStyle(new NotificationCompat.BigTextStyle().bigText(text))
                .setSubText(BrandCompliance.OFFICIAL_DISCLAIMER)
                .setPriority(NotificationCompat.PRIORITY_HIGH)
                .setAutoCancel(!canReply);
        Intent launch = context.getPackageManager().getLaunchIntentForPackage(context.getPackageName());
        if (launch != null) {
            builder.setContentIntent(
                    PendingIntent.getActivity(context, 0, launch, PendingIntent.FLAG_IMMUTABLE));
        }
        if (canReply) {
            builder.addAction(replyAction(context));
        }
        manager.notify(NOTIFICATION_ID, builder.build());
    }

    private static NotificationCompat.Action replyAction(Context context) {
        Intent intent = new Intent(context, PairingNotificationReceiver.class);
        intent.setAction(ACTION_SUBMIT_PAIRING);
        int flags = PendingIntent.FLAG_UPDATE_CURRENT;
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            flags |= PendingIntent.FLAG_MUTABLE;
        }
        RemoteInput remoteInput = new RemoteInput.Builder(KEY_PAIRING_INPUT)
                .setLabel(context.getString(R.string.pairing_notification_reply_hint))
                .build();
        return new NotificationCompat.Action.Builder(
                android.R.drawable.ic_menu_send,
                context.getString(R.string.pairing_notification_reply),
                PendingIntent.getBroadcast(context, 0, intent, flags))
                .addRemoteInput(remoteInput)
                .build();
    }
}
