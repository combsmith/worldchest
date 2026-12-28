package com.combsmith.worldchest.domain;

/** Raised when an operation runs without active adult parent or guardian consent. */
public class ConsentRequiredException extends WorldChestException {
    public ConsentRequiredException(String message) {
        super(message);
    }
}
