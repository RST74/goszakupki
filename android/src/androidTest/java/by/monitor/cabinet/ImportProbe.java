package by.monitor.cabinet;

import android.app.Activity;
import android.app.Instrumentation;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import java.io.File;

/** Provides a deterministic picker result to the installed app on the CI emulator. */
public class ImportProbe extends Instrumentation {
    private Bundle options;
    @Override public void onCreate(Bundle arguments) {
        super.onCreate(arguments);
        options = arguments;
        start();
    }

    @Override public void onStart() {
        Bundle result = new Bundle();
        try {
            if (options.containsKey("expectStatus")) {
                verifyAutoSync(options.getString("expectStatus"));
                result.putString("result", "SYNC_OK");
                finish(Activity.RESULT_OK, result);
                return;
            }
            Intent open = new Intent(getTargetContext(), CabinetActivity.class)
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            CabinetActivity activity = (CabinetActivity) startActivitySync(open);
            File source = new File(getTargetContext().getCacheDir(), "mobile.json");
            try (java.io.InputStream in = getContext().getAssets().open("mobile.json");
                 java.io.OutputStream out = new java.io.FileOutputStream(source)) {
                byte[] buffer = new byte[8192];
                int count;
                while ((count = in.read(buffer)) != -1) out.write(buffer, 0, count);
            }
            runOnMainSync(() -> activity.onActivityResult(1, Activity.RESULT_OK,
                    new Intent().setData(Uri.fromFile(source))));
            // The import reads asynchronously. Only finish after the atomic cache is readable.
            File cache = new File(getTargetContext().getFilesDir(), "history.json");
            long deadline = android.os.SystemClock.elapsedRealtime() + 15000;
            while (!cache.isFile() && android.os.SystemClock.elapsedRealtime() < deadline)
                android.os.SystemClock.sleep(100);
            if (!cache.isFile()) throw new IllegalStateException("Import timed out");
            verifyChanges();
            result.putString("result", "IMPORT_OK");
            finish(Activity.RESULT_OK, result);
        } catch (Exception e) {
            result.putString("error", e.toString());
            finish(Activity.RESULT_CANCELED, result);
        }
    }

    private void verifyChanges() throws Exception {
        android.util.AtomicFile baseline = new android.util.AtomicFile(
                new File(getTargetContext().getCacheDir(), "notify-test.json"));
        baseline.delete();
        org.json.JSONObject data = new org.json.JSONObject();
        data.put("format", "goszakupki-history-v1").put("demo", false)
                .put("exported", "2026-12-09T14:00:00+03:00");
        org.json.JSONArray first = new org.json.JSONArray().put("001").put("First").put("09:00");
        data.put("history", new org.json.JSONArray().put(first));
        Snapshot old = parse(data);
        if (MobileSync.changedCount(baseline, old) != 0) throw new IllegalStateException("First alert");
        old.save(baseline);
        data.put("details", new org.json.JSONObject().put("001", new org.json.JSONObject().put("price", "5 BYN")));
        if (MobileSync.changedCount(baseline, parse(data)) != 0) throw new IllegalStateException("Price alert");
        data.put("history", new org.json.JSONArray().put(
                new org.json.JSONArray().put("001").put("Updated").put("10:00")).put(first));
        Snapshot updated = parse(data);
        if (MobileSync.changedCount(baseline, updated) != 1) throw new IllegalStateException("Missing change");
        updated.save(baseline);
        if (MobileSync.changedCount(baseline, updated) != 0) throw new IllegalStateException("Duplicate alert");
        baseline.delete();
    }

    private Snapshot parse(org.json.JSONObject obj) throws Exception {
        return new Snapshot(new java.io.ByteArrayInputStream(obj.toString().getBytes("UTF-8")));
    }

    private void verifyAutoSync(String expected) throws Exception {
        java.security.cert.Certificate leaf;
        try (java.io.InputStream in = getContext().getAssets().open("pilot.crt")) {
            leaf = java.security.cert.CertificateFactory.getInstance("X.509").generateCertificate(in);
        }
        byte[] digest = java.security.MessageDigest.getInstance("SHA-256").digest(leaf.getEncoded());
        StringBuilder pin = new StringBuilder();
        for (byte value : digest) pin.append(String.format(java.util.Locale.ROOT, "%02X", value));
        android.content.SharedPreferences prefs = MobileSync.settings(getTargetContext());
        String incorrect = (pin.charAt(0) == '0' ? "1" : "0") + pin.substring(1);
        prefs.edit().putString("base", "https://localhost:18766")
                .putString("token", "offline-pilot-test-key-only-for-emulator")
                .putString("pin", incorrect).commit();
        try {
            MobileSync.download(getTargetContext());
            throw new IllegalStateException("Incorrect certificate fingerprint accepted");
        } catch (javax.net.ssl.SSLHandshakeException expectedFailure) {
            // The phone rejected the certificate before sending its credentials.
        }
        prefs.edit().putString("pin", pin.toString()).putString("base", "https://127.0.0.1:18766").commit();
        try {
            MobileSync.download(getTargetContext());
            throw new IllegalStateException("Incorrect server name accepted");
        } catch (javax.net.ssl.SSLException expectedFailure) {
            // The test certificate is valid only for localhost.
        }
        android.graphics.Bitmap image;
        try (java.io.InputStream in = getContext().getAssets().open("pair.png")) {
            image = android.graphics.BitmapFactory.decodeStream(in);
        }
        int width = image.getWidth(), height = image.getHeight();
        int[] pixels = new int[width * height];
        image.getPixels(pixels, 0, width, 0, 0, width, height);
        com.google.zxing.BinaryBitmap qr = new com.google.zxing.BinaryBitmap(
                new com.google.zxing.common.HybridBinarizer(new com.google.zxing.RGBLuminanceSource(width, height, pixels)));
        // The fixture is a lossless, axis-aligned PNG, with no camera perspective.
        com.google.zxing.qrcode.QRCodeReader reader = new com.google.zxing.qrcode.QRCodeReader();
        java.util.Map<com.google.zxing.DecodeHintType, Object> hints =
                new java.util.EnumMap<>(com.google.zxing.DecodeHintType.class);
        hints.put(com.google.zxing.DecodeHintType.TRY_HARDER, Boolean.TRUE);
        String contents;
        try {
            contents = reader.decode(qr, hints).getText();
        } catch (com.google.zxing.NotFoundException missedFinder) {
            hints.put(com.google.zxing.DecodeHintType.PURE_BARCODE, Boolean.TRUE);
            contents = reader.decode(qr, hints).getText();
        }
        Pairing pairing = new Pairing(contents);
        if (!pin.toString().equalsIgnoreCase(pairing.pin)) throw new IllegalStateException("Incorrect QR pin");
        prefs.edit().clear().commit();
        CabinetActivity activity = (CabinetActivity) startActivitySync(new Intent(getTargetContext(), CabinetActivity.class)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
        final String scanned = contents;
        runOnMainSync(() -> activity.onActivityResult(2, Activity.RESULT_OK,
                new Intent().putExtra("SCAN_RESULT", scanned).putExtra("SCAN_RESULT_FORMAT", "QR_CODE")));
        android.app.UiAutomation ui = getUiAutomation();
        android.accessibilityservice.AccessibilityServiceInfo info = ui.getServiceInfo();
        info.flags |= android.accessibilityservice.AccessibilityServiceInfo.FLAG_REPORT_VIEW_IDS;
        ui.setServiceInfo(info);
        long dialogDeadline = android.os.SystemClock.elapsedRealtime() + 5000;
        boolean clicked = false;
        while (!clicked && android.os.SystemClock.elapsedRealtime() < dialogDeadline) {
            android.view.accessibility.AccessibilityNodeInfo root = ui.getRootInActiveWindow();
            if (root != null) {
                for (android.view.accessibility.AccessibilityNodeInfo button :
                        root.findAccessibilityNodeInfosByViewId("android:id/button1"))
                    clicked = button.performAction(android.view.accessibility.AccessibilityNodeInfo.ACTION_CLICK);
            }
            android.os.SystemClock.sleep(100);
        }
        if (!clicked) throw new IllegalStateException("Pairing confirmation not available");
        File cached = new File(getTargetContext().getFilesDir(), "history.json");
        long end = android.os.SystemClock.elapsedRealtime() + 25000;
        while (android.os.SystemClock.elapsedRealtime() < end) {
            if (cached.isFile()) {
                try (java.io.InputStream in = new java.io.FileInputStream(cached)) {
                    Snapshot s = new Snapshot(in);
                    if (s.history.containsKey("PILOT-01") &&
                            expected.equals(s.history.get("PILOT-01").get(0)[0])) return;
                }
            }
            android.os.SystemClock.sleep(150);
        }
        throw new IllegalStateException("Automatic sync timed out");
    }
}
