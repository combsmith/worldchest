package com.combsmith.worldchest.adb;

import android.content.Context;
import android.content.SharedPreferences;

/** Remembers that this phone accepted WorldChest's key, so the app doesn't ask to pair again. */
public final class PairingMemory {
    private static final String PREFS_NAME = "worldchest_pairing";
    private static final String KEY_PAIRED = "paired";
    private static final String KEY_CONNECT_NEXT = "connect_next";

    private final SharedPreferences prefs;
    // Held here because SharedPreferences keeps only a weak reference to its listeners.
    private SharedPreferences.OnSharedPreferenceChangeListener listener;
    // Bumped on every watch and stop, so a callback already queued for an old registration is dropped.
    private int watchGeneration;

    public PairingMemory(Context context) {
        prefs = context.getApplicationContext().getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE);
    }

    public boolean isPaired() {
        return prefs.getBoolean(KEY_PAIRED, false);
    }

    public void markPaired() {
        prefs.edit().putBoolean(KEY_PAIRED, true).apply();
    }

    /** Paired from the notification: the app should connect once the parent comes back to it. */
    void markPairedOutsideApp() {
        prefs.edit().putBoolean(KEY_PAIRED, true).putBoolean(KEY_CONNECT_NEXT, true).apply();
    }

    /** Runs the callback on the main thread whenever pairing finishes, until {@link #stopWatching()}. */
    public void watch(Runnable onChange) {
        stopWatching();
        int generation = ++watchGeneration;
        listener = (changed, key) -> {
            if (generation == watchGeneration) {
                onChange.run();
            }
        };
        prefs.registerOnSharedPreferenceChangeListener(listener);
    }

    public void stopWatching() {
        watchGeneration++;
        if (listener != null) {
            prefs.unregisterOnSharedPreferenceChangeListener(listener);
            listener = null;
        }
    }

    /** True once after pairing from the notification. */
    public boolean takeConnectNext() {
        boolean connectNext = prefs.getBoolean(KEY_CONNECT_NEXT, false);
        if (connectNext) {
            prefs.edit().remove(KEY_CONNECT_NEXT).apply();
        }
        return connectNext;
    }
}
