package com.combsmith.worldchest.domain;

/** Raised when a requested snapshot or receipt identifier does not exist. */
public class SnapshotNotFoundException extends WorldChestException {
    public SnapshotNotFoundException(String message) {
        super(message);
    }
}
