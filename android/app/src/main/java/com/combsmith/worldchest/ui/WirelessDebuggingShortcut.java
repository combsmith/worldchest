package com.combsmith.worldchest.ui;

import android.content.ActivityNotFoundException;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.provider.Settings;
import android.service.quicksettings.TileService;
import java.util.function.BooleanSupplier;

/** Opens the Wireless debugging page, which phone makers list in different places. */
final class WirelessDebuggingShortcut {
    private static final String SETTINGS_PACKAGE = "com.android.settings";
    private static final String TILE_CLASS =
            "com.android.settings.development.qstile.DevelopmentTiles$WirelessDebugging";
    private static final String HIGHLIGHT_EXTRA = ":settings:fragment_args_key";
    private static final String WIRELESS_DEBUGGING_KEY = "toggle_adb_wireless";

    /** What the parent now sees. */
    enum Opened { WIRELESS_DEBUGGING, DEVELOPER_OPTIONS, NOTHING }

    private WirelessDebuggingShortcut() {
    }

    static boolean developerOptionsEnabled(Context context) {
        return Settings.Global.getInt(
                context.getContentResolver(), Settings.Global.DEVELOPMENT_SETTINGS_ENABLED, 0) == 1;
    }

    /** Where to tap seven times to turn on Developer options, starting from Settings. */
    static String buildNumberPath(String manufacturer, boolean tablet) {
        String about = tablet ? "About tablet" : "About phone";
        return "samsung".equalsIgnoreCase(manufacturer)
                ? about + " > Software information > Build number"
                : about + " > Build number";
    }

    static Opened open(Context context) {
        // Android's own Quick Settings tile uses this intent to open the page directly.
        Intent page = new Intent(TileService.ACTION_QS_TILE_PREFERENCES)
                .setPackage(SETTINGS_PACKAGE)
                .putExtra(Intent.EXTRA_COMPONENT_NAME, new ComponentName(SETTINGS_PACKAGE, TILE_CLASS));
        Intent list = new Intent(Settings.ACTION_APPLICATION_DEVELOPMENT_SETTINGS)
                .putExtra(HIGHLIGHT_EXTRA, WIRELESS_DEBUGGING_KEY);
        return openFirst(() -> start(context, page), () -> start(context, list));
    }

    static Opened openFirst(BooleanSupplier page, BooleanSupplier list) {
        if (page.getAsBoolean()) {
            return Opened.WIRELESS_DEBUGGING;
        }
        return list.getAsBoolean() ? Opened.DEVELOPER_OPTIONS : Opened.NOTHING;
    }

    static boolean openAboutPhone(Context context) {
        return start(context, new Intent(Settings.ACTION_DEVICE_INFO_SETTINGS));
    }

    private static boolean start(Context context, Intent intent) {
        try {
            // A separate task, so opening WorldChest again shows WorldChest and not this page.
            context.startActivity(intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
            return true;
        } catch (ActivityNotFoundException | SecurityException exc) {
            return false;
        }
    }
}
