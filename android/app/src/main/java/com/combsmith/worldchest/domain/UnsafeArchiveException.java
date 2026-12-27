package com.combsmith.worldchest.domain;

/** Raised when an archive, tar stream, NBT payload, or path violates safety boundaries. */
public class UnsafeArchiveException extends WorldChestException {
    public UnsafeArchiveException(String message) {
        super(message);
    }

    public UnsafeArchiveException(String message, Throwable cause) {
        super(message, cause);
    }
}
