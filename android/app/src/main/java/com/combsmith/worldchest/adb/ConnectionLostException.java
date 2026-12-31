package com.combsmith.worldchest.adb;

import com.combsmith.worldchest.domain.DeviceAccessException;

/** The connection to the device dropped: an I/O failure on the stream, or a reply with no exit code. */
public final class ConnectionLostException extends DeviceAccessException {
    public ConnectionLostException(String message, Throwable cause) {
        super(message, cause);
    }
}
