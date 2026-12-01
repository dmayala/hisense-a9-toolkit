package org.a9.r20;

import android.graphics.ImageFormat;
import android.graphics.Rect;
import android.media.Image;
import android.media.MediaCodec;
import android.media.MediaCodecInfo;
import android.media.MediaCrypto;
import android.media.MediaDrm;
import android.media.MediaExtractor;
import android.media.MediaFormat;
import android.os.SystemClock;
import android.util.Base64;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.HashMap;
import java.util.UUID;
import org.json.JSONArray;
import org.json.JSONObject;

/** Bounded silent app_process probe: decoders, fresh GPS, or rear torch/AF preview.
 * No encoder, player, audio output, still capture or recording. */
public final class ResidualProbe {
    private static final UUID CLEARKEY = UUID.fromString("e2719d58-a985-b3c9-781a-b030af78d30e");
    private static final UUID COMMON = UUID.fromString("1077efec-c0b2-4d02-ace3-3c1e52e2fb4b");
    private static final byte[] KID = hex("000102030405060708090a0b0c0d0e0f");
    private static final byte[] KEY = hex("2b7e151628aed2a6abf7158809cf4f3c");
    private static final int FRAMES = 12;
    private static volatile String stage = "arguments";
    private static boolean decodeClosed = true;

    private static byte[] hex(String value) {
        byte[] result = new byte[value.length() / 2];
        for (int i = 0; i < result.length; i++)
            result[i] = (byte)Integer.parseInt(value.substring(i * 2, i * 2 + 2), 16);
        return result;
    }
    private static String hex(byte[] value) {
        StringBuilder out = new StringBuilder();
        for (byte b : value) out.append(String.format(java.util.Locale.ROOT, "%02x", b & 255));
        return out.toString();
    }
    private static String b64(byte[] value) {
        return Base64.encodeToString(value, Base64.URL_SAFE | Base64.NO_WRAP | Base64.NO_PADDING);
    }
    private static void require(boolean ok) throws Exception {
        require(ok, "probe assertion failed");
    }
    private static void require(boolean ok, String reason) throws Exception {
        if (!ok) throw new IllegalStateException(reason);
    }
    private static String errorText(Throwable error, String where) {
        StackTraceElement[] stack = error.getStackTrace();
        String top = stack.length == 0 ? "unavailable" : stack[0].toString();
        String call = "unavailable";
        for (StackTraceElement frame : stack) {
            if (frame.getClassName().equals(ResidualProbe.class.getName())
                    && !frame.getMethodName().equals("require")) {
                call = frame.getMethodName() + ":" + frame.getLineNumber();
                break;
            }
        }
        // Keep stage + method/line first: host evidence truncates at 240 chars.
        return "stage=" + where + " top=" + top + " probe=" + call + " " + error;
    }
    private static void recordError(JSONObject result, Throwable error, String where) {
        try { result.put("error", 1).put("error_text", errorText(error, where)); }
        catch (Exception ignored) { }
    }
    private static byte[] pssh() {
        return ByteBuffer.allocate(52).putInt(52).putInt(0x70737368).putInt(0x01000000)
                .putLong(COMMON.getMostSignificantBits()).putLong(COMMON.getLeastSignificantBits())
                .putInt(1).put(KID).putInt(0).array();
    }

    // Canonical visible I420 plane order, strips codec padding/row/pixel stride.
    // Host ffmpeg hashes this same Y,U,V byte order for all twelve frames.
    private static void hashImage(Image image, MessageDigest hash) throws Exception {
        require(image != null && image.getFormat() == ImageFormat.YUV_420_888);
        Rect crop = image.getCropRect();
        require(crop.width() == 160 && crop.height() == 120 && (crop.left & 1) == 0 && (crop.top & 1) == 0);
        Image.Plane[] planes = image.getPlanes();
        require(planes.length == 3);
        for (int p = 0; p < 3; p++) {
            int shift = p == 0 ? 0 : 1;
            int width = crop.width() >> shift, height = crop.height() >> shift;
            ByteBuffer buffer = planes[p].getBuffer().duplicate();
            int rowStride = planes[p].getRowStride(), pixelStride = planes[p].getPixelStride();
            int origin = buffer.position() + (crop.top >> shift) * rowStride + (crop.left >> shift) * pixelStride;
            byte[] row = new byte[width];
            for (int y = 0; y < height; y++) {
                for (int x = 0; x < width; x++)
                    row[x] = buffer.get(origin + y * rowStride + x * pixelStride);
                hash.update(row);
            }
        }
    }

    private static void decode(String path, String component, MediaCrypto crypto,
                               boolean encrypted, String expected, JSONObject result) throws Exception {
        MediaExtractor extractor = new MediaExtractor();
        MediaCodec codec = null;
        boolean started = false;
        Throwable failure = null;
        try {
            stage = "extractor.setDataSource";
            extractor.setDataSource(path);
            stage = "extractor.trackFormat";
            require(extractor.getTrackCount() == 1);
            MediaFormat format = extractor.getTrackFormat(0);
            require("video/avc".equals(format.getString(MediaFormat.KEY_MIME)));
            require(format.getInteger(MediaFormat.KEY_WIDTH) == 160 && format.getInteger(MediaFormat.KEY_HEIGHT) == 120);
            extractor.selectTrack(0);
            // Exact names only. Flags=0 is a decoder configuration, always.
            stage = "codec.createByCodecName";
            codec = MediaCodec.createByCodecName(component);
            require(component.equals(codec.getName()));
            result.put("named", true);
            if (encrypted) format.setInteger(MediaFormat.KEY_COLOR_FORMAT,
                    MediaCodecInfo.CodecCapabilities.COLOR_FormatYUV420Flexible);
            stage = "codec.configure";
            codec.configure(format, null, crypto, 0);
            stage = "codec.start";
            codec.start(); started = true;
            boolean sentEos = false, eos = false;
            int frames = 0, samples = 0, encryptedSamples = 0;
            long lastPts = -1;
            long deadline = SystemClock.elapsedRealtime() + 12000;
            MediaCodec.BufferInfo info = new MediaCodec.BufferInfo();
            MessageDigest hash = MessageDigest.getInstance("SHA-256");
            while (!eos && SystemClock.elapsedRealtime() < deadline) {
                if (!sentEos) {
                    stage = "codec.dequeueInputBuffer";
                    int input = codec.dequeueInputBuffer(10000);
                    if (input >= 0) {
                        stage = "codec.getInputBuffer";
                        ByteBuffer buffer = codec.getInputBuffer(input);
                        require(buffer != null); buffer.clear();
                        stage = "extractor.readSampleData";
                        int bytes = extractor.readSampleData(buffer, 0);
                        if (bytes < 0) {
                            stage = "codec.queueEos";
                            codec.queueInputBuffer(input, 0, 0, 0, MediaCodec.BUFFER_FLAG_END_OF_STREAM);
                            sentEos = true;
                        } else {
                            require(bytes > 0 && samples < FRAMES);
                            stage = "extractor.getSampleTime";
                            long pts = extractor.getSampleTime();
                            if (encrypted) {
                                MediaCodec.CryptoInfo ci = new MediaCodec.CryptoInfo();
                                stage = "extractor.getSampleCryptoInfo[" + samples + "]";
                                require(extractor.getSampleCryptoInfo(ci), "sample crypto metadata missing");
                                stage = "cryptoInfo.validate[" + samples + "]";
                                require(java.util.Arrays.equals(ci.key, KID), "sample KID mismatch");
                                require(ci.mode == MediaCodec.CRYPTO_MODE_AES_CTR, "sample mode is not AES-CTR");
                                require(ci.iv != null && ci.iv.length == 16, "sample IV must be 16 bytes");
                                require(ci.numSubSamples > 0 && ci.numBytesOfEncryptedData != null
                                        && ci.numBytesOfEncryptedData.length >= ci.numSubSamples
                                        && (ci.numBytesOfClearData == null
                                            || ci.numBytesOfClearData.length >= ci.numSubSamples),
                                        "sample subsample layout invalid");
                                long cryptBytes = 0, totalBytes = 0;
                                for (int s = 0; s < ci.numSubSamples; s++) {
                                    int clear = ci.numBytesOfClearData == null ? 0 : ci.numBytesOfClearData[s];
                                    int secret = ci.numBytesOfEncryptedData[s];
                                    require(clear >= 0 && secret >= 0, "negative subsample size");
                                    cryptBytes += secret;
                                    totalBytes += (long)clear + secret;
                                }
                                require(cryptBytes > 0 && totalBytes == bytes, "sample byte coverage mismatch");
                                // cenc AES-CTR encrypts all encrypted bytes, with no skip pattern.
                                MediaCodec.CryptoInfo.Pattern pattern = ci.getPattern();
                                require(pattern == null || (pattern.getEncryptBlocks() == 0
                                        && pattern.getSkipBlocks() == 0), "unexpected CENC pattern");
                                stage = "codec.queueSecureInputBuffer[" + samples + "]";
                                codec.queueSecureInputBuffer(input, 0, ci, pts, 0);
                                encryptedSamples++;
                            } else {
                                stage = "codec.queueInputBuffer";
                                require((extractor.getSampleFlags() & MediaExtractor.SAMPLE_FLAG_ENCRYPTED) == 0);
                                codec.queueInputBuffer(input, 0, bytes, pts, 0);
                            }
                            samples++;
                            stage = "extractor.advance";
                            extractor.advance();
                        }
                    }
                }
                stage = "codec.dequeueOutputBuffer";
                int output = codec.dequeueOutputBuffer(info, 10000);
                if (output >= 0) {
                    Throwable outputFailure = null;
                    try {
                        stage = "output.validate";
                        if (info.size > 0 && (info.flags & MediaCodec.BUFFER_FLAG_CODEC_CONFIG) == 0) {
                            require(info.presentationTimeUs > lastPts && frames < FRAMES);
                            lastPts = info.presentationTimeUs;
                            if (encrypted) {
                                stage = "codec.getOutputImage";
                                Image image = codec.getOutputImage(output);
                                stage = "output.hashImage";
                                try { hashImage(image, hash); }
                                finally { if (image != null) image.close(); }
                            }
                            frames++;
                            result.put("frames", frames);
                        }
                        eos = (info.flags & MediaCodec.BUFFER_FLAG_END_OF_STREAM) != 0;
                    } catch (Throwable error) {
                        outputFailure = error;
                        throw error;
                    } finally {
                        if (outputFailure == null) stage = "codec.releaseOutputBuffer";
                        try { codec.releaseOutputBuffer(output, false); } // Never render.
                        catch (Throwable error) {
                            if (outputFailure != null) outputFailure.addSuppressed(error);
                            else throw error;
                        }
                    }
                }
            }
            result.put("frames", frames).put("eos", eos);
            stage = "decode.frameCountAndEos";
            require(sentEos && eos && samples == FRAMES && frames == FRAMES);
            if (encrypted) {
                stage = "decode.clearHash";
                String actual = hex(hash.digest());
                result.put("sha256", actual).put("expected_sha256", expected)
                        .put("encrypted_samples", encryptedSamples);
                require(encryptedSamples == FRAMES && actual.equals(expected));
            }
        } catch (Throwable error) {
            failure = error;
            throw error;
        } finally {
            // Cleanup failures prevent ok/closed. Each release still runs.
            Throwable cleanup = null;
            String cleanupStage = null;
            try { if (started) codec.stop(); }
            catch (Throwable error) { cleanup = error; cleanupStage = "codec.stop"; }
            try { if (codec != null) codec.release(); }
            catch (Throwable error) {
                if (cleanup == null) { cleanup = error; cleanupStage = "codec.release"; }
                else cleanup.addSuppressed(error);
            }
            try { extractor.release(); }
            catch (Throwable error) {
                if (cleanup == null) { cleanup = error; cleanupStage = "extractor.release"; }
                else cleanup.addSuppressed(error);
            }
            if (cleanup != null) {
                decodeClosed = false;
                if (failure != null) failure.addSuppressed(cleanup);
                else {
                    stage = cleanupStage;
                    if (cleanup instanceof Exception) throw (Exception)cleanup;
                    throw (Error)cleanup;
                }
            }
        }
    }

    private static void systemIdentity() throws Exception {
        stage = "hardware.systemIdentity";
        // Root-adbd images may omit su. Drop before creating the context or
        // making any framework request: root is not the foreground system UID.
        // These public libcore APIs perform the same setgid/setuid as AOSP su.
        if (android.system.Os.getuid() == 0) {
            android.system.Os.setgid(1000);
            android.system.Os.setuid(1000);
        }
        require(android.system.Os.getuid() == 1000 && android.system.Os.geteuid() == 1000
                && android.system.Os.getgid() == 1000 && android.system.Os.getegid() == 1000,
                "hardware probe must run as Android system UID/GID");
    }

    // The system context gives bare app_process a stable op-package, as for DRM.
    private static android.content.Context systemContext() throws Exception {
        stage = "ActivityThread.systemMain";
        if (android.os.Looper.getMainLooper() == null) android.os.Looper.prepareMainLooper();
        Object thread = Class.forName("android.app.ActivityThread").getMethod("systemMain").invoke(null);
        return (android.content.Context)thread.getClass().getMethod("getSystemContext").invoke(thread);
    }

    /** Thread-safe numerical snapshot, also usable if a framework call stalls. */
    private static final class GnssProgress {
        final long start = SystemClock.elapsedRealtime();
        final long deadline;
        long startNanos = Long.MAX_VALUE, requestStart = -1;
        boolean identity, foreground, fix;
        int satellites, satellitesMax, used, callbacks, halTtff = -1;
        long ttff = -1;
        float cn0Max, accuracy;
        GnssProgress(int seconds) { deadline = start + seconds * 1000L; }
        synchronized void identity() { identity = true; }
        synchronized void foreground() { foreground = true; }
        synchronized void firstFix(int millis) { halTtff = millis; }
        synchronized void requestStart() {
            startNanos = SystemClock.elapsedRealtimeNanos();
            requestStart = SystemClock.elapsedRealtime();
        }
        synchronized void satellites(android.location.GnssStatus value) {
            satellites = value.getSatelliteCount();
            satellitesMax = Math.max(satellitesMax, satellites);
            callbacks++;
            used = 0;
            for (int i = 0; i < satellites; i++) {
                if (value.usedInFix(i)) used++;
                float cn0 = value.getCn0DbHz(i);
                if (Float.isFinite(cn0) && cn0 > cn0Max) cn0Max = cn0;
            }
        }
        synchronized boolean location(android.location.Location value) {
            if (fix || requestStart < 0 || value.getElapsedRealtimeNanos() < startNanos || value.isMock()
                    || !android.location.LocationManager.GPS_PROVIDER.equals(value.getProvider())
                    || !value.hasAccuracy() || !Float.isFinite(value.getAccuracy()) || value.getAccuracy() <= 0)
                return false;
            fix = true;
            ttff = SystemClock.elapsedRealtime() - requestStart;
            accuracy = value.getAccuracy();
            return true;
        }
        synchronized void snapshot(JSONObject out) throws Exception {
            out.put("fix", fix).put("fresh", fix).put("foreground", foreground)
                    .put("elapsed_ms", SystemClock.elapsedRealtime() - start)
                    .put("satellites", satellites).put("satellites_max", satellitesMax)
                    .put("used_in_fix", used).put("status_callbacks", callbacks)
                    .put("cn0_max_dbhz", (double)cn0Max).put("ttff_ms", ttff).put("hal_ttff_ms", halTtff);
            if (identity) out.put("uid", 1000).put("gid", 1000);
            if (fix) out.put("accuracy_m", (double)accuracy);
            // No coordinates, wall-clock time, satellite IDs or NMEA.
        }
    }

    private static void gnss(android.content.Context context, GnssProgress progress, JSONObject out) throws Exception {
        stage = "gnss.foregroundIdentity";
        android.app.ActivityManager activity = context.getSystemService(android.app.ActivityManager.class);
        int importance = (Integer) android.app.ActivityManager.class.getMethod("getUidImportance", int.class)
                .invoke(activity, android.os.Process.myUid());  // @SystemApi, absent from the public SDK jar
        require(importance <= android.app.ActivityManager.RunningAppProcessInfo.IMPORTANCE_FOREGROUND_SERVICE,
                "GPS request UID is not foreground");
        progress.foreground();
        final android.location.LocationManager manager = context.getSystemService(android.location.LocationManager.class);
        final android.os.HandlerThread worker = new android.os.HandlerThread("A9GnssProbe");
        worker.start();
        final android.os.Handler handler = new android.os.Handler(worker.getLooper());
        final java.util.concurrent.CountDownLatch fix = new java.util.concurrent.CountDownLatch(1);
        android.location.GnssStatus.Callback status = new android.location.GnssStatus.Callback() {
            @Override public void onFirstFix(int millis) { progress.firstFix(millis); }
            @Override public void onSatelliteStatusChanged(android.location.GnssStatus value) { progress.satellites(value); }
        };
        android.location.LocationListener listener = new android.location.LocationListener() {
            @Override public void onLocationChanged(android.location.Location value) {
                if (progress.location(value)) fix.countDown();
            }
            @Override public void onProviderEnabled(String provider) { }
            @Override public void onProviderDisabled(String provider) { }
            @Override public void onStatusChanged(String provider, int code, android.os.Bundle extras) { }
        };
        boolean closed = true;
        try {
            stage = "gnss.registerStatus";
            require(manager.registerGnssStatusCallback(status, handler), "GNSS status registration refused");
            stage = "gnss.requestLocationUpdates";
            // One foreground request; no last-known location, mock or assistance deletion.
            progress.requestStart();
            manager.requestLocationUpdates(android.location.LocationManager.GPS_PROVIDER, 1000, 0f,
                    listener, worker.getLooper());
            stage = "gnss.awaitFreshFix";
            // Absolute budget includes context/registration; reserve ten seconds for cleanup.
            long reserve = Math.min(10000, (progress.deadline - progress.start) / 2);
            long wait = Math.max(0, progress.deadline - reserve - SystemClock.elapsedRealtime());
            boolean received = fix.await(wait, java.util.concurrent.TimeUnit.MILLISECONDS);
            require(received, "no fresh GPS fix within observation budget");
        } catch (Exception error) {
            recordError(out, error, stage);
            throw error;
        } finally {
            stage = "gnss.cleanup";
            try { manager.removeUpdates(listener); } catch (Throwable error) { closed = false; }
            try { manager.unregisterGnssStatusCallback(status); } catch (Throwable error) { closed = false; }
            worker.quitSafely(); worker.join(2000);
            closed &= !worker.isAlive();
            out.put("closed", closed);
            require(closed, "GNSS listener/status cleanup failed");
        }
    }

    // A stuck binder call (including cleanup) must still produce a terminal
    // partial failure. Process exit releases owned resources; never claim closed.
    private static Thread gnssDeadline(final GnssProgress progress,
            final java.util.concurrent.atomic.AtomicBoolean terminal) {
        Thread timer = new Thread(() -> {
            long remaining;
            long emitAt = progress.deadline - Math.min(1000, (progress.deadline - progress.start) / 4);
            while ((remaining = emitAt - SystemClock.elapsedRealtime()) > 0)
                SystemClock.sleep(remaining);
            try {
                JSONObject partial = new JSONObject().put("mode", "gnss").put("ok", false)
                        .put("closed", false).put("deadline", true);
                progress.snapshot(partial);
                recordError(partial, new IllegalStateException("GNSS deadline; cleanup unconfirmed"), stage);
                if (emitHardwareResult(partial, terminal)) System.exit(1);
            } catch (Exception ignored) { }
        }, "A9GnssDeadline");
        timer.setDaemon(true);
        timer.start();
        return timer;
    }

    private interface Ready { boolean get(); }
    private static void await(Ready ready, long deadline, java.util.concurrent.atomic.AtomicReference<Throwable> failure) throws Exception {
        while (!ready.get() && failure.get() == null && SystemClock.elapsedRealtime() < deadline)
            SystemClock.sleep(25);
        if (failure.get() != null) throw new IllegalStateException("asynchronous camera error", failure.get());
        require(ready.get(), "camera callback timed out");
    }

    private interface Close { void run() throws Exception; }
    private static boolean closeAndAwait(Close close, Ready closed, long millis) {
        boolean clean = true;
        try { close.run(); } catch (Throwable error) { clean = false; }
        long deadline = SystemClock.elapsedRealtime() + millis;
        while (!closed.get() && SystemClock.elapsedRealtime() < deadline) SystemClock.sleep(25);
        return clean && closed.get();
    }

    private static void camera(android.content.Context context, JSONObject out) throws Exception {
        final android.hardware.camera2.CameraManager manager = context.getSystemService(android.hardware.camera2.CameraManager.class);
        String selected = null;
        android.hardware.camera2.CameraCharacteristics chars = null;
        stage = "camera.selectRearFlashAutoFocus";
        for (String id : manager.getCameraIdList()) {
            android.hardware.camera2.CameraCharacteristics c = manager.getCameraCharacteristics(id);
            int[] modes = c.get(android.hardware.camera2.CameraCharacteristics.CONTROL_AF_AVAILABLE_MODES);
            boolean auto = false;
            if (modes != null) for (int mode : modes) auto |= mode == android.hardware.camera2.CameraMetadata.CONTROL_AF_MODE_AUTO;
            if (Integer.valueOf(android.hardware.camera2.CameraCharacteristics.LENS_FACING_BACK).equals(c.get(android.hardware.camera2.CameraCharacteristics.LENS_FACING))
                    && Boolean.TRUE.equals(c.get(android.hardware.camera2.CameraCharacteristics.FLASH_INFO_AVAILABLE)) && auto) {
                selected = id; chars = c; break;
            }
        }
        require(selected != null, "rear flash/AUTO AF camera unavailable");
        final String id = selected;
        android.util.Size[] sizes = chars.get(android.hardware.camera2.CameraCharacteristics.SCALER_STREAM_CONFIGURATION_MAP)
                .getOutputSizes(ImageFormat.YUV_420_888);
        android.util.Size size = null;
        for (android.util.Size s : sizes)
            if (s.getWidth() >= 160 && s.getHeight() >= 120 && (size == null
                    || (long)s.getWidth()*s.getHeight() < (long)size.getWidth()*size.getHeight())) size = s;
        require(size != null, "YUV preview size unavailable");
        final android.os.HandlerThread worker = new android.os.HandlerThread("A9CameraProbe");
        worker.start();
        android.os.Handler handler = new android.os.Handler(worker.getLooper());
        final java.util.concurrent.atomic.AtomicReference<Throwable> failure = new java.util.concurrent.atomic.AtomicReference<>();
        final java.util.concurrent.atomic.AtomicReference<Boolean> torch = new java.util.concurrent.atomic.AtomicReference<>();
        final java.util.concurrent.atomic.AtomicBoolean available = new java.util.concurrent.atomic.AtomicBoolean();
        final java.util.concurrent.atomic.AtomicBoolean closing = new java.util.concurrent.atomic.AtomicBoolean();
        final java.util.concurrent.atomic.AtomicBoolean deviceClosed = new java.util.concurrent.atomic.AtomicBoolean();
        final java.util.concurrent.atomic.AtomicBoolean sessionClosed = new java.util.concurrent.atomic.AtomicBoolean();
        final java.util.concurrent.atomic.AtomicReference<android.hardware.camera2.CameraDevice> device = new java.util.concurrent.atomic.AtomicReference<>();
        final java.util.concurrent.atomic.AtomicReference<android.hardware.camera2.CameraCaptureSession> session = new java.util.concurrent.atomic.AtomicReference<>();
        final java.util.concurrent.atomic.AtomicInteger frames = new java.util.concurrent.atomic.AtomicInteger();
        final java.util.concurrent.atomic.AtomicInteger firstAf = new java.util.concurrent.atomic.AtomicInteger(-1);
        final java.util.concurrent.atomic.AtomicInteger changedAf = new java.util.concurrent.atomic.AtomicInteger(-1);
        final java.util.concurrent.atomic.AtomicBoolean triggered = new java.util.concurrent.atomic.AtomicBoolean();
        final java.util.concurrent.atomic.AtomicBoolean afChanged = new java.util.concurrent.atomic.AtomicBoolean();
        android.hardware.camera2.CameraManager.TorchCallback torchCallback = new android.hardware.camera2.CameraManager.TorchCallback() {
            @Override public void onTorchModeChanged(String camera, boolean on) { if (id.equals(camera)) torch.set(on); }
        };
        android.hardware.camera2.CameraManager.AvailabilityCallback availability = new android.hardware.camera2.CameraManager.AvailabilityCallback() {
            @Override public void onCameraAvailable(String camera) { if (id.equals(camera)) available.set(true); }
            @Override public void onCameraUnavailable(String camera) { if (id.equals(camera)) available.set(false); }
        };
        android.media.ImageReader reader = null;
        boolean torchOwned = false;
        boolean closed = true;
        long deadline = SystemClock.elapsedRealtime() + 30000;
        try {
            stage = "camera.initialCallbacks";
            manager.registerTorchCallback(torchCallback, handler);
            manager.registerAvailabilityCallback(availability, handler);
            await(() -> torch.get() != null && available.get(), deadline, failure);
            require(Boolean.FALSE.equals(torch.get()), "torch already on; preserve existing owner");
            stage = "camera.torchOn";
            torchOwned = true; // Before mutation, including uncertain binder replies.
            manager.setTorchMode(id, true);
            await(() -> Boolean.TRUE.equals(torch.get()), deadline, failure);
            out.put("torch_on", true);
            stage = "camera.torchOff";
            manager.setTorchMode(id, false);
            await(() -> Boolean.FALSE.equals(torch.get()), deadline, failure);
            out.put("torch_off", true);
            stage = "camera.open";
            manager.openCamera(id, new android.hardware.camera2.CameraDevice.StateCallback() {
                @Override public void onOpened(android.hardware.camera2.CameraDevice c) {
                    device.set(c); if (closing.get()) c.close();
                }
                @Override public void onDisconnected(android.hardware.camera2.CameraDevice c) {
                    c.close(); failure.compareAndSet(null, new IllegalStateException("camera disconnected"));
                }
                @Override public void onError(android.hardware.camera2.CameraDevice c, int code) {
                    c.close(); failure.compareAndSet(null, new IllegalStateException("camera error code=" + code));
                }
                @Override public void onClosed(android.hardware.camera2.CameraDevice c) { deviceClosed.set(true); }
            }, handler);
            await(() -> device.get() != null, deadline, failure);
            reader = android.media.ImageReader.newInstance(size.getWidth(), size.getHeight(), ImageFormat.YUV_420_888, 2);
            reader.setOnImageAvailableListener(r -> {
                try { Image image = r.acquireLatestImage(); if (image != null) image.close(); }
                catch (Throwable error) { failure.compareAndSet(null, error); }
            }, handler);
            final android.view.Surface target = reader.getSurface();
            stage = "camera.createPreviewSession";
            device.get().createCaptureSession(java.util.Collections.singletonList(target),
                    new android.hardware.camera2.CameraCaptureSession.StateCallback() {
                @Override public void onConfigured(android.hardware.camera2.CameraCaptureSession s) {
                    session.set(s); if (closing.get()) s.close();
                }
                @Override public void onConfigureFailed(android.hardware.camera2.CameraCaptureSession s) {
                    s.close(); failure.compareAndSet(null, new IllegalStateException("preview configure failed"));
                }
                @Override public void onClosed(android.hardware.camera2.CameraCaptureSession s) { sessionClosed.set(true); }
            }, handler);
            await(() -> session.get() != null, deadline, failure);
            android.hardware.camera2.CaptureRequest.Builder preview = device.get().createCaptureRequest(android.hardware.camera2.CameraDevice.TEMPLATE_PREVIEW);
            preview.addTarget(target);
            preview.set(android.hardware.camera2.CaptureRequest.CONTROL_AF_MODE, android.hardware.camera2.CameraMetadata.CONTROL_AF_MODE_AUTO);
            preview.set(android.hardware.camera2.CaptureRequest.CONTROL_AF_TRIGGER, android.hardware.camera2.CameraMetadata.CONTROL_AF_TRIGGER_IDLE);
            android.hardware.camera2.CameraCaptureSession.CaptureCallback metadata = new android.hardware.camera2.CameraCaptureSession.CaptureCallback() {
                @Override public void onCaptureCompleted(android.hardware.camera2.CameraCaptureSession s, android.hardware.camera2.CaptureRequest request,
                        android.hardware.camera2.TotalCaptureResult value) {
                    frames.incrementAndGet();
                    Integer af = value.get(android.hardware.camera2.CaptureResult.CONTROL_AF_STATE);
                    if (af != null) {
                        firstAf.compareAndSet(-1, af);
                        if (triggered.get() && af != firstAf.get()) {
                            changedAf.compareAndSet(-1, af); afChanged.set(true);
                        }
                    }
                }
                @Override public void onCaptureFailed(android.hardware.camera2.CameraCaptureSession s, android.hardware.camera2.CaptureRequest r,
                        android.hardware.camera2.CaptureFailure value) { failure.compareAndSet(null, new IllegalStateException("preview request failed")); }
            };
            stage = "camera.previewBaseline";
            session.get().setRepeatingRequest(preview.build(), metadata, handler);
            await(() -> firstAf.get() >= 0 && frames.get() >= 2, deadline, failure);
            // AF trigger is itself a TEMPLATE_PREVIEW request, never a still or recording request.
            stage = "camera.previewAfTrigger";
            preview.set(android.hardware.camera2.CaptureRequest.CONTROL_AF_TRIGGER, android.hardware.camera2.CameraMetadata.CONTROL_AF_TRIGGER_START);
            triggered.set(true);
            session.get().capture(preview.build(), metadata, handler);
            await(() -> afChanged.get(), deadline, failure);
            out.put("preview_frames", frames.get()).put("af_before", firstAf.get()).put("af_after", changedAf.get())
                    .put("af_changed", true);
        } catch (Exception error) {
            recordError(out, error, stage);
            throw error;
        } finally {
            stage = "camera.cleanup";
            closing.set(true);
            // Session close drains capture sequences asynchronously. Closing the
            // device first can suppress those events and strand session.onClosed.
            boolean sessionClean = closeAndAwait(() -> { if (session.get() != null) session.get().close(); },
                    () -> session.get() == null || sessionClosed.get(), 3000);
            boolean deviceClean = closeAndAwait(() -> { if (device.get() != null) device.get().close(); },
                    () -> device.get() == null || deviceClosed.get(), 2000);
            closed &= sessionClean && deviceClean;
            out.put("session_closed", session.get() == null || sessionClosed.get())
                    .put("device_closed", device.get() == null || deviceClosed.get())
                    .put("session_cleanup", sessionClean).put("device_cleanup", deviceClean);
            boolean readerClosed = false;
            try { if (reader != null) reader.close(); readerClosed = true; } catch (Throwable error) { closed = false; }
            out.put("reader_closed", readerClosed);
            try {
                if (torchOwned) {
                    manager.setTorchMode(id, false);
                    long offDeadline = SystemClock.elapsedRealtime() + 2000;
                    while (!Boolean.FALSE.equals(torch.get()) && SystemClock.elapsedRealtime() < offDeadline) SystemClock.sleep(25);
                    closed &= Boolean.FALSE.equals(torch.get());
                }
                out.put("torch_cleanup", !torchOwned || Boolean.FALSE.equals(torch.get()));
            } catch (Throwable error) { closed = false; out.put("torch_cleanup", false); }
            boolean callbacksRemoved = true;
            try { manager.unregisterTorchCallback(torchCallback); } catch (Throwable error) { callbacksRemoved = false; }
            try { manager.unregisterAvailabilityCallback(availability); } catch (Throwable error) { callbacksRemoved = false; }
            closed &= callbacksRemoved;
            out.put("callbacks_removed", callbacksRemoved);
            worker.quitSafely(); worker.join(2000);
            closed &= !worker.isAlive();
            out.put("worker_stopped", !worker.isAlive())
                    .put("closed", closed).put("camera_inactive", device.get() == null || deviceClosed.get());
            require(closed, "camera/torch cleanup failed");
        }
    }

    private static boolean emitHardwareResult(JSONObject result,
            java.util.concurrent.atomic.AtomicBoolean terminal) {
        synchronized (terminal) {
            if (terminal.get()) return false;
            System.out.println("R23_RESULT " + result.toString());
            System.out.flush();
            terminal.set(true);
            return true;
        }
    }

    private static void hardwareMain(String[] args) {
        JSONObject result = new JSONObject();
        java.util.concurrent.atomic.AtomicBoolean terminal = new java.util.concurrent.atomic.AtomicBoolean();
        GnssProgress progress = null;
        boolean success = false;
        try {
            result.put("mode", args[0]).put("ok", false).put("closed", false);
            if (args[0].equals("gnss")) {
                int seconds = Integer.parseInt(args[2]);
                require(seconds >= 1 && seconds <= 900, "GNSS bound must be 1..900 seconds");
                progress = new GnssProgress(seconds);
                gnssDeadline(progress, terminal);
            }
            systemIdentity();
            if (progress != null) progress.identity();
            result.put("uid", android.system.Os.getuid()).put("gid", android.system.Os.getgid());
            android.content.Context context = systemContext();
            if (progress != null) gnss(context, progress, result);
            else camera(context, result);
            success = true;
        } catch (Throwable error) {
            if (!result.has("error")) recordError(result, error, stage);
            // Do not dump Location/Camera service objects or raw coordinates.
        } finally {
            try {
                if (progress != null) progress.snapshot(result);
                result.put("ok", success && result.optBoolean("closed"));
            } catch (Exception ignored) { }
        }
        if (emitHardwareResult(result, terminal)) System.exit(success && result.optBoolean("closed") ? 0 : 1);
    }

    public static void main(String[] args) {
        if (args.length == 3 && (args[0].equals("gnss") || args[0].equals("camera"))) {
            hardwareMain(args); return;
        }
        JSONObject result = new JSONObject();
        MediaDrm drm = null;
        MediaCrypto crypto = null;
        byte[] session = null;
        boolean success = false, closed = true;
        try {
            require(args.length == 3 && (args[0].equals("decode") || args[0].equals("decrypt")));
            result.put("mode", args[0]).put("ok", false).put("frames", 0)
                    .put("eos", false).put("named", false).put("closed", false);
            if (args[0].equals("decrypt")) {
                require(args[2].matches("[0-9a-f]{64}"));
                // MediaDrm needs an op package name; a bare app_process has none.
                stage = "ActivityThread.systemMain";
                if (android.os.Looper.getMainLooper() == null) android.os.Looper.prepareMainLooper();
                Class.forName("android.app.ActivityThread").getMethod("systemMain").invoke(null);
                stage = "drm.create";
                drm = new MediaDrm(CLEARKEY);
                stage = "drm.openSession";
                session = drm.openSession();
                result.put("session", true);
                stage = "drm.getKeyRequest";
                MediaDrm.KeyRequest request = drm.getKeyRequest(session, pssh(), "video/mp4",
                        MediaDrm.KEY_TYPE_STREAMING, new HashMap<String, String>());
                JSONArray kids = new JSONObject(new String(request.getData(), StandardCharsets.UTF_8)).getJSONArray("kids");
                require(kids.length() == 1 && java.util.Arrays.equals(KID,
                        Base64.decode(kids.getString(0), Base64.URL_SAFE | Base64.NO_WRAP | Base64.NO_PADDING)));
                JSONObject key = new JSONObject().put("kty", "oct").put("kid", b64(KID)).put("k", b64(KEY));
                byte[] response = new JSONObject().put("keys", new JSONArray().put(key))
                        .put("type", "temporary").toString().getBytes(StandardCharsets.UTF_8);
                stage = "drm.provideKeyResponse";
                drm.provideKeyResponse(session, response);
                stage = "crypto.create";
                // Constructor binds this MediaDrm session; no extra setMediaDrmSession needed.
                crypto = new MediaCrypto(CLEARKEY, session);
                result.put("crypto", true);
                decode(args[1] + "/encrypted.mp4", "c2.android.avc.decoder", crypto, true, args[2], result);
            } else {
                decode(args[1] + "/avc.mp4", "c2.v4l2.avc.decoder", null, false, args[2], result);
            }
            success = true;
        } catch (Throwable error) {
            recordError(result, error, stage);
            error.printStackTrace();
        } finally {
            closed = decodeClosed;
            try { if (crypto != null) crypto.release(); }
            catch (Throwable error) {
                closed = false;
                if (!result.has("error")) recordError(result, error, "crypto.release");
            }
            try { if (drm != null && session != null) drm.closeSession(session); }
            catch (Throwable error) {
                closed = false;
                if (!result.has("error")) recordError(result, error, "drm.closeSession");
            }
            try { if (drm != null) drm.release(); }
            catch (Throwable error) {
                closed = false;
                if (!result.has("error")) recordError(result, error, "drm.release");
            }
            try {
                result.put("closed", closed).put("ok", success && closed);
                System.out.println("R20_RESULT " + result.toString());
            } catch (Exception ignored) { }
        }
        System.exit(success && closed ? 0 : 1);
    }
}
