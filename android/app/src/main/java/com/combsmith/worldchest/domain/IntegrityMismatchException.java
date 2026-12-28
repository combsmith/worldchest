package com.combsmith.worldchest.domain;

/** Raised when a vault blob or metadata document is missing, truncated, or fails verification. */
public class IntegrityMismatchException extends WorldChestException {
    public IntegrityMismatchException(String message) {
        super(message);
    }

    public IntegrityMismatchException(String message, Throwable cause) {
        super(message, cause);
    }
}
