package com.combsmith.worldchest.adb;

import android.content.Context;
import android.os.Build;
import android.util.Base64;

import com.combsmith.worldchest.domain.BedrockVersion;
import com.combsmith.worldchest.domain.DeviceAccessException;
import com.combsmith.worldchest.domain.StorageLocation;

import org.bouncycastle.asn1.x500.X500Name;
import org.bouncycastle.cert.jcajce.JcaX509CertificateConverter;
import org.bouncycastle.cert.jcajce.JcaX509v3CertificateBuilder;
import org.bouncycastle.jce.provider.BouncyCastleProvider;
import org.bouncycastle.operator.OperatorCreationException;
import org.bouncycastle.operator.jcajce.JcaContentSignerBuilder;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileNotFoundException;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.math.BigInteger;
import java.nio.charset.StandardCharsets;
import java.security.KeyFactory;
import java.security.KeyPair;
import java.security.KeyPairGenerator;
import java.security.NoSuchAlgorithmException;
import java.security.PrivateKey;
import java.security.SecureRandom;
import java.security.cert.Certificate;
import java.security.cert.CertificateException;
import java.security.cert.CertificateFactory;
import java.security.spec.InvalidKeySpecException;
import java.security.spec.PKCS8EncodedKeySpec;
import java.util.ArrayList;
import java.util.Date;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;

import io.github.muntashirakon.adb.AbsAdbConnectionManager;
import io.github.muntashirakon.adb.AdbStream;
import io.github.muntashirakon.adb.android.AdbMdns;

/** Embedded libadb-android loopback connection manager for on-device Wireless Debugging. */
public final class WorldChestAdbManager extends AbsAdbConnectionManager implements RestoreRecovery.Device {
    private static final String LOOPBACK_HOST = "127.0.0.1";
    private static final String RC_MARKER = "__WC_RC__";
    private static final String PUSH_RC_MARKER = "WORLDCHEST_PUSH_RC:";
    private static final long COMMAND_TIMEOUT_MS = 60_000L;
    // Archive building and restore run silently on the device, so large libraries need longer.
    private static final long ARCHIVE_TIMEOUT_MS = 30L * 60_000L;
    // A notification reply may have to finish within 10 seconds, so both waits together stay below that.
    private static final long PAIRING_DISCOVERY_SECONDS = 4L;
    private static final long PAIRING_TIMEOUT_SECONDS = 4L;
    // The stream ended before the command reported how it went.
    private static final int NO_EXIT_CODE = -1;
    private static final int STOP_POLL_ATTEMPTS = 20;
    private static final long STOP_POLL_INTERVAL_MS = 250L;
    private static final BouncyCastleProvider BC_PROVIDER = new BouncyCastleProvider();

    private static volatile WorldChestAdbManager instance;

    private static final String RESTART_HINT = "force stop WorldChest and reopen it";

    private final SingleFlightTimeout pairingGuard = new SingleFlightTimeout(
            "worldchest-adb-pairing",
            "the last attempt is still waiting; " + RESTART_HINT,
            "no answer from the phone; if this repeats, " + RESTART_HINT);
    private final Context appContext;
    private final PrivateKey privateKey;
    private final Certificate certificate;

    public record ShellResult(int exitCode, String output) {
    }

    public record DeviceDoctorResult(
            boolean connected,
            String model,
            String androidRelease,
            boolean minecraftInstalled,
            BedrockVersion minecraftVersion,
            Boolean allowBackup,
            String dataExtractionRules,
            StorageLocation storageLocation,
            List<String> worldIds,
            List<String> warnings) {
    }

    public static synchronized WorldChestAdbManager getInstance(Context context) {
        if (instance == null) {
            instance = new WorldChestAdbManager(context.getApplicationContext());
        }
        return instance;
    }

    private WorldChestAdbManager(Context appContext) {
        this.appContext = appContext;
        try {
            File keyDir = new File(appContext.getFilesDir(), "adb_keys");
            if (!keyDir.exists() && !keyDir.mkdirs()) {
                throw new DeviceAccessException("Unable to create ADB key directory");
            }
            File privFile = new File(keyDir, "worldchest_rsa.pk8");
            File certFile = new File(keyDir, "worldchest_cert.der");
            if (privFile.isFile() && certFile.isFile()) {
                this.privateKey = loadPrivateKey(privFile);
                this.certificate = loadCertificate(certFile);
            } else {
                KeyPair pair = generateRsa2048KeyPair();
                Certificate cert = buildSelfSignedCert(pair);
                writePrivateBytes(privFile, pair.getPrivate().getEncoded());
                writePrivateBytes(certFile, cert.getEncoded());
                this.privateKey = pair.getPrivate();
                this.certificate = cert;
            }
        } catch (IOException
                 | NoSuchAlgorithmException
                 | InvalidKeySpecException
                 | CertificateException
                 | OperatorCreationException exc) {
            throw new DeviceAccessException("Failed to initialize ADB identity keypair", exc);
        }
        setApi(Build.VERSION.SDK_INT);
        setHostAddress(LOOPBACK_HOST);
    }

    @Override
    protected PrivateKey getPrivateKey() {
        return privateKey;
    }

    @Override
    protected Certificate getCertificate() {
        return certificate;
    }

    @Override
    protected String getDeviceName() {
        return "WorldChest";
    }

    /** Pairs from a typed reply: the 6-digit code, optionally with the port. Never throws. */
    public PairingAttempt.Result pairFromReply(String reply) {
        return PairingAttempt.run(reply, new PairingAttempt.Phone() {
            @Override
            public int findPairingPort() {
                return discoverPairingPort();
            }

            @Override
            public boolean pair(int port, String code) {
                return pairWithinTimeout(port, code);
            }
        });
    }

    private int discoverPairingPort() {
        AtomicInteger found = new AtomicInteger(-1);
        CountDownLatch latch = new CountDownLatch(1);
        AdbMdns mdns = new AdbMdns(appContext, AdbMdns.SERVICE_TYPE_TLS_PAIRING, (host, port) -> {
            if (port > 0 && found.compareAndSet(-1, port)) {
                latch.countDown();
            }
        });
        mdns.start();
        try {
            if (!latch.await(PAIRING_DISCOVERY_SECONDS, TimeUnit.SECONDS)) {
                return -1;
            }
            return found.get();
        } catch (InterruptedException exc) {
            Thread.currentThread().interrupt();
            throw new DeviceAccessException("Pairing was interrupted", exc);
        } finally {
            mdns.stop();
        }
    }

    /** The library's pairing socket has no timeout, so a silent port would otherwise hang forever. */
    private boolean pairWithinTimeout(int port, String code) {
        return pairingGuard.run(() -> pairLoopback(port, code), PAIRING_TIMEOUT_SECONDS, TimeUnit.SECONDS);
    }

    public boolean pairLoopback(int pairingPort, String pairingCode) {
        int validPort = AdbScripts.validatePort(pairingPort);
        String validCode = AdbScripts.validatePairingCode(pairingCode);
        try {
            return pair(LOOPBACK_HOST, validPort, validCode);
        } catch (Exception exc) {
            throw new DeviceAccessException(
                    "Wireless Debugging pairing failed on 127.0.0.1:" + validPort + ": " + exc.getMessage(),
                    exc);
        }
    }

    public boolean connectLoopback(Integer connectPortOrNull) {
        try {
            if (connectPortOrNull != null && connectPortOrNull > 0) {
                if (isConnected()) {
                    return true;
                }
                int validPort = AdbScripts.validatePort(connectPortOrNull);
                return connect(LOOPBACK_HOST, validPort);
            }
            if (isConnected()) {
                return true;
            }
            return connectTls(appContext, 10_000L);
        } catch (Exception exc) {
            throw new DeviceAccessException(
                    "Wireless Debugging connection failed: " + exc.getMessage(), exc);
        }
    }

    public ShellResult runShell(String command) {
        return runShell(command, COMMAND_TIMEOUT_MS);
    }

    private ShellResult runShell(String command, long timeoutMillis) {
        // Wrap command in a subshell so internal `exit 1` still emits __WC_RC__ and avoids
        // libadb-android 3.1.1's AdbStream.mPendingClose read() deadlock.
        String wrapped = "(\n" + command + "\n)\n__wc_ec=$?\nprintf '\\n" + RC_MARKER + "%d\\n' \"$__wc_ec\"\n";
        try (AdbStream stream = openStream("exec:sh -c " + AdbScripts.posixQuote(wrapped))) {
            String raw = readUntilMarkerLine(
                    new IdleTimeoutInputStream(stream.openInputStream(), stream, timeoutMillis), RC_MARKER);
            int idx = raw.lastIndexOf(RC_MARKER);
            if (idx < 0) {
                return new ShellResult(NO_EXIT_CODE, raw.trim());
            }
            String body = raw.substring(0, idx).trim();
            String rcTail = raw.substring(idx + RC_MARKER.length()).trim();
            int newline = rcTail.indexOf('\n');
            String rcToken = newline >= 0 ? rcTail.substring(0, newline).trim() : rcTail;
            int exitCode = Integer.parseInt(rcToken);
            return new ShellResult(exitCode, body);
        } catch (IOException exc) {
            throw new ConnectionLostException("ADB shell command failed: " + exc.getMessage(), exc);
        } catch (Exception exc) {
            throw new DeviceAccessException("ADB shell command failed: " + exc.getMessage(), exc);
        }
    }

    public boolean isMinecraftRunning() {
        ShellResult res = runShell(AdbScripts.buildMinecraftPidCommand());
        return AdbScripts.isMinecraftRunning(res.exitCode(), res.output());
    }

    /** Stops Minecraft and returns only once its process is gone, so world files stop changing. */
    public void stopMinecraft() {
        ShellResult stopRes = runShell("am force-stop " + AdbScripts.MINECRAFT_PACKAGE);
        if (stopRes.exitCode() == NO_EXIT_CODE) {
            throw new ConnectionLostException("the connection closed while stopping Minecraft", null);
        }
        if (stopRes.exitCode() != 0) {
            throw new DeviceAccessException("Failed stopping Minecraft: " + stopRes.output());
        }
        for (int attempt = 0; attempt < STOP_POLL_ATTEMPTS; attempt++) {
            if (!isMinecraftRunning()) {
                return;
            }
            try {
                Thread.sleep(STOP_POLL_INTERVAL_MS);
            } catch (InterruptedException exc) {
                Thread.currentThread().interrupt();
                throw new DeviceAccessException("Interrupted while closing Minecraft", exc);
            }
        }
        throw new DeviceAccessException("Minecraft is still running. Close it and try again.");
    }

    public DeviceDoctorResult diagnose() {
        ShellResult modelRes = runShell("getprop ro.product.model");
        ShellResult relRes = runShell("getprop ro.build.version.release");
        ShellResult dumpsysRes = runShell("dumpsys package " + AdbScripts.MINECRAFT_PACKAGE);
        AdbScripts.DumpsysInfo dumpsys = AdbScripts.parseDumpsysPackage(dumpsysRes.output());
        List<String> warnings = new ArrayList<>();
        ShellResult sweepRes = runShell(AdbScripts.buildSweepStaleArchivesCommand());
        if (sweepRes.exitCode() != 0) {
            warnings.add("Could not remove old temporary restore files: " + sweepRes.output());
        }
        if (!dumpsys.installed()) {
            warnings.add("Package '" + AdbScripts.MINECRAFT_PACKAGE + "' is not installed.");
            return new DeviceDoctorResult(
                    true, modelRes.output(), relRes.output(),
                    false, null, null, null,
                    StorageLocation.UNKNOWN, List.of(), warnings);
        }
        ShellResult lsRes = runShell(AdbScripts.buildListWorldsCommand());
        AdbScripts.WorldsProbe probe = AdbScripts.classifyWorldsProbe(
                lsRes.exitCode(), lsRes.output(), lsRes.output());
        if (!probe.warning().isEmpty()) {
            warnings.add(probe.warning());
        }
        return new DeviceDoctorResult(
                true,
                modelRes.output(),
                relRes.output(),
                true,
                dumpsys.version(),
                dumpsys.allowBackup(),
                dumpsys.dataExtractionRules(),
                probe.storageLocation(),
                probe.worldIds(),
                warnings);
    }

    public List<String> pullComMojangToDirectory(File stagingDir, boolean includeMedia) {
        String cmd = AdbScripts.buildFramedPullTarCommand();
        File tmpTar = new File(appContext.getCacheDir(), "wc-pull-" + System.nanoTime() + ".tar");
        try {
            try (AdbStream stream = openStream("exec:sh -c " + AdbScripts.posixQuote(cmd));
                 FileOutputStream fos = new FileOutputStream(tmpTar)) {
                AdbScripts.copyFramedTarToStream(
                        new IdleTimeoutInputStream(
                                stream.openInputStream(), stream, ARCHIVE_TIMEOUT_MS, COMMAND_TIMEOUT_MS),
                        fos,
                        AdbScripts.DEFAULT_MAX_TAR_BYTES + 16L * 1024L * 1024L);
            }
            try (FileInputStream fis = new FileInputStream(tmpTar)) {
                return AdbScripts.extractTarStreamToDirectory(
                        fis, stagingDir, includeMedia, AdbScripts.DEFAULT_MAX_TAR_BYTES);
            }
        } catch (DeviceAccessException exc) {
            throw exc;
        } catch (Exception exc) {
            throw new DeviceAccessException("Failed pulling worlds via ADB: " + exc.getMessage(), exc);
        } finally {
            tmpTar.delete();
        }
    }

    public Map<String, byte[]> pullComMojangFiles(boolean includeMedia) {
        String cmd = AdbScripts.buildFramedPullTarCommand();
        try (AdbStream stream = openStream("exec:sh -c " + AdbScripts.posixQuote(cmd))) {
            byte[] tarBytes = AdbScripts.readFramedTarBytes(
                    new IdleTimeoutInputStream(
                            stream.openInputStream(), stream, ARCHIVE_TIMEOUT_MS, COMMAND_TIMEOUT_MS),
                    AdbScripts.DEFAULT_MAX_TAR_BYTES + 16L * 1024L * 1024L);
            return AdbScripts.extractTarStream(
                    new ByteArrayInputStream(tarBytes), includeMedia, AdbScripts.DEFAULT_MAX_TAR_BYTES);
        } catch (DeviceAccessException exc) {
            throw exc;
        } catch (Exception exc) {
            throw new DeviceAccessException("Failed pulling worlds via ADB: " + exc.getMessage(), exc);
        }
    }

    public String restoreWorldsFromTarGzFile(
            File tarGzFile, Set<String> expectedWorldIds, String timestampTag, boolean preserveUnselected) {
        String validTag = AdbScripts.validateTimestampTag(timestampTag);
        String remoteTar = AdbScripts.REMOTE_TMP_DIR + "/worldchest-restore-" + validTag + ".tar.gz";
        String stagedPath = AdbScripts.stagedPath(validTag);
        try {
            try {
                pushFile(tarGzFile, remoteTar);
                stopMinecraft();
            } catch (DeviceAccessException exc) {
                throw RestoreFailures.describe(RestoreFailures.Stage.BEFORE_SCRIPT, exc, stagedPath);
            }
            String script = AdbScripts.buildStageAndRestoreScript(
                    validTag, expectedWorldIds, preserveUnselected);
            ShellResult stageRes;
            try {
                stageRes = runShell(script, ARCHIVE_TIMEOUT_MS);
                if (stageRes.exitCode() == NO_EXIT_CODE) {
                    throw new ConnectionLostException("the connection closed before the restore ended", null);
                }
            } catch (DeviceAccessException exc) {
                throw RestoreFailures.describe(RestoreFailures.Stage.DURING_SCRIPT, exc, stagedPath);
            }
            if (stageRes.exitCode() != 0) {
                throw new DeviceAccessException(AdbScripts.describeFailedRestore(stageRes.output(), validTag)
                        + " Details: " + stageRes.output());
            }
            ShellResult lsRes;
            try {
                lsRes = runShell(AdbScripts.buildListWorldsCommand());
                if (lsRes.exitCode() == NO_EXIT_CODE) {
                    throw new ConnectionLostException("the connection closed before the check ended", null);
                }
            } catch (DeviceAccessException exc) {
                throw RestoreFailures.describe(RestoreFailures.Stage.AFTER_SCRIPT, exc, stagedPath);
            }
            if (lsRes.exitCode() != 0) {
                throw new DeviceAccessException(
                        "Post-restore verification failed: " + lsRes.output());
            }
            Set<String> restoredIds = new HashSet<>(
                    AdbScripts.classifyWorldsProbe(0, lsRes.output(), "").worldIds());
            if (!restoredIds.containsAll(expectedWorldIds)) {
                throw new DeviceAccessException(
                        "Post-restore world listing missing expected worlds: " + expectedWorldIds);
            }
            boolean staged = AdbScripts.parseStagedMarker(stageRes.output());
            return staged ? stagedPath : null;
        } finally {
            try {
                runShell("rm -f " + AdbScripts.posixQuote(remoteTar));
            } catch (DeviceAccessException ignored) {
                // Best-effort temporary archive cleanup.
            }
        }
    }

    @Override
    public AdbScripts.RestoreState inspectRestore(String tag) {
        ShellResult res = runShell(AdbScripts.buildInspectRestoreCommand(tag));
        return AdbScripts.parseRestoreState(res.exitCode(), res.output());
    }

    @Override
    public void undoRestore(String tag) {
        stopMinecraft();
        ShellResult res = runShell(AdbScripts.buildUndoRestoreScript(tag));
        if (!AdbScripts.parseRolledBackMarker(res.output())) {
            throw new DeviceAccessException(AdbScripts.describeFailedRestore(res.output(), tag)
                    + " Details: " + res.output());
        }
    }

    @Override
    public void forgetRestore(String tag) {
        try {
            runShell(AdbScripts.buildForgetRestoreCommand(tag));
        } catch (DeviceAccessException ignored) {
            // Best-effort cleanup of small temporary files; the restore itself is already settled.
        }
    }

    public String restoreWorldsAndroid15Safe(
            Map<String, byte[]> files, String timestampTag, boolean preserveUnselected) {
        AdbScripts.RestoreBundle bundle = AdbScripts.buildRestoreTarGz(files);
        File tmpGz = new File(appContext.getCacheDir(), "wc-restore-" + System.nanoTime() + ".tar.gz");
        try {
            writePrivateBytes(tmpGz, bundle.tarGzBytes());
            return restoreWorldsFromTarGzFile(tmpGz, bundle.worldIds(), timestampTag, preserveUnselected);
        } catch (IOException exc) {
            throw new DeviceAccessException("Failed staging restore archive locally", exc);
        } finally {
            tmpGz.delete();
        }
    }

    private void pushFile(File localFile, String remotePath) {
        long length = localFile.length();
        String qRemote = AdbScripts.posixQuote(remotePath);
        String cmd = "umask 077 && rm -f " + qRemote + " && head -c " + length + " > " + qRemote
                + "; printf '\\n" + PUSH_RC_MARKER + "%d\\n' \"$?\"";
        try (AdbStream stream = openStream("exec:sh -c " + AdbScripts.posixQuote(cmd));
             FileInputStream fis = new FileInputStream(localFile)) {
            OutputStream out = stream.openOutputStream();
            byte[] buf = new byte[16 * 1024];
            int n;
            while ((n = fis.read(buf)) >= 0) {
                out.write(buf, 0, n);
            }
            out.flush();
            String reply = readUntilMarkerLine(
                    new IdleTimeoutInputStream(stream.openInputStream(), stream, ARCHIVE_TIMEOUT_MS),
                    PUSH_RC_MARKER);
            int idx = reply.lastIndexOf(PUSH_RC_MARKER);
            if (idx < 0) {
                throw new ConnectionLostException("Remote push missing exit-code marker: " + reply, null);
            }
            String tail = reply.substring(idx + PUSH_RC_MARKER.length()).trim();
            int nl = tail.indexOf('\n');
            int rc = Integer.parseInt(nl >= 0 ? tail.substring(0, nl).trim() : tail);
            if (rc != 0) {
                throw new DeviceAccessException("Remote push failed with exit code " + rc + ": " + reply);
            }
        } catch (DeviceAccessException exc) {
            throw exc;
        } catch (FileNotFoundException exc) {
            throw new DeviceAccessException("Failed pushing restore archive: " + exc.getMessage(), exc);
        } catch (IOException exc) {
            throw new ConnectionLostException("Failed pushing restore archive: " + exc.getMessage(), exc);
        } catch (Exception exc) {
            throw new DeviceAccessException("Failed pushing restore archive: " + exc.getMessage(), exc);
        }
    }

    private static String readUntilMarkerLine(InputStream in, String marker) throws IOException {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] buf = new byte[16 * 1024];
        while (true) {
            int n;
            try {
                n = in.read(buf);
            } catch (IOException exc) {
                // libadb-android 3.1.1 throws IOException("Stream closed.") on remote CLSE/EOF.
                if ("Stream closed.".equals(exc.getMessage())) {
                    break;
                }
                throw exc;
            }
            if (n < 0) {
                break;
            }
            out.write(buf, 0, n);
            String current = out.toString(StandardCharsets.UTF_8.name());
            int markerIdx = current.lastIndexOf(marker);
            if (markerIdx >= 0 && current.indexOf('\n', markerIdx) >= 0) {
                // Stop immediately so we never block in AdbStream.read() after mPendingClose.
                return current;
            }
        }
        return out.toString(StandardCharsets.UTF_8.name());
    }

    private static byte[] readAllBytes(InputStream in) throws IOException {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] buf = new byte[32 * 1024];
        while (true) {
            int n;
            try {
                n = in.read(buf);
            } catch (IOException exc) {
                // libadb-android 3.1.1 throws IOException("Stream closed.") on remote CLSE/EOF.
                if ("Stream closed.".equals(exc.getMessage())) {
                    break;
                }
                throw exc;
            }
            if (n < 0) {
                break;
            }
            out.write(buf, 0, n);
        }
        return out.toByteArray();
    }

    private static KeyPair generateRsa2048KeyPair() throws NoSuchAlgorithmException {
        KeyPairGenerator kpg = KeyPairGenerator.getInstance("RSA");
        kpg.initialize(2048, new SecureRandom());
        return kpg.generateKeyPair();
    }

    private static Certificate buildSelfSignedCert(KeyPair pair)
            throws OperatorCreationException, CertificateException {
        long now = System.currentTimeMillis();
        Date notBefore = new Date(now - 60_000L);
        Date notAfter = new Date(now + 10L * 365L * 24L * 60L * 60L * 1000L);
        X500Name issuer = new X500Name("CN=WorldChest");
        JcaX509v3CertificateBuilder builder = new JcaX509v3CertificateBuilder(
                issuer,
                BigInteger.valueOf(now),
                notBefore,
                notAfter,
                issuer,
                pair.getPublic());
        var signer = new JcaContentSignerBuilder("SHA256WithRSA")
                .setProvider(BC_PROVIDER)
                .build(pair.getPrivate());
        return new JcaX509CertificateConverter()
                .setProvider(BC_PROVIDER)
                .getCertificate(builder.build(signer));
    }

    private static PrivateKey loadPrivateKey(File file)
            throws IOException, NoSuchAlgorithmException, InvalidKeySpecException {
        byte[] encoded = readFileBytes(file);
        return KeyFactory.getInstance("RSA").generatePrivate(new PKCS8EncodedKeySpec(encoded));
    }

    private static Certificate loadCertificate(File file) throws IOException, CertificateException {
        try (FileInputStream fis = new FileInputStream(file)) {
            return CertificateFactory.getInstance("X.509").generateCertificate(fis);
        }
    }

    private static byte[] readFileBytes(File file) throws IOException {
        try (FileInputStream fis = new FileInputStream(file)) {
            return readAllBytes(fis);
        }
    }

    private static void writePrivateBytes(File file, byte[] bytes) throws IOException {
        try (FileOutputStream fos = new FileOutputStream(file)) {
            fos.write(bytes);
            fos.flush();
        }
        file.setReadable(false, false);
        file.setReadable(true, true);
        file.setWritable(false, false);
        file.setWritable(true, true);
    }

    public static String encodeStatusPreview(byte[] data) {
        return Base64.encodeToString(data, Base64.NO_WRAP);
    }
}
