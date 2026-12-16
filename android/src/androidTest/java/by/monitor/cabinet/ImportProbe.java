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
        // Only this test process trusts the ephemeral CI certificate.
        java.security.KeyStore store = java.security.KeyStore.getInstance(java.security.KeyStore.getDefaultType());
        store.load(null);
        try (java.io.InputStream in = getContext().getAssets().open("pilot.crt")) {
            store.setCertificateEntry("pilot", java.security.cert.CertificateFactory
                    .getInstance("X.509").generateCertificate(in));
        }
        javax.net.ssl.TrustManagerFactory trust = javax.net.ssl.TrustManagerFactory.getInstance(
                javax.net.ssl.TrustManagerFactory.getDefaultAlgorithm());
        trust.init(store);
        javax.net.ssl.SSLContext tls = javax.net.ssl.SSLContext.getInstance("TLS");
        tls.init(null, trust.getTrustManagers(), null);
        javax.net.ssl.HttpsURLConnection.setDefaultSSLSocketFactory(tls.getSocketFactory());
        MobileSync.settings(getTargetContext()).edit().putString("base", "https://localhost:18766")
                .putString("token", "offline-pilot-test-key-only-for-emulator").commit();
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
