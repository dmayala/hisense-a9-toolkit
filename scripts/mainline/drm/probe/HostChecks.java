package org.a9.drmprobe;

import java.nio.ByteBuffer;
import java.util.Arrays;
import javax.crypto.Cipher;
import javax.crypto.spec.IvParameterSpec;
import javax.crypto.spec.SecretKeySpec;

/** Host checks of public fixtures and privacy policy, never Android DRM claims. */
public final class HostChecks {
    private static void check(boolean value) {
        if (!value) throw new AssertionError("host check failed");
    }
    public static void main(String[] args) throws Exception {
        for (String name : new String[]{"vendor", "description", "algorithms", "systemId",
                "deviceUniqueId", "certificate", "serial", "maxNumberOfSessions"}) {
            check("omitted".equals(Policy.propertyValue(name, "private-sentinel")));
        }
        check("L3".equals(Policy.propertyValue("securityLevel", "L3")));
        check("omitted".equals(Policy.propertyValue("securityLevel", "L3 private-sentinel")));
        check("18.0.0".equals(Policy.propertyValue("version", "18.0.0@private-sentinel")));
        check("omitted".equals(Policy.propertyValue("version", "private-sentinel")));
        check("omitted".equals(Policy.propertyValue("version", null)));
        check("16".equals(Policy.propertyValue("oemCryptoApiVersion", "16")));
        System.out.println("PASS property privacy and version normalization");

        String base = "https://www.googleapis.com/certificateprovisioning/v1/devicecertificates/create";
        check(Policy.allowedProvisionUrl(base + "?key=public-test"));
        check(Policy.allowedProvisionUrl(base.replace("www.", "content.") + "?x=y"));
        for (String url : new String[]{base.replace("https:", "http:"),
                base.replace("www.googleapis.com", "www.googleapis.com.evil.example"),
                base.replace("www.googleapis.com", "evil.example@www.googleapis.com"),
                base + "#fragment", base.replace(".com/", ".com:8443/"),
                base.replace("/create", "/other"), "https://evil.example", null}) {
            check(!Policy.allowedProvisionUrl(url));
        }
        System.out.println("PASS provisioning destination policy");

        ByteBuffer b = ByteBuffer.wrap(Fixtures.widevinePssh());
        check(b.getInt() == 50 && b.getInt() == 0x70737368 && b.getInt() == 0);
        check(b.getLong() == Fixtures.WIDEVINE.getMostSignificantBits());
        check(b.getLong() == Fixtures.WIDEVINE.getLeastSignificantBits());
        check(b.getInt() == 18 && b.get() == 0x12 && b.get() == 0x10);
        byte[] kid = new byte[16]; b.get(kid);
        check(Arrays.equals(kid, Fixtures.KID) && !b.hasRemaining());
        System.out.println("PASS Widevine PSSH size, UUID and protobuf KID");

        b = ByteBuffer.wrap(Fixtures.clearKeyPssh());
        check(b.getInt() == 52 && b.getInt() == 0x70737368 && b.getInt() == 0x01000000);
        check(b.getLong() == Fixtures.COMMON.getMostSignificantBits());
        check(b.getLong() == Fixtures.COMMON.getLeastSignificantBits());
        check(b.getInt() == 1); b.get(kid);
        check(Arrays.equals(kid, Fixtures.KID) && b.getInt() == 0 && !b.hasRemaining());
        System.out.println("PASS ClearKey common-system v1 PSSH");

        Cipher cipher = Cipher.getInstance("AES/CTR/NoPadding");
        cipher.init(Cipher.DECRYPT_MODE, new SecretKeySpec(Fixtures.KEY, "AES"), new IvParameterSpec(Fixtures.IV));
        check(Arrays.equals(cipher.doFinal(Fixtures.CIPHER), Fixtures.PLAIN));
        System.out.println("PASS NIST AES-CTR fixture (host JCE only, no DRM claim)");
    }
}
