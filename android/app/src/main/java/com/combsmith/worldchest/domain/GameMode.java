package com.combsmith.worldchest.domain;

/** Minecraft Bedrock GameType integer values stored in level.dat. */
public enum GameMode {
    SURVIVAL(0),
    CREATIVE(1),
    ADVENTURE(2),
    SPECTATOR(6),
    UNKNOWN(-1);

    private final int value;

    GameMode(int value) {
        this.value = value;
    }

    public int value() {
        return value;
    }

    public static GameMode fromInt(int raw) {
        for (GameMode mode : values()) {
            if (mode.value == raw) {
                return mode;
            }
        }
        return UNKNOWN;
    }
}
