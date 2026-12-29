package com.combsmith.worldchest.vault;

import com.combsmith.worldchest.domain.WorldChestException;
import com.combsmith.worldchest.domain.WorldFileFilter;

import java.io.IOException;
import java.nio.file.AtomicMoveNotSupportedException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.List;
import java.util.stream.Stream;

/** POSIX filesystem StorageTarget used for JVM tests and local directory vaults. */
public final class FileStorageTarget implements StorageTarget {
    private final Path rootDir;

    public FileStorageTarget(java.io.File rootDir) {
        this.rootDir = rootDir.toPath().toAbsolutePath().normalize();
    }

    private Path resolveSafe(String relativeVaultPath) {
        String safe = WorldFileFilter.validateSafeRelativePath(relativeVaultPath);
        Path target = rootDir.resolve(safe).normalize();
        if (!target.startsWith(rootDir)) {
            throw new WorldChestException("Vault path escapes root directory: " + relativeVaultPath);
        }
        return target;
    }

    @Override
    public String getDisplayLabel() {
        return rootDir.toString();
    }

    @Override
    public boolean exists(String relativeVaultPath) {
        return Files.isRegularFile(resolveSafe(relativeVaultPath));
    }

    @Override
    public byte[] readBytes(String relativeVaultPath) {
        Path target = resolveSafe(relativeVaultPath);
        if (Files.isSymbolicLink(target)) {
            throw new WorldChestException("Refusing symlink inside vault: " + target);
        }
        try {
            return Files.readAllBytes(target);
        } catch (IOException exc) {
            throw new WorldChestException("Failed to read vault file " + relativeVaultPath, exc);
        }
    }

    @Override
    public byte[] readBytesBounded(String relativeVaultPath, long maxBytes) {
        Path target = resolveSafe(relativeVaultPath);
        if (Files.isSymbolicLink(target)) {
            throw new WorldChestException("Refusing symlink inside vault: " + target);
        }
        try {
            if (Files.size(target) > maxBytes) {
                return null;
            }
            try (java.io.InputStream in = Files.newInputStream(target)) {
                byte[] data = in.readNBytes((int) Math.min(maxBytes, Integer.MAX_VALUE - 8) + 1);
                return data.length > maxBytes ? null : data;
            }
        } catch (IOException exc) {
            throw new WorldChestException("Failed to read vault file " + relativeVaultPath, exc);
        }
    }

    @Override
    public void writeImmutableBytes(String relativeVaultPath, byte[] data) {
        Path target = resolveSafe(relativeVaultPath);
        if (Files.isRegularFile(target)) {
            try {
                if (Arrays.equals(Files.readAllBytes(target), data)) {
                    return;
                }
            } catch (IOException ignored) {
                // Heal unreadable/corrupt file via atomicWrite below.
            }
        }
        atomicWrite(target, data);
    }

    @Override
    public void writeMutableBytes(String relativeVaultPath, byte[] data) {
        Path target = resolveSafe(relativeVaultPath);
        atomicWrite(target, data);
    }

    private void atomicWrite(Path target, byte[] data) {
        try {
            Files.createDirectories(target.getParent());
            Path tmp = Files.createTempFile(target.getParent(), "." + target.getFileName() + ".", ".tmp");
            try {
                Files.write(tmp, data);
                try {
                    Files.move(tmp, target, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
                } catch (AtomicMoveNotSupportedException ignored) {
                    Files.move(tmp, target, StandardCopyOption.REPLACE_EXISTING);
                }
            } finally {
                Files.deleteIfExists(tmp);
            }
        } catch (IOException exc) {
            throw new WorldChestException("Failed to write vault file " + target.getFileName(), exc);
        }
    }

    @Override
    public List<String> listChildren(String relativeDirPath) {
        Path dir = relativeDirPath == null || relativeDirPath.isEmpty()
                ? rootDir
                : resolveSafe(relativeDirPath);
        if (!Files.isDirectory(dir)) {
            return List.of();
        }
        List<String> names = new ArrayList<>();
        try (Stream<Path> stream = Files.list(dir)) {
            stream.forEach(p -> names.add(p.getFileName().toString()));
        } catch (IOException exc) {
            throw new WorldChestException("Failed to list vault directory " + relativeDirPath, exc);
        }
        Collections.sort(names);
        return names;
    }
}
