# a9drmprobe

Status: host build/fixtures/signature/manifest checks only; Android DRM runtime
is untested. Intended for the coordinator's A9 mainline LineageOS 23.2 / Android
16 run. Package `org.a9.drmprobe`, minSdk 30, targetSdk 36, no Gradle/dependencies,
media files, playback, decoder creation, root, or platform signing key.

Build offline from the repo with the existing Nix SDK36/JDK21 toolchain:

```sh
python3 -B scripts/mainline/drm/probe/build.py --out /home/user/A9-build/mainline/drm-probe-20261028
cd /home/user/A9-build/mainline/drm-probe-20261028
sha256sum -c SHA256SUMS
```

The output contains `a9drmprobe.apk`, `SHA256SUMS`, `a9drmprobe.apk.sha256`, this
README, `build-result.json` (source hashes/commit and dirty flag), and
`host-checks.log`. `test-only.p12` is generated inside this build directory,
mode 0600, alias `test`, password `android`. Keep it there for debug reinstalls;
it is disposable and is never committed. The builder never installs or invokes
a device tool. It runs five host fixture/policy checks, compiles Java to dex,
packages, aligns, signs, verifies the signature/alignment, and checks the final
manifest. Host JCE validates only the public AES fixture, not Android decryption.

## Coordinator commands

These commands are instructions, not executed by the builder/author. `adb -d`
selects the one USB-connected phone without putting a serial in the commands.
Run one invocation at a time. Network access is needed only if Widevine reports
`NOT_PROVISIONED`; a successful provisioning response may persist a Widevine
device certificate through the platform DRM service.

```sh
OUT=/home/user/A9-build/mainline/drm-probe-20261028
(cd "$OUT" && sha256sum -c SHA256SUMS)
adb -d install -r "$OUT/a9drmprobe.apk"

# Recommended: synchronous, same checks as the activity, exits on completion.
adb -d shell am instrument -w -r org.a9.drmprobe/.ProbeInstrumentation
adb -d exec-out run-as org.a9.drmprobe cat files/results.jsonl > "$OUT/results-instrumentation.jsonl"

# Only the sanitized app tag. Do not collect other DRM/native logging tags.
adb -d logcat -d -v raw -s A9DRM:I '*:S' > "$OUT/A9DRM.log"
```

The activity entry point works with exactly
`am start -n org.a9.drmprobe/.Main`. `am start -W` waits for launch only; use the
completion row rather than treating launch success as probe success. For an
activity run instead of instrumentation (POSIX shell):

```sh
adb -d shell am force-stop org.a9.drmprobe
adb -d shell run-as org.a9.drmprobe rm -f files/results.jsonl
adb -d shell am start -W -n org.a9.drmprobe/.Main
complete=0
for attempt in $(seq 1 100); do
    if adb -d exec-out run-as org.a9.drmprobe cat files/results.jsonl > "$OUT/results-activity.jsonl" 2>/dev/null; then
        if tail -n 1 "$OUT/results-activity.jsonl" | grep -q '"check":"done"'; then
            complete=1
            break
        fi
    fi
    sleep 1
done
test "$complete" -eq 1
```

An optional coordinator cleanup after collecting the result:

```sh
adb -d uninstall org.a9.drmprobe
```

## Checks and interpretation

ClearKey runs first so the local round trip finishes before network-dependent
Widevine work. For each scheme the app checks support without a MIME and with
`video/mp4` and `video/avc`, constructs `MediaDrm`, reads the requested properties,
opens a session, calls `getProvisionRequest`, closes/reopens the session, and
calls `getKeyRequest(video/mp4, KEY_TYPE_STREAMING)` with synthetic CENC PSSH.
Each individual failure is recorded and the other scheme is still attempted.

Properties read before and after the session retry: `vendor`, `version`,
`description`, `algorithms`, `securityLevel`, `systemId`, `hdcpLevel`,
`maxHdcpLevel`, `maxNumberOfSessions`, `oemCryptoApiVersion`. Unsupported strings
are reported independently. Standard `getConnectedHdcpLevel`, `getMaxHdcpLevel`
and `getMaxSessionCount` calls also test their availability. Arbitrary property
strings and HDCP/session-count values are omitted. Values emitted are limited
to recognized `L1/L2/L3`, numeric API security levels, normalized dotted version
numbers, and OEMCrypto API versions. API security levels: 0 unknown, 1 software
crypto, 2 software decode, 3 hardware crypto, 4 hardware decode, 5 hardware all.

Only an actual `NotProvisionedException` on Widevine session/key operations
triggers an HTTPS provisioning POST. There is at most one provisioning attempt
per run. It uses the plugin's returned Google provisioning URL and current
Media3 JSON body `{ "signedRequest": <request data as UTF-8 string> }`. Responses
are passed directly to `provideProvisionResponse`; a fresh session/key request
is then attempted. HTTPS is restricted to `www.googleapis.com` or
`content.googleapis.com`, port 443, path
`/certificateprovisioning/v1/devicecertificates/create`; redirects are rejected.
Unexpected destinations produce `DESTINATION_REJECTED` with no URL in output.
No request goes to a Widevine license server. If already provisioned, the app
still tests `getProvisionRequest` but sends nothing. ClearKey stays local.

The Widevine PSSH is a valid v0 box containing a synthetic public 16-byte KID
in protobuf field 2 (`key_id`), not a sample extracted from the phone. ClearKey
uses the W3C common-system v1 PSSH and the same KID. Its JSON request must name
that exact KID before a local JWK response supplies the public NIST AES key.
The app tests `provideKeyResponse`, creates/releases `MediaCrypto`, and builds
`CryptoInfo` for a 16-byte AES-CTR buffer. `CryptoInfo` is metadata and has no
public decrypt method. As an additional codec-free test it attempts
`MediaDrm.CryptoSession` with AES/CTR/NoPadding and HmacSHA256 and checks the NIST
known plaintext. A rejected crypto extension is `UNSUPPORTED` plus a skipped
decrypt, not a successful decryption. A supported extension returning bad
plaintext or throwing during decrypt is `FAIL`. No codec is created.

`files/results.jsonl` is private app storage, overwritten on each invocation.
Every row is also written under logcat tag `A9DRM`, with `scheme`, `check`,
`result` and optional sanitized `code`/`value`. Each row is flushed immediately.
The app never reads `deviceUniqueId`, device serials, certificate properties,
metrics, plugin log messages, or secure-stop data. `systemId` is read only to
report property availability; its value is omitted (not hashed). Session IDs,
PSSH/request/response bytes, certificates, URLs, raw key-status maps, exception
messages, diagnostic strings, and stack traces never enter app output. Raw
provisioning data stays in memory. The platform/plugin may maintain its own
logs; collect only `A9DRM` as above.

`UNSUPPORTED` on a property or the optional generic crypto extension is useful
diagnostic output, not a claim that all DRM is broken. MIME support results are
independent (the `video/avc` overload may be rejected even if MP4 requests work).
The per-scheme `summary` describes session/key-request success for Widevine,
and key loading plus MediaCrypto and any supported decrypt for ClearKey; inspect
individual rows for MIME/property failures. Neither summary proves playback,
license entitlement, HDCP enforcement, or Widevine L1 operation.

A final `probe/done/COMPLETE` means all diagnostics finished, even if one or both
schemes failed. Instrumentation reports `probe_exit_code=0` for completion,
`2` for a harness/file error; inspect the JSONL for DRM results. The activity
finishes and exits its process. Instrumentation exits through Android's runner.
The 90-second watchdog flushes `probe/done/FAIL` with `TIMEOUT` and terminates the
app if a plugin or network call stalls; instrumentation may then report a crash.
Connect/read timeouts are 10 seconds each and response data is capped at 1 MiB.
A missing completion row is an incomplete run. A file lock prevents concurrent
workers from corrupting the report; do not launch another run before collecting
it. A `BUSY` or runner failure is not DRM evidence.

## Primary references

- [MediaDrm API](https://developer.android.com/reference/android/media/MediaDrm)
- [CryptoInfo API](https://developer.android.com/reference/android/media/MediaCodec.CryptoInfo)
- [CryptoSession API](https://developer.android.com/reference/android/media/MediaDrm.CryptoSession)
- [Current Media3 provisioning callback](https://github.com/androidx/media/blob/release/libraries/exoplayer/src/main/java/androidx/media3/exoplayer/drm/HttpMediaDrmCallback.java)
- [W3C common-system CENC PSSH](https://www.w3.org/TR/eme-initdata-cenc/)
- [NIST SP 800-38A, F.5.1](https://nvlpubs.nist.gov/nistpubs/Legacy/SP/nistspecialpublication800-38a.pdf)
