package com.combsmith.worldchest.domain;

/** Base runtime exception for expected WorldChest domain and workflow failures. */
public class WorldChestException extends RuntimeException {
    public WorldChestException(String message) {
        super(message);
    }

    public WorldChestException(String message, Throwable cause) {
        super(message, cause);
    }
}
