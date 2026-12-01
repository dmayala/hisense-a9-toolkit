package org.a9.drmprobe;

import java.net.URI;
import java.net.URISyntaxException;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Small, host-testable privacy and destination policy. */
final class Policy {
    private static final Pattern VERSION = Pattern.compile("^([0-9]{1,5}(?:\\.[0-9]{1,5}){1,4})(?:$|[^0-9.].*)");

    static String propertyValue(String name, String raw) {
        // Description/vendor/algorithms are read but their arbitrary strings never emitted.
        // systemId is deliberately omitted, rather than persisting a stable fingerprint.
        if ("securityLevel".equals(name))
            return "L1".equals(raw) || "L2".equals(raw) || "L3".equals(raw) ? raw : "omitted";
        if ("version".equals(name) || "oemCryptoApiVersion".equals(name)) {
            if (raw == null) return "omitted";
            if ("oemCryptoApiVersion".equals(name) && raw.matches("[0-9]{1,3}")) return raw;
            Matcher m = VERSION.matcher(raw);
            return m.matches() ? m.group(1) : "omitted";
        }
        return "omitted";
    }

    static boolean allowedProvisionUrl(String value) {
        try {
            URI uri = new URI(value);
            String host = uri.getHost();
            return "https".equalsIgnoreCase(uri.getScheme())
                    && ("www.googleapis.com".equalsIgnoreCase(host)
                        || "content.googleapis.com".equalsIgnoreCase(host))
                    && (uri.getPort() == -1 || uri.getPort() == 443)
                    && uri.getRawUserInfo() == null && uri.getRawFragment() == null
                    && "/certificateprovisioning/v1/devicecertificates/create".equals(uri.getRawPath());
        } catch (URISyntaxException | NullPointerException e) {
            return false;
        }
    }
    private Policy() {}
}
