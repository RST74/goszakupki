package by.monitor.cabinet;

import org.json.JSONObject;
import java.io.IOException;

final class Pairing {
    final String base, token, pin;

    Pairing(String contents) throws Exception {
        if (contents == null || contents.length() > 4096) throw new IOException("Invalid QR");
        JSONObject data = new JSONObject(contents);
        if (!"goszakupki-pair-v1".equals(data.get("format"))) throw new IOException("Invalid format");
        base = (String) data.get("url");
        token = (String) data.get("token");
        pin = (String) data.get("sha256");
        MobileSync.endpoint(base);
        if (!token.matches("[A-Za-z0-9_-]{32,}") || !pin.matches("[0-9a-fA-F]{64}"))
            throw new IOException("Invalid credentials");
    }
}
