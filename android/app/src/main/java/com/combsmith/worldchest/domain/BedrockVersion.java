package com.combsmith.worldchest.domain;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.Objects;

/** Five-part Minecraft Bedrock version tuple matching src/worldchest/domain/models.py. */
public final class BedrockVersion implements Comparable<BedrockVersion> {
    private final int[] parts;

    public BedrockVersion(int[] rawParts) {
        if (rawParts == null || rawParts.length == 0 || rawParts.length > 5) {
            throw new IllegalArgumentException("BedrockVersion requires 1 to 5 parts");
        }
        this.parts = new int[5];
        for (int i = 0; i < rawParts.length; i++) {
            if (rawParts[i] < 0) {
                throw new IllegalArgumentException("Negative Bedrock version component: " + rawParts[i]);
            }
            this.parts[i] = rawParts[i];
        }
    }

    public static BedrockVersion fromList(List<Integer> list) {
        if (list == null || list.isEmpty() || list.size() > 5) {
            throw new IllegalArgumentException("BedrockVersion list requires 1 to 5 elements");
        }
        int[] arr = new int[list.size()];
        for (int i = 0; i < list.size(); i++) {
            Integer item = list.get(i);
            if (item == null || item < 0) {
                throw new IllegalArgumentException("Invalid Bedrock version element: " + item);
            }
            arr[i] = item;
        }
        return new BedrockVersion(arr);
    }

    public static BedrockVersion parse(String versionStr) {
        if (versionStr == null || versionStr.trim().isEmpty()) {
            throw new IllegalArgumentException("Bedrock version string cannot be empty");
        }
        String[] tokens = versionStr.trim().split("\\.", -1);
        if (tokens.length > 5) {
            throw new IllegalArgumentException("Too many components in Bedrock version: " + versionStr);
        }
        int[] parsed = new int[tokens.length];
        for (int i = 0; i < tokens.length; i++) {
            String token = tokens[i];
            if (token.isEmpty() || !allDigits(token)) {
                throw new IllegalArgumentException("Invalid Bedrock version string: " + versionStr);
            }
            parsed[i] = Integer.parseInt(token);
        }
        return new BedrockVersion(parsed);
    }

    private static boolean allDigits(String s) {
        for (int i = 0; i < s.length(); i++) {
            if (!Character.isDigit(s.charAt(i))) {
                return false;
            }
        }
        return true;
    }

    public List<Integer> toList() {
        List<Integer> list = new ArrayList<>(5);
        for (int part : parts) {
            list.add(part);
        }
        return list;
    }

    @Override
    public int compareTo(BedrockVersion other) {
        for (int i = 0; i < 5; i++) {
            int cmp = Integer.compare(this.parts[i], other.parts[i]);
            if (cmp != 0) {
                return cmp;
            }
        }
        return 0;
    }

    @Override
    public String toString() {
        int end = 5;
        while (end > 3 && parts[end - 1] == 0) {
            end--;
        }
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < end; i++) {
            if (i > 0) {
                sb.append('.');
            }
            sb.append(parts[i]);
        }
        return sb.toString();
    }

    @Override
    public boolean equals(Object o) {
        if (this == o) {
            return true;
        }
        if (!(o instanceof BedrockVersion other)) {
            return false;
        }
        return Arrays.equals(parts, other.parts);
    }

    @Override
    public int hashCode() {
        return Objects.hash(Arrays.hashCode(parts));
    }
}
