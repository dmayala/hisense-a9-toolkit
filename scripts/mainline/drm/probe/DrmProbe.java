package org.a9.drmprobe;

import android.content.Context;
import android.media.DeniedByServerException;
import android.media.MediaCodec;
import android.media.MediaCrypto;
import android.media.MediaDrm;
import android.media.NotProvisionedException;
import android.media.ResourceBusyException;
import android.media.UnsupportedSchemeException;
import android.util.Base64;
import android.util.Log;
import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.channels.FileLock;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.HashMap;
import java.util.UUID;
import java.util.concurrent.atomic.AtomicBoolean;

/** All raw plugin and network data stays in memory. Only allowlisted fields leave it. */
final class DrmProbe {
    private static final String TAG = "A9DRM";
    private static final int MAX_BODY = 1024 * 1024;
    private static final String[] PROPERTIES = {
        "vendor", "version", "description", "algorithms", "securityLevel", "systemId",
        "hdcpLevel", "maxHdcpLevel", "maxNumberOfSessions", "oemCryptoApiVersion"
    };
    private final FileOutputStream output;
    private boolean fileFailed;

    private DrmProbe(FileOutputStream output) { this.output = output; }

    static int run(Context context) {
        // The lock also prevents two activity workers from truncating each other's report.
        try (FileOutputStream lockFile = new FileOutputStream(new File(context.getFilesDir(), "probe.lock"));
             FileLock lock = lockFile.getChannel().tryLock()) {
            if (lock == null) {
                Log.i(TAG, "{\"scheme\":\"probe\",\"check\":\"run\",\"result\":\"FAIL\",\"code\":\"BUSY\"}");
                return 2;
            }
            try (FileOutputStream file = context.openFileOutput("results.jsonl", Context.MODE_PRIVATE)) {
                DrmProbe probe = new DrmProbe(file);
                AtomicBoolean done = new AtomicBoolean();
                Thread watchdog = new Thread(() -> {
                    try { Thread.sleep(90000); } catch (InterruptedException ignored) { return; }
                    if (done.compareAndSet(false, true)) {
                        probe.row("probe", "done", "FAIL", "TIMEOUT", null);
                        // Exit even if a plugin binder call or HTTPS read stalls indefinitely.
                        android.os.Process.killProcess(android.os.Process.myPid());
                    }
                }, "A9DRM-deadline");
                watchdog.setDaemon(true);
                watchdog.start();
                int code = 0;
                try {
                    probe.row("probe", "start", "PASS", null, "1.0");
                    // Finish local checks before the only possible network operation.
                    probe.scheme("clearkey", Fixtures.CLEARKEY, true);
                    probe.scheme("widevine", Fixtures.WIDEVINE, false);
                } catch (Throwable error) {
                    probe.error("probe", "run", "FAIL", error);
                    code = 2;
                } finally {
                    if (done.compareAndSet(false, true)) {
                        probe.row("probe", "done", code == 0 && !probe.fileFailed ? "COMPLETE" : "FAIL",
                                probe.fileFailed ? "FILE_IO" : null, null);
                    }
                    watchdog.interrupt();
                }
                return probe.fileFailed ? 2 : code;
            }
        } catch (Throwable error) {
            // Do not print the exception (including file paths or plugin diagnostic strings).
            Log.i(TAG, "{\"scheme\":\"probe\",\"check\":\"run\",\"result\":\"FAIL\",\"code\":\"STARTUP_OR_FILE_IO\"}");
            return 2;
        }
    }

    private void scheme(String name, UUID uuid, boolean local) {
        MediaDrm drm = null;
        byte[] session = null;
        boolean keys = false;
        boolean provisionAttempted = false;
        try {
            support(name, uuid, null);
            support(name, uuid, "video/mp4");
            support(name, uuid, "video/avc");
            drm = new MediaDrm(uuid);
            row(name, "MediaDrm", "PASS", null, null);
            properties(name, drm, "before");
            boolean needsProvision = false;
            try {
                session = drm.openSession();
                row(name, "openSession.initial", "PASS", null, null);
            } catch (NotProvisionedException error) {
                error(name, "openSession.initial", "NEEDS_PROVISIONING", error);
                needsProvision = true;
            } catch (Throwable error) {
                error(name, "openSession.initial", "FAIL", error);
            }

            MediaDrm.ProvisionRequest request = provisionRequest(name, drm);
            if (needsProvision) {
                provisionAttempted = true;
                if (local || !provision(name, drm, request)) {
                    row(name, "openSession.retry", "SKIP", "PROVISIONING_UNAVAILABLE", null);
                    return;
                }
            } else {
                row(name, "provision.POST", "SKIP", "NOT_NEEDED", null);
            }
            if (session != null) {
                byte[] old = session; session = null;
                closeSession(name, drm, old);
            }
            try {
                session = drm.openSession();
            } catch (NotProvisionedException error) {
                error(name, "openSession.retry", "NEEDS_PROVISIONING", error);
                if (local || provisionAttempted) return;
                provisionAttempted = true;
                if (!provision(name, drm, provisionRequest(name, drm))) return;
                session = drm.openSession();
            }
            row(name, "openSession.retry", "PASS", null, null);
            properties(name, drm, "after");
            try {
                row(name, "session.securityLevel", "PASS", null,
                        Integer.toString(drm.getSecurityLevel(session)));
            } catch (Throwable error) { error(name, "session.securityLevel", "UNSUPPORTED", error); }
            MediaDrm.KeyRequest keyRequest;
            try {
                keyRequest = keyRequest(drm, session, local);
            } catch (NotProvisionedException error) {
                error(name, "getKeyRequest", "NEEDS_PROVISIONING", error);
                if (local || provisionAttempted) return;
                provisionAttempted = true;
                // Provisioning can invalidate sessions; always recreate before retrying.
                byte[] old = session; session = null;
                closeSession(name, drm, old);
                if (!provision(name, drm, provisionRequest(name, drm))) return;
                session = drm.openSession();
                row(name, "openSession.afterKeyProvision", "PASS", null, null);
                keyRequest = keyRequest(drm, session, local);
            }
            if (keyRequest == null || keyRequest.getData().length == 0) {
                row(name, "getKeyRequest", "FAIL", "EMPTY_REQUEST", null);
                return;
            }
            row(name, "getKeyRequest", "PASS", null, null);
            if (local) {
                keys = clearKey(name, drm, session, keyRequest.getData());
            } else {
                // Never contact a Widevine license server or emit the license request.
                row(name, "license.POST", "SKIP", "REQUEST_ONLY", null);
                keys = true;
            }
        } catch (Throwable error) {
            error(name, "scheme", "FAIL", error);
        } finally {
            if (session != null) closeSession(name, drm, session);
            if (drm != null) {
                try { drm.close(); row(name, "MediaDrm.close", "PASS", null, null); }
                catch (Throwable error) { error(name, "MediaDrm.close", "FAIL", error); }
            }
            row(name, "summary", keys ? "PASS" : "FAIL", null, null);
        }
    }

    private void support(String name, UUID uuid, String mime) {
        String check = mime == null ? "isCryptoSchemeSupported" : "isCryptoSchemeSupported." + mime;
        try {
            boolean supported = mime == null ? MediaDrm.isCryptoSchemeSupported(uuid)
                    : MediaDrm.isCryptoSchemeSupported(uuid, mime);
            row(name, check, supported ? "PASS" : "FAIL", supported ? null : "UNSUPPORTED_SCHEME_OR_MIME", null);
        } catch (Throwable error) { error(name, check, "FAIL", error); }
    }

    private void properties(String name, MediaDrm drm, String phase) {
        for (String property : PROPERTIES) {
            try {
                String value = drm.getPropertyString(property);
                row(name, "property." + phase + "." + property, "PASS", null,
                        Policy.propertyValue(property, value));
            } catch (Throwable error) {
                error(name, "property." + phase + "." + property, "UNSUPPORTED", error);
            }
        }
        // Standard typed accessors complement vendor-specific property strings.
        try { drm.getConnectedHdcpLevel(); row(name, "getConnectedHdcpLevel." + phase, "PASS", null, "omitted"); }
        catch (Throwable error) { error(name, "getConnectedHdcpLevel." + phase, "UNSUPPORTED", error); }
        try { drm.getMaxHdcpLevel(); row(name, "getMaxHdcpLevel." + phase, "PASS", null, "omitted"); }
        catch (Throwable error) { error(name, "getMaxHdcpLevel." + phase, "UNSUPPORTED", error); }
        try { drm.getMaxSessionCount(); row(name, "getMaxSessionCount." + phase, "PASS", null, "omitted"); }
        catch (Throwable error) { error(name, "getMaxSessionCount." + phase, "UNSUPPORTED", error); }
    }

    private MediaDrm.ProvisionRequest provisionRequest(String name, MediaDrm drm) {
        try {
            MediaDrm.ProvisionRequest request = drm.getProvisionRequest();
            if (request == null || request.getData().length == 0) {
                row(name, "getProvisionRequest", "FAIL", "EMPTY_REQUEST", null);
                return null;
            }
            row(name, "getProvisionRequest", "PASS", null, null);
            return request;
        } catch (Throwable error) {
            error(name, "getProvisionRequest", "UNSUPPORTED", error);
            return null;
        }
    }

    private boolean provision(String name, MediaDrm drm, MediaDrm.ProvisionRequest request) {
        HttpURLConnection connection = null;
        byte[] response = null;
        byte[] body = null;
        try {
            if (request == null) {
                row(name, "provision.POST", "FAIL", "NO_REQUEST", null);
                return false;
            }
            String url = request.getDefaultUrl();
            if (!Policy.allowedProvisionUrl(url)) {
                row(name, "provision.POST", "FAIL", "DESTINATION_REJECTED", null);
                return false;
            }
            byte[] signed = request.getData();
            if (signed.length == 0 || signed.length > MAX_BODY) {
                row(name, "provision.POST", "FAIL", "REQUEST_SIZE", null);
                return false;
            }
            // Current Media3 standard flow: signedRequest in JSON, POST to the
            // plugin's Google URL. Never put the signed data in a logged URL.
            body = new JSONObject().put("signedRequest", new String(signed, StandardCharsets.UTF_8))
                    .toString().getBytes(StandardCharsets.UTF_8);
            connection = (HttpURLConnection) new URL(url).openConnection();
            connection.setInstanceFollowRedirects(false);
            connection.setConnectTimeout(10000);
            connection.setReadTimeout(10000);
            connection.setUseCaches(false);
            connection.setRequestMethod("POST");
            connection.setRequestProperty("Content-Type", "application/json; charset=utf-8");
            connection.setDoOutput(true);
            connection.setFixedLengthStreamingMode(body.length);
            try (OutputStream stream = connection.getOutputStream()) { stream.write(body); }
            int httpCode = connection.getResponseCode();
            row(name, "provision.HTTP", httpCode >= 200 && httpCode < 300 ? "PASS" : "FAIL",
                    Integer.toString(httpCode), null);
            if (httpCode < 200 || httpCode >= 300) return false;
            try (InputStream input = connection.getInputStream()) {
                response = readBounded(input);
            }
            if (response.length == 0) {
                row(name, "provideProvisionResponse", "FAIL", "EMPTY_RESPONSE", null);
                return false;
            }
            drm.provideProvisionResponse(response);
            row(name, "provideProvisionResponse", "PASS", null, null);
            return true;
        } catch (Throwable error) {
            error(name, "provision", "FAIL", error);
            return false;
        } finally {
            if (response != null) Arrays.fill(response, (byte) 0);
            if (body != null) Arrays.fill(body, (byte) 0);
            if (connection != null) connection.disconnect();
        }
    }

    private static byte[] readBounded(InputStream input) throws IOException {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] buffer = new byte[4096];
        int count;
        while ((count = input.read(buffer)) != -1) {
            if (out.size() + count > MAX_BODY) throw new IOException();
            out.write(buffer, 0, count);
        }
        return out.toByteArray();
    }

    private static MediaDrm.KeyRequest keyRequest(MediaDrm drm, byte[] session, boolean local)
            throws NotProvisionedException {
        return drm.getKeyRequest(session, local ? Fixtures.clearKeyPssh() : Fixtures.widevinePssh(),
                "video/mp4", MediaDrm.KEY_TYPE_STREAMING, new HashMap<String, String>());
    }

    private boolean clearKey(String name, MediaDrm drm, byte[] session, byte[] request) throws Exception {
        JSONArray kids = new JSONObject(new String(request, StandardCharsets.UTF_8)).getJSONArray("kids");
        if (kids.length() != 1 || !Arrays.equals(Fixtures.KID,
                Base64.decode(kids.getString(0), Base64.URL_SAFE | Base64.NO_WRAP | Base64.NO_PADDING))) {
            throw new IllegalArgumentException();
        }
        row(name, "request.publicKidMatches", "PASS", null, null);
        JSONObject key = new JSONObject().put("kty", "oct").put("kid", b64(Fixtures.KID)).put("k", b64(Fixtures.KEY));
        byte[] response = new JSONObject().put("keys", new JSONArray().put(key)).put("type", "temporary")
                .toString().getBytes(StandardCharsets.UTF_8);
        drm.provideKeyResponse(session, response);
        row(name, "provideKeyResponse.local", "PASS", null, null);
        MediaCrypto crypto = null;
        boolean cryptoOk = true;
        try {
            crypto = new MediaCrypto(Fixtures.CLEARKEY, session);
            row(name, "MediaCrypto", "PASS", null, null);
        } catch (Throwable error) {
            error(name, "MediaCrypto", "FAIL", error);
            cryptoOk = false;
        } finally {
            if (crypto != null) crypto.release();
        }
        // CryptoInfo.key is the public KID, not the plaintext AES key.
        MediaCodec.CryptoInfo info = new MediaCodec.CryptoInfo();
        info.set(1, new int[]{0}, new int[]{Fixtures.CIPHER.length}, Fixtures.KID.clone(),
                Fixtures.IV.clone(), MediaCodec.CRYPTO_MODE_AES_CTR);
        row(name, "CryptoInfo", "PASS", null, null);
        row(name, "CryptoInfo.decrypt", "SKIP", "NO_PUBLIC_DECRYPT_API", null);
        MediaDrm.CryptoSession cipher;
        try {
            cipher = drm.getCryptoSession(session, "AES/CTR/NoPadding", "HmacSHA256");
        } catch (Throwable error) {
            // AOSP ClearKey commonly rejects the generic crypto extension.
            error(name, "CryptoSession.create", "UNSUPPORTED", error);
            row(name, "CryptoSession.decrypt.knownAnswer", "SKIP", "NO_CRYPTO_SESSION", null);
            return cryptoOk;
        }
        row(name, "CryptoSession.create", "PASS", null, null);
        try {
            byte[] plain = cipher.decrypt(Fixtures.KID, Fixtures.CIPHER, Fixtures.IV);
            boolean match = Arrays.equals(plain, Fixtures.PLAIN);
            row(name, "CryptoSession.decrypt.knownAnswer", match ? "PASS" : "FAIL",
                    match ? null : "PLAINTEXT_MISMATCH", null);
            return cryptoOk && match;
        } catch (Throwable error) {
            error(name, "CryptoSession.decrypt.knownAnswer", "FAIL", error);
            return false;
        }
    }

    private static String b64(byte[] data) {
        return Base64.encodeToString(data, Base64.URL_SAFE | Base64.NO_WRAP | Base64.NO_PADDING);
    }

    private void closeSession(String name, MediaDrm drm, byte[] session) {
        try { drm.closeSession(session); row(name, "closeSession", "PASS", null, null); }
        catch (Throwable error) { error(name, "closeSession", "FAIL", error); }
    }

    private void error(String scheme, String check, String result, Throwable error) {
        // Never use getMessage/getDiagnosticInfo/toString/stack traces: these may
        // contain a URL, signed request, certificate, serial or unique identifier.
        String code;
        if (error instanceof NotProvisionedException) code = "NOT_PROVISIONED";
        else if (error instanceof UnsupportedSchemeException) code = "UNSUPPORTED_SCHEME";
        else if (error instanceof DeniedByServerException) code = "DENIED_BY_SERVER";
        else if (error instanceof ResourceBusyException) code = "RESOURCE_BUSY";
        else if (error instanceof MediaDrm.MediaDrmStateException)
            code = "DRM_STATE_" + ((MediaDrm.MediaDrmStateException) error).getErrorCode();
        else if (error instanceof MediaDrm.SessionException)
            code = "DRM_SESSION_" + ((MediaDrm.SessionException) error).getErrorCode();
        else if (error instanceof java.net.SocketTimeoutException) code = "NETWORK_TIMEOUT";
        else if (error instanceof javax.net.ssl.SSLException) code = "TLS_ERROR";
        else if (error instanceof java.net.UnknownHostException) code = "DNS_ERROR";
        else if (error instanceof IOException) code = "IO_ERROR";
        else if (error instanceof UnsupportedOperationException) code = "UNSUPPORTED_OPERATION";
        else if (error instanceof IllegalArgumentException) code = "INVALID_ARGUMENT";
        else if (error instanceof IllegalStateException) code = "INVALID_STATE";
        else if (error instanceof SecurityException) code = "SECURITY_ERROR";
        else code = "OTHER_ERROR";
        row(scheme, check, result, code, null);
    }

    private synchronized void row(String scheme, String check, String result, String code, String value) {
        try {
            JSONObject json = new JSONObject().put("scheme", scheme).put("check", check).put("result", result);
            if (code != null) json.put("code", code);
            if (value != null) json.put("value", value);
            String line = json.toString();
            Log.i(TAG, line);
            if (!fileFailed) {
                output.write((line + "\n").getBytes(StandardCharsets.UTF_8));
                output.flush();
            }
        } catch (Throwable error) {
            fileFailed = true;
            Log.i(TAG, "{\"scheme\":\"probe\",\"check\":\"write\",\"result\":\"FAIL\",\"code\":\"FILE_IO\"}");
        }
    }
}
