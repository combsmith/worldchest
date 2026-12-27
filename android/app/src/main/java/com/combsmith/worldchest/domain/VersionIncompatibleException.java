package com.combsmith.worldchest.domain;

/** Raised when a target Bedrock build is older than a world's minimum required build. */
public class VersionIncompatibleException extends WorldChestException {
    public VersionIncompatibleException(String message) {
        super(message);
    }
}
