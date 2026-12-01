package org.a9.drmprobe;

import java.nio.ByteBuffer;
import java.util.UUID;

/** Public synthetic test data only; no device-derived inputs or media. */
final class Fixtures {
    static final UUID WIDEVINE = UUID.fromString("edef8ba9-79d6-4ace-a3c8-27dcd51d21ed");
    static final UUID CLEARKEY = UUID.fromString("e2719d58-a985-b3c9-781a-b030af78d30e");
    static final UUID COMMON = UUID.fromString("1077efec-c0b2-4d02-ace3-3c1e52e2fb4b");
    static final byte[] KID = hex("000102030405060708090a0b0c0d0e0f");
    // NIST SP 800-38A F.5.1 AES-128 CTR, first block.
    static final byte[] KEY = hex("2b7e151628aed2a6abf7158809cf4f3c");
    static final byte[] IV = hex("f0f1f2f3f4f5f6f7f8f9fafbfcfdfeff");
    static final byte[] PLAIN = hex("6bc1bee22e409f96e93d7e117393172a");
    static final byte[] CIPHER = hex("874d6191b620e3261bef6864990db6ce");

    static byte[] widevinePssh() {
        // v0 Widevine PSSH: protobuf WidevinePsshData.key_id (field 2).
        byte[] data = new byte[18];
        data[0] = 0x12; data[1] = 0x10;
        System.arraycopy(KID, 0, data, 2, 16);
        ByteBuffer b = header(32 + data.length, 0, WIDEVINE);
        b.putInt(data.length).put(data);
        return b.array();
    }

    static byte[] clearKeyPssh() {
        // CENC common-system v1 PSSH: one KID, empty data, per W3C cenc initdata.
        ByteBuffer b = header(52, 0x01000000, COMMON);
        b.putInt(1).put(KID).putInt(0);
        return b.array();
    }

    private static ByteBuffer header(int size, int version, UUID uuid) {
        return ByteBuffer.allocate(size).putInt(size).putInt(0x70737368).putInt(version)
                .putLong(uuid.getMostSignificantBits()).putLong(uuid.getLeastSignificantBits());
    }

    static byte[] hex(String text) {
        byte[] b = new byte[text.length() / 2];
        for (int i = 0; i < b.length; i++)
            b[i] = (byte) Integer.parseInt(text.substring(i * 2, i * 2 + 2), 16);
        return b;
    }
    private Fixtures() {}
}
