package com.combsmith.worldchest.adb;

import com.combsmith.worldchest.domain.BedrockVersion;
import com.combsmith.worldchest.domain.DeviceAccessException;
import com.combsmith.worldchest.domain.StorageLocation;
import com.combsmith.worldchest.domain.UnsafeArchiveException;
import com.combsmith.worldchest.domain.WorldChestException;
import com.combsmith.worldchest.domain.WorldFileFilter;

import org.apache.commons.compress.archivers.tar.TarArchiveEntry;
import org.apache.commons.compress.archivers.tar.TarArchiveInputStream;
import org.apache.commons.compress.archivers.tar.TarArchiveOutputStream;
import org.apache.commons.compress.compressors.gzip.GzipCompressorOutputStream;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.TreeMap;
import java.util.TreeSet;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Pure Java ADB command builders, parsers, and tar safety validators mirroring adb.py. */
public final class AdbScripts {
    public static final String MINECRAFT_PACKAGE = "com.mojang.minecraftpe";
    public static final String REMOTE_FILES_DIR = "/sdcard/Android/data/" + MINECRAFT_PACKAGE + "/files";
    public static final String REMOTE_GAMES_DIR = REMOTE_FILES_DIR + "/games";
    public static final String REMOTE_COM_MOJANG = REMOTE_GAMES_DIR + "/com.mojang";
    public static final String REMOTE_WORLDS_DIR = REMOTE_COM_MOJANG + "/minecraftWorlds";
    public static final String REMOTE_TMP_DIR = "/data/local/tmp";
    public static final String STAGED_MARKER_PREFIX = "WORLDCHEST_STAGED=";
    private static final String ROLLED_BACK_MARKER_PREFIX = "WORLDCHEST_ROLLED_BACK=";
    private static final String NESTED = "nested";
    private static final String RESTORE_STATE_MARKER_PREFIX = "WORLDCHEST_RESTORE_STATE=";
    private static final String PHASE_STAGING = "staging";
    private static final String PHASE_EMPTY = "empty";
    private static final String PHASE_RESTORED = "restored";
    private static final String PHASE_ROLLED_BACK = "rolledback";
    public static final int MAX_ENTRIES = 10_000;
    public static final long DEFAULT_MAX_TAR_BYTES = 512L * 1024L * 1024L;

    private static final Pattern VERSION_NAME_RE =
            Pattern.compile("versionName=([0-9]+(?:\\.[0-9]+){0,4})");
    private static final Pattern ALLOW_BACKUP_RE = Pattern.compile("\\bALLOW_BACKUP\\b");
    private static final Pattern DATA_EXTRACTION_RULES_RE =
            Pattern.compile("\\bdataExtractionRules\\s*=\\s*([^\\s,\\]]+)");
    private static final Pattern TIMESTAMP_TAG_RE = Pattern.compile("^[A-Za-z0-9._\\-]{1,64}$");
    private static final Pattern PAIRING_CODE_RE = Pattern.compile("^[0-9]{6}$");
    private static final String STORAGE_MODE_HINT =
            "No worlds were found in External storage. Switching Minecraft Settings > Storage > "
                    + "File Storage Location to 'External' does not move pre-existing Application worlds.";

    public record DumpsysInfo(
            boolean installed, BedrockVersion version, Boolean allowBackup, String dataExtractionRules) {
    }

    public record WorldsProbe(StorageLocation storageLocation, List<String> worldIds, String warning) {
    }

    public record RestoreBundle(byte[] tarGzBytes, Set<String> worldIds) {
    }

    /** How a restore stands on the device, whether or not its result ever arrived. */
    public enum RestoreState {
        RUNNING,
        RESTORED_KEPT_PREVIOUS,
        /** Restored on a device that had no library before. */
        RESTORED,
        UNCHANGED,
        INTERRUPTED,
        /** Interrupted, and the previous library sits inside games, at {@link #nestedPath}. */
        INTERRUPTED_NESTED
    }

    private AdbScripts() {
    }

    public static String posixQuote(String value) {
        return "'" + value.replace("'", "'\"'\"'") + "'";
    }

    public static String validateTimestampTag(String tag) {
        if (tag == null || !TIMESTAMP_TAG_RE.matcher(tag).matches()) {
            throw new UnsafeArchiveException("Invalid restore timestamp tag: " + tag);
        }
        return tag;
    }

    public static String validatePairingCode(String code) {
        if (code == null || !PAIRING_CODE_RE.matcher(code).matches()) {
            throw new UnsafeArchiveException("Wireless ADB pairing code must be exactly 6 digits");
        }
        return code;
    }

    public static int validatePort(int port) {
        if (port < 1 || port > 65_535) {
            throw new UnsafeArchiveException("Port out of range (1-65535): " + port);
        }
        return port;
    }

    public static DumpsysInfo parseDumpsysPackage(String text) {
        if (text == null
                || text.contains("Unable to find package")
                || !text.contains("Package [" + MINECRAFT_PACKAGE + "]")) {
            return new DumpsysInfo(false, null, null, null);
        }
        Matcher vm = VERSION_NAME_RE.matcher(text);
        BedrockVersion version = vm.find() ? BedrockVersion.parse(vm.group(1)) : null;
        boolean allowBackup = ALLOW_BACKUP_RE.matcher(text).find();
        Matcher rules = DATA_EXTRACTION_RULES_RE.matcher(text);
        String rulesVal = null;
        if (rules.find()) {
            String candidate = rules.group(1).trim();
            if (!candidate.isEmpty() && !"null".equalsIgnoreCase(candidate)) {
                rulesVal = candidate;
            }
        }
        return new DumpsysInfo(true, version, allowBackup, rulesVal);
    }

    public static WorldsProbe classifyWorldsProbe(int exitCode, String stdout, String stderr) {
        String errLower = stderr == null ? "" : stderr.toLowerCase(Locale.ROOT);
        if (exitCode != 0 && errLower.contains("permission denied")) {
            return new WorldsProbe(
                    StorageLocation.UNKNOWN,
                    List.of(),
                    "Android denied read access to external Minecraft worlds.");
        }
        if (exitCode != 0) {
            return new WorldsProbe(StorageLocation.APPLICATION, List.of(), STORAGE_MODE_HINT);
        }
        List<String> ids = new ArrayList<>();
        if (stdout != null) {
            for (String line : stdout.split("\\r?\\n")) {
                String trimmed = line.trim();
                if (!trimmed.isEmpty()) {
                    ids.add(trimmed);
                }
            }
        }
        return new WorldsProbe(StorageLocation.EXTERNAL, ids, "");
    }

    public static String buildPullTarCommand() {
        return "cd " + posixQuote(REMOTE_COM_MOJANG) + " && tar -cf - .";
    }

    public static String buildFramedPullTarCommand() {
        return "umask 077; tmp=$(mktemp /data/local/tmp/worldchest-pull.XXXXXX) || { printf 'WC_TAR_ERR:mktemp_failed\\n'; exit 1; }; "
                + "trap 'rm -f \"$tmp\"' EXIT; "
                + "if cd " + posixQuote(REMOTE_COM_MOJANG) + " 2>/dev/null && tar -cf \"$tmp\" . 2>/dev/null; then "
                + "sz=$(wc -c < \"$tmp\" | tr -d ' \\t\\r\\n'); "
                + "printf 'WC_TAR_LEN:%s\\n' \"$sz\"; cat \"$tmp\"; "
                + "else printf 'WC_TAR_ERR:tar_failed\\n'; fi";
    }

    /**
     * Streams exactly the length-prefixed tar payload to out without calling read() past EOF,
     * avoiding libadb-android 3.1.1's AdbStream.mPendingClose wait() deadlock.
     */
    public static long copyFramedTarToStream(InputStream in, OutputStream out, long maxBytes)
            throws IOException {
        if (maxBytes <= 0) {
            throw new UnsafeArchiveException("maxBytes must be positive");
        }
        ByteArrayOutputStream headerBuf = new ByteArrayOutputStream();
        byte[] single = new byte[1];
        while (headerBuf.size() < 256) {
            int n = readIgnoreZeroCheckClose(in, single, 0, 1);
            if (n < 0) {
                throw new DeviceAccessException("Remote tar pull closed before length header");
            }
            if (n == 0) {
                continue;
            }
            if (single[0] == '\n') {
                break;
            }
            headerBuf.write(single[0]);
        }
        String header = headerBuf.toString(StandardCharsets.UTF_8.name()).trim();
        if (header.startsWith("WC_TAR_ERR:")) {
            throw new DeviceAccessException("Remote tar pull failed: " + header);
        }
        if (!header.startsWith("WC_TAR_LEN:")) {
            throw new DeviceAccessException("Remote tar pull missing WC_TAR_LEN header: " + header);
        }
        long exactLen;
        try {
            exactLen = Long.parseLong(header.substring("WC_TAR_LEN:".length()).trim());
        } catch (NumberFormatException exc) {
            throw new DeviceAccessException("Invalid WC_TAR_LEN header: " + header, exc);
        }
        if (exactLen < 0 || exactLen > maxBytes) {
            throw new UnsafeArchiveException(
                    "Remote tar length " + exactLen + " exceeds maximum of " + maxBytes);
        }
        byte[] chunk = new byte[32 * 1024];
        long received = 0L;
        while (received < exactLen) {
            int toRead = (int) Math.min(chunk.length, exactLen - received);
            int n = readIgnoreZeroCheckClose(in, chunk, 0, toRead);
            if (n < 0) {
                throw new DeviceAccessException(
                        "Truncated tar stream (got " + received + " of " + exactLen + " bytes)");
            }
            out.write(chunk, 0, n);
            received += n;
        }
        out.flush();
        return received;
    }

    public static byte[] readFramedTarBytes(InputStream in, long maxBytes) throws IOException {
        long memoryCap = Math.min(maxBytes, 64L * 1024L * 1024L);
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        copyFramedTarToStream(in, out, memoryCap);
        return out.toByteArray();
    }

    private static int readIgnoreZeroCheckClose(InputStream in, byte[] buf, int off, int len)
            throws IOException {
        try {
            return in.read(buf, off, len);
        } catch (IOException exc) {
            if ("Stream closed.".equals(exc.getMessage())) {
                return -1;
            }
            throw exc;
        }
    }

    public static String buildMinecraftPidCommand() {
        return "pidof " + posixQuote(MINECRAFT_PACKAGE);
    }

    /** Interprets pidof: 0 with PIDs is running, 1 with no output is stopped, anything else fails. */
    public static boolean isMinecraftRunning(int exitCode, String output) {
        String trimmed = output == null ? "" : output.trim();
        if (exitCode == 0 && trimmed.matches("[0-9]+(\\s+[0-9]+)*")) {
            return true;
        }
        if (exitCode == 1 && trimmed.isEmpty()) {
            return false;
        }
        throw new DeviceAccessException(
                "Could not tell whether Minecraft is running (exit " + exitCode + "): " + trimmed);
    }

    public static String buildListWorldsCommand() {
        return "ls -1 " + posixQuote(REMOTE_WORLDS_DIR);
    }

    /**
     * Extracts filtered tar entries directly to outDir in small streaming chunks so large
     * libraries never require holding all uncompressed world files in heap memory.
     */
    public static List<String> extractTarStreamToDirectory(
            InputStream tarIn, File outDir, boolean includeMedia, long maxUncompressedBytes) {
        if (maxUncompressedBytes <= 0) {
            throw new UnsafeArchiveException("maxUncompressedBytes must be positive");
        }
        Path rootPath = outDir.toPath().toAbsolutePath().normalize();
        if (!outDir.exists() && !outDir.mkdirs()) {
            throw new DeviceAccessException("Failed creating tar staging directory: " + outDir);
        }
        List<String> includedPaths = new ArrayList<>();
        Set<String> seenPaths = new HashSet<>();
        long remaining = maxUncompressedBytes;
        int entryCount = 0;
        byte[] buf = new byte[32 * 1024];

        try (TarArchiveInputStream tis = new TarArchiveInputStream(tarIn)) {
            TarArchiveEntry entry;
            while ((entry = tis.getNextEntry()) != null) {
                entryCount++;
                if (entryCount > MAX_ENTRIES) {
                    throw new UnsafeArchiveException("ADB tar stream exceeds entry limit: " + MAX_ENTRIES);
                }
                if (entry.isDirectory()) {
                    String stripped = entry.getName().replaceAll("/+$", "");
                    if (!stripped.isEmpty() && !".".equals(stripped)) {
                        WorldFileFilter.validateSafeRelativePath(stripped);
                    }
                    continue;
                }
                if (entry.isSymbolicLink() || entry.isLink()) {
                    throw new UnsafeArchiveException(
                            "Disallowed link entry in ADB tar stream: " + entry.getName());
                }
                if (!entry.isFile()) {
                    throw new UnsafeArchiveException(
                            "Disallowed special entry in ADB tar stream: " + entry.getName());
                }
                String safeRel = WorldFileFilter.validateSafeRelativePath(entry.getName());
                String canonicalRel = canonicalizeWorldPrefix(safeRel);
                if (!seenPaths.add(canonicalRel)) {
                    throw new UnsafeArchiveException("Duplicate tar entry path: " + canonicalRel);
                }
                boolean include = WorldFileFilter.classifyComMojangPath(safeRel, includeMedia).included();
                if (!include) {
                    remaining -= drainBounded(tis, remaining, buf, safeRel);
                    continue;
                }
                Path targetPath = rootPath.resolve(canonicalRel).normalize();
                if (!targetPath.startsWith(rootPath)) {
                    throw new UnsafeArchiveException("Tar entry escapes staging directory: " + safeRel);
                }
                File targetFile = targetPath.toFile();
                File parent = targetFile.getParentFile();
                if (parent != null && !parent.exists() && !parent.mkdirs()) {
                    throw new DeviceAccessException("Failed creating staged parent dir: " + parent);
                }
                long written = 0L;
                try (FileOutputStream fos = new FileOutputStream(targetFile)) {
                    int n;
                    while ((n = tis.read(buf)) >= 0) {
                        written += n;
                        if (written > remaining) {
                            throw new UnsafeArchiveException("Tar member exceeds max size limit: " + safeRel);
                        }
                        fos.write(buf, 0, n);
                    }
                }
                remaining -= written;
                includedPaths.add(canonicalRel);
            }
        } catch (IOException exc) {
            throw new UnsafeArchiveException("Invalid tar stream from ADB: " + exc.getMessage(), exc);
        }
        checkPrefixCollisions(seenPaths);
        Collections.sort(includedPaths);
        return includedPaths;
    }

    public static String canonicalizeWorldPrefix(String safeRel) {
        return WorldFileFilter.canonicalizeWorldPrefix(safeRel);
    }

    private static long drainBounded(InputStream in, long remaining, byte[] buf, String name)
            throws IOException {
        long total = 0L;
        int n;
        while ((n = in.read(buf)) >= 0) {
            total += n;
            if (total > remaining) {
                throw new UnsafeArchiveException("Tar member exceeds max size limit: " + name);
            }
        }
        return total;
    }

    public static Map<String, byte[]> extractTarStream(
            InputStream tarIn, boolean includeMedia, long maxUncompressedBytes) {
        if (maxUncompressedBytes <= 0) {
            throw new UnsafeArchiveException("maxUncompressedBytes must be positive");
        }
        Map<String, byte[]> collected = new TreeMap<>();
        Set<String> seenPaths = new HashSet<>();
        long remaining = maxUncompressedBytes;
        int entryCount = 0;

        try (TarArchiveInputStream tis = new TarArchiveInputStream(tarIn)) {
            TarArchiveEntry entry;
            while ((entry = tis.getNextEntry()) != null) {
                entryCount++;
                if (entryCount > MAX_ENTRIES) {
                    throw new UnsafeArchiveException("ADB tar stream exceeds entry limit: " + MAX_ENTRIES);
                }
                if (entry.isDirectory()) {
                    String stripped = entry.getName().replaceAll("/+$", "");
                    if (!stripped.isEmpty() && !".".equals(stripped)) {
                        WorldFileFilter.validateSafeRelativePath(stripped);
                    }
                    continue;
                }
                if (entry.isSymbolicLink() || entry.isLink()) {
                    throw new UnsafeArchiveException(
                            "Disallowed link entry in ADB tar stream: " + entry.getName());
                }
                if (!entry.isFile()) {
                    throw new UnsafeArchiveException(
                            "Disallowed special entry in ADB tar stream: " + entry.getName());
                }
                String safeRel = WorldFileFilter.validateSafeRelativePath(entry.getName());
                if (!seenPaths.add(safeRel)) {
                    throw new UnsafeArchiveException("Duplicate tar entry path: " + safeRel);
                }
                byte[] payload = readBounded(tis, remaining, safeRel);
                remaining -= payload.length;
                if (WorldFileFilter.classifyComMojangPath(safeRel, includeMedia).included()) {
                    collected.put(safeRel, payload);
                }
            }
        } catch (IOException exc) {
            throw new UnsafeArchiveException("Invalid tar stream from ADB: " + exc.getMessage(), exc);
        }
        checkPrefixCollisions(seenPaths);
        return collected;
    }

    private static byte[] readBounded(InputStream in, long remaining, String name) throws IOException {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] buf = new byte[64 * 1024];
        long total = 0L;
        int n;
        while ((n = in.read(buf)) >= 0) {
            total += n;
            if (total > remaining) {
                throw new UnsafeArchiveException("Tar member exceeds max size limit: " + name);
            }
            out.write(buf, 0, n);
        }
        return out.toByteArray();
    }

    private static void checkPrefixCollisions(Set<String> paths) {
        Set<String> dirPrefixes = new HashSet<>();
        for (String rel : paths) {
            String[] parts = rel.split("/");
            StringBuilder prefix = new StringBuilder();
            for (int i = 0; i < parts.length - 1; i++) {
                if (i > 0) {
                    prefix.append('/');
                }
                prefix.append(parts[i]);
                String p = prefix.toString();
                if (paths.contains(p)) {
                    throw new UnsafeArchiveException(
                            "Archive path collision between file '" + p + "' and '" + rel + "'");
                }
                dirPrefixes.add(p);
            }
        }
        for (String file : paths) {
            if (dirPrefixes.contains(file)) {
                throw new UnsafeArchiveException("Archive path collision involving '" + file + "'");
            }
        }
    }

    public static RestoreBundle buildRestoreTarGz(Map<String, byte[]> files) {
        Map<String, byte[]> validated = new TreeMap<>();
        Set<String> worldIds = new TreeSet<>();
        Set<String> worldLevelDats = new HashSet<>();

        for (Map.Entry<String, byte[]> entry : files.entrySet()) {
            String safeRel = WorldFileFilter.canonicalizeWorldPrefix(
                    WorldFileFilter.validateSafeRelativePath(entry.getKey()));
            String[] parts = safeRel.split("/");
            if ("minecraftworlds".equals(parts[0].toLowerCase(Locale.ROOT)) && parts.length < 3) {
                throw new UnsafeArchiveException("Invalid world file path: " + safeRel);
            }
            if (!WorldFileFilter.classifyComMojangPath(safeRel, true).included()) {
                throw new UnsafeArchiveException("Disallowed restore path: " + safeRel);
            }
            if (validated.put(safeRel, entry.getValue()) != null) {
                throw new UnsafeArchiveException("Duplicate normalized restore path: " + safeRel);
            }
            if ("minecraftworlds".equals(parts[0].toLowerCase(Locale.ROOT))) {
                worldIds.add(parts[1]);
                if (parts.length == 3 && "level.dat".equals(parts[2])) {
                    worldLevelDats.add(parts[1]);
                }
            }
        }
        if (worldIds.isEmpty()) {
            throw new WorldChestException("Restore payload contains no minecraftWorlds entries");
        }
        for (String wid : worldIds) {
            if (!worldLevelDats.contains(wid)) {
                throw new WorldChestException("Restore payload missing level.dat for world: " + wid);
            }
        }
        checkPrefixCollisions(validated.keySet());

        ByteArrayOutputStream gzOut = new ByteArrayOutputStream();
        try (GzipCompressorOutputStream gzos = new GzipCompressorOutputStream(gzOut);
             TarArchiveOutputStream tos = new TarArchiveOutputStream(gzos)) {
            tos.setLongFileMode(TarArchiveOutputStream.LONGFILE_POSIX);
            for (Map.Entry<String, byte[]> entry : validated.entrySet()) {
                TarArchiveEntry te = new TarArchiveEntry("./" + entry.getKey());
                te.setMode(0664);
                te.setSize(entry.getValue().length);
                tos.putArchiveEntry(te);
                tos.write(entry.getValue());
                tos.closeArchiveEntry();
            }
            tos.finish();
        } catch (IOException exc) {
            throw new WorldChestException("Failed to build restore tar.gz archive", exc);
        }
        return new RestoreBundle(gzOut.toByteArray(), Collections.unmodifiableSet(worldIds));
    }

    public static String buildStageAndRestoreScript(
            String timestampTag, Set<String> expectedWorldIds, boolean preserveUnselected) {
        String validTag = validateTimestampTag(timestampTag);
        String stagedPath = stagedPath(validTag);
        String remoteTar = restoreTarPath(validTag);

        String qGames = posixQuote(REMOTE_GAMES_DIR);
        String qStaged = posixQuote(stagedPath);
        String qComMojang = posixQuote(REMOTE_COM_MOJANG);
        String qWorlds = posixQuote(REMOTE_WORLDS_DIR);
        String qTar = posixQuote(remoteTar);

        StringBuilder preserve = new StringBuilder();
        if (preserveUnselected) {
            String qStagedComMojang = posixQuote(stagedPath + "/com.mojang");
            String qStagedWorlds = posixQuote(stagedPath + "/com.mojang/minecraftWorlds");
            preserve.append(" && if [ -L ").append(qStaged)
                    .append(" ]; then echo \"Refusing symlinked staged dir\" >&2; exit 1; fi")
                    .append(" && if [ -L ").append(qStagedComMojang)
                    .append(" ]; then echo \"Refusing symlinked staged com.mojang\" >&2; exit 1; fi")
                    .append(" && if [ -L ").append(qStagedWorlds)
                    .append(" ]; then echo \"Refusing symlinked staged minecraftWorlds\" >&2; exit 1; fi")
                    .append(" && if [ -d ").append(qStagedWorlds)
                    .append(" ]; then for d in ").append(qStagedWorlds).append("/*; do")
                    .append(" if [ -L \"$d\" ]; then echo \"Refusing symlink in staged world\" >&2; exit 1; fi;")
                    .append(" if [ -d \"$d\" ]; then")
                    .append(" if find \"$d\" -type l | grep -q .; then")
                    .append(" echo \"Refusing nested symlink in staged world\" >&2; exit 1; fi;")
                    .append(" wid=${d##*/};")
                    .append(" if [ ! -e ").append(qWorlds).append("/\"$wid\" ]; then")
                    .append(" cp -R -- \"$d\" ").append(qWorlds).append("/\"$wid\" || exit 1; fi;")
                    .append(" fi; done; fi");
        }
        List<String> sortedIds = new ArrayList<>(expectedWorldIds);
        Collections.sort(sortedIds);
        StringBuilder quotedIds = new StringBuilder();
        for (int i = 0; i < sortedIds.size(); i++) {
            if (i > 0) {
                quotedIds.append(' ');
            }
            quotedIds.append(posixQuote(sortedIds.get(i)));
        }
        // Until the restored worlds are verified, any failure moves the original library back. The
        // partial copy is set aside, never deleted. HUP/PIPE are ignored so that losing the ADB
        // connection cannot stop the script between those steps.
        // The staged marker is written with "|| :" because a failed write would otherwise skip
        // both the restore and the rollback.
        String rollback = buildRollbackStep(validTag);
        // The EXIT trap removes the pushed archive even when the connection is gone by then.
        // The state file outlives a lost connection. It is written before anything moves, and says
        // "restored" only after the worlds were verified, so a killed script never looks finished.
        String qState = posixQuote(restoreStatePath(validTag));
        return jobPrologue(validTag) + "trap " + posixQuote("rm -f " + qTar) + " EXIT; if [ -e " + qStaged + " ]; then echo \"Staged backup already exists\" >&2; exit 1; fi"
                + " && if [ -d " + qGames + " ]; then echo " + PHASE_STAGING + " > " + qState + " && mv " + qGames + " " + qStaged + " || exit 1;"
                + " echo " + STAGED_MARKER_PREFIX + "1 || :; else echo " + PHASE_EMPTY + " > " + qState + " || exit 1; echo "
                + STAGED_MARKER_PREFIX + "0 || :; fi"
                + " && { ( mkdir -p " + qWorlds
                + " && tar -xzf " + qTar + " -C " + qComMojang
                + preserve
                + " && for wid in " + quotedIds + "; do [ -f " + qWorlds + "/\"$wid\"/level.dat ] || exit 1; done"
                + " && chmod -R g+rwX " + qGames
                + " && echo " + PHASE_RESTORED + " > " + qState + " ) || { " + rollback + "; exit 1; }; }";
    }

    /** Where a restore keeps the library it replaces. */
    public static String stagedPath(String timestampTag) {
        return REMOTE_FILES_DIR + "/games_pre_worldchest_" + validateTimestampTag(timestampTag);
    }

    /** Where mv puts the kept library if games already exists at that moment. */
    public static String nestedPath(String timestampTag) {
        return REMOTE_GAMES_DIR + "/games_pre_worldchest_" + validateTimestampTag(timestampTag);
    }

    private static String restoreTarPath(String validTag) {
        return REMOTE_TMP_DIR + "/worldchest-restore-" + validTag + ".tar.gz";
    }

    private static String restoreStatePath(String validTag) {
        return REMOTE_TMP_DIR + "/worldchest-restore-" + validTag + ".state";
    }

    /**
     * Keeps a job alive without its connection, and names it in the process list so that
     * {@link #buildInspectRestoreCommand} can tell whether it still runs.
     */
    private static String jobPrologue(String validTag) {
        return "trap '' HUP PIPE; : worldchest-restore-job-" + validTag + "; ";
    }

    /** Reads how the restore stands. Changes nothing. */
    public static String buildInspectRestoreCommand(String timestampTag) {
        String validTag = validateTimestampTag(timestampTag);
        String qStaged = posixQuote(stagedPath(validTag));
        // The job name is split here so that this command doesn't find itself. Only the state file's
        // last line counts, because bash can write text that a closed stdout refused into it first.
        return "[ -d " + posixQuote(REMOTE_FILES_DIR) + " ] || { echo \"Minecraft's folder can't be read\"; exit 1; }; "
                + "jobs=$(ps -A -ww -o args) || exit 1; "
                + "phase=$(tail -n 1 " + posixQuote(restoreStatePath(validTag)) + " 2>/dev/null) || phase=; "
                + "case \"$jobs\" in *'worldchest-restore-'\"job-\"" + posixQuote(validTag + ";") + "*) state=RUNNING;; "
                + "*) if [ \"$phase\" = " + PHASE_RESTORED + " ]; then"
                + " if [ -e " + qStaged + " ]; then state=RESTORED_KEPT_PREVIOUS; else state=RESTORED; fi;"
                + " elif [ -e " + qStaged + " ] || [ \"$phase\" = " + PHASE_EMPTY + " ]; then state=INTERRUPTED;"
                + " elif [ -e " + posixQuote(nestedPath(validTag)) + " ]; then state=INTERRUPTED_NESTED;"
                + " else state=UNCHANGED; fi;; esac; "
                + "echo " + RESTORE_STATE_MARKER_PREFIX + "$state";
    }

    public static RestoreState parseRestoreState(int exitCode, String output) {
        if (exitCode == 0) {
            for (RestoreState state : RestoreState.values()) {
                if (hasMarkerLine(output, RESTORE_STATE_MARKER_PREFIX + state)) {
                    return state;
                }
            }
        }
        throw new DeviceAccessException("Could not check how the last restore ended: " + output);
    }

    /** Puts back the library from before a restore that stopped partway. Deletes no worlds. */
    public static String buildUndoRestoreScript(String timestampTag) {
        String validTag = validateTimestampTag(timestampTag);
        String qStaged = posixQuote(stagedPath(validTag));
        String qNested = posixQuote(nestedPath(validTag));
        return jobPrologue(validTag)
                + "if [ -e " + qNested + " ] && [ ! -e " + qStaged + " ]; then"
                + " mv " + qNested + " " + qStaged + " || { echo " + ROLLED_BACK_MARKER_PREFIX + NESTED
                + "; exit 1; }; fi; "
                + buildRollbackStep(validTag);
    }

    /** Removes a settled restore's archive and state file. */
    public static String buildForgetRestoreCommand(String timestampTag) {
        String validTag = validateTimestampTag(timestampTag);
        return "rm -f " + posixQuote(restoreTarPath(validTag)) + " " + posixQuote(restoreStatePath(validTag));
    }

    /** Sets the partial copy aside (never deletes it) and moves the previous library back. */
    private static String buildRollbackStep(String validTag) {
        String qGames = posixQuote(REMOTE_GAMES_DIR);
        String qStaged = posixQuote(stagedPath(validTag));
        String qFailed = posixQuote(REMOTE_FILES_DIR + "/games_failed_worldchest_" + validTag);
        // If Minecraft recreates games after the check, mv nests the library inside it and succeeds.
        // The library is then moved out again; if even that fails, the marker says it is nested.
        String qNested = posixQuote(nestedPath(validTag));
        String qState = posixQuote(restoreStatePath(validTag));
        // A second attempt must not move its partial copy inside the first one's.
        return "failed=" + qFailed + "; n=1; while [ -e \"$failed\" ]; do failed=" + qFailed + "-$n; n=$((n+1)); done;"
                + " if { [ ! -e " + qGames + " ] || mv " + qGames + " \"$failed\"; }"
                + " && { [ ! -e " + qStaged + " ] || { [ ! -e " + qGames + " ] && mv " + qStaged + " " + qGames
                + " && { [ ! -e " + qNested + " ] || { mv " + qNested + " " + qStaged + "; false; }; }; }; };"
                + " then echo " + PHASE_ROLLED_BACK + " > " + qState + "; echo " + ROLLED_BACK_MARKER_PREFIX + "1;"
                + " elif [ -e " + qNested + " ]; then echo " + ROLLED_BACK_MARKER_PREFIX + NESTED + ";"
                + " else echo " + ROLLED_BACK_MARKER_PREFIX + "0; fi";
    }

    /** Says where the previous worlds are after a restore or a rollback failed. */
    public static String describeFailedRestore(String stdout, String timestampTag) {
        if (parseRolledBackMarker(stdout)) {
            return "The previous worlds were put back.";
        }
        if (hasMarkerLine(stdout, ROLLED_BACK_MARKER_PREFIX + NESTED)) {
            return "The previous worlds are at " + nestedPath(timestampTag) + ".";
        }
        return "The previous worlds may still be at " + stagedPath(timestampTag) + ".";
    }

    /**
     * Removes restore archives an interrupted push left on the device. Only archives older than an
     * hour go, so one that a running restore still needs is kept.
     */
    public static String buildSweepStaleArchivesCommand() {
        return "find " + posixQuote(REMOTE_TMP_DIR)
                + " -maxdepth 1 -type f -name 'worldchest-restore-*.tar.gz' -mmin +60 -delete";
    }

    /** True when a failed restore put the original library back. */
    public static boolean parseRolledBackMarker(String stdout) {
        return hasMarkerLine(stdout, ROLLED_BACK_MARKER_PREFIX + "1");
    }

    public static boolean parseStagedMarker(String stdout) {
        return hasMarkerLine(stdout, STAGED_MARKER_PREFIX + "1");
    }

    private static boolean hasMarkerLine(String stdout, String marker) {
        if (stdout == null) {
            return false;
        }
        for (String line : stdout.split("\\r?\\n")) {
            if (marker.equals(line.trim())) {
                return true;
            }
        }
        return false;
    }
}
