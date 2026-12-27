package com.combsmith.worldchest.domain;

/** Raised when ADB or storage access fails. */
public class DeviceAccessException extends WorldChestException {
    public DeviceAccessException(String message) {
        super(message);
    }

    public DeviceAccessException(String message, Throwable cause) {
        super(message, cause);
    }
}
