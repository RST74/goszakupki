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
            result.putString("result", "IMPORT_OK");
            finish(Activity.RESULT_OK, result);
        } catch (Exception e) {
            result.putString("error", e.toString());
            finish(Activity.RESULT_CANCELED, result);
        }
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
        prefs.edit().putString("base", "https://localhost:18766").commit();
        startActivitySync(new Intent(getTargetContext(), CabinetActivity.class)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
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
