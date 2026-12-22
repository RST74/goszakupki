package by.monitor.cabinet;

import android.app.job.*;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.*;
import android.util.AtomicFile;
import java.io.*;
import java.net.*;
import java.util.concurrent.*;
import javax.net.ssl.*;
import java.security.MessageDigest;
import java.security.cert.CertificateException;
import java.security.cert.X509Certificate;

final class MobileSync {
    static final ExecutorService IO = Executors.newSingleThreadExecutor();
    static final int JOB = 8766;
    static SharedPreferences settings(Context c) {
        return c.getSharedPreferences("sync", Context.MODE_PRIVATE);
    }

    static URL endpoint(String base) throws Exception {
        URI uri = new URI(base);
        if (!"https".equalsIgnoreCase(uri.getScheme()) || uri.getHost() == null ||
                uri.getUserInfo() != null || uri.getQuery() != null || uri.getFragment() != null ||
                !(uri.getPath().isEmpty() || "/".equals(uri.getPath())))
            throw new IOException("Введите HTTPS-адрес сервера без пути");
        return uri.resolve("/v1/history").toURL();
    }

    static void schedule(Context c) {
        JobInfo job = new JobInfo.Builder(JOB, new ComponentName(c, SyncJob.class))
            .setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY)
            .setPeriodic(TimeUnit.HOURS.toMillis(1)).setPersisted(true).build();
        c.getSystemService(JobScheduler.class).schedule(job);
    }

    static Snapshot download(Context c) throws Exception {
        SharedPreferences prefs = settings(c);
        String base = prefs.getString("base", "");
        String token = prefs.getString("token", "");
        String pin = prefs.getString("pin", "");
        HttpsURLConnection conn = (HttpsURLConnection) endpoint(base).openConnection();
        try {
            if (!pin.isEmpty()) conn.setSSLSocketFactory(pinnedFactory(pin));
            conn.setInstanceFollowRedirects(false);
            conn.setConnectTimeout(10000);
            conn.setReadTimeout(15000);
            conn.setUseCaches(false);
            conn.setRequestProperty("Authorization", "Bearer " + token);
            int code = conn.getResponseCode();
            if (code != 200) throw new IOException("HTTP " + code);
            try (InputStream input = conn.getInputStream()) {
                Snapshot snapshot = new Snapshot(input);
                if (!base.equals(prefs.getString("base", "")) || !token.equals(prefs.getString("token", "")) ||
                        !pin.equals(prefs.getString("pin", "")))
                    throw new IOException("Настройки изменились");
                AtomicFile file = new AtomicFile(new File(c.getFilesDir(), "history.json"));
                int changed = changedCount(file, snapshot);
                snapshot.save(file);
                if (changed > 0) notifyChanges(c, changed);
                return snapshot;
            }
        } finally { conn.disconnect(); }
    }

    static int changedCount(AtomicFile file, Snapshot next) {
        if (next.demo) return 0;
        try (InputStream input = file.openRead()) {
            Snapshot old = new Snapshot(input);
            if (old.demo) return 0;
            int count = 0;
            for (String number : next.history.keySet()) {
                if (!old.history.containsKey(number)) continue;
                java.util.List<String[]> before = old.history.get(number);
                java.util.List<String[]> after = next.history.get(number);
                if (after.size() > before.size() &&
                        java.util.Arrays.equals(before.get(0), after.get(after.size() - before.size()))) {
                    count++;
                }
            }
            return count;
        } catch (IOException | org.json.JSONException | java.time.DateTimeException ignored) {
            // First download or unreadable cache. Save a fresh baseline.
            return 0;
        }
    }

    private static void notifyChanges(Context c, int count) {
        NotificationManager manager = c.getSystemService(NotificationManager.class);
        if (!manager.areNotificationsEnabled()) return;
        String channel = "changes";
        manager.createNotificationChannel(new NotificationChannel(channel, "Изменения статусов",
                NotificationManager.IMPORTANCE_DEFAULT));
        PendingIntent open = PendingIntent.getActivity(c, 0,
                new Intent(c, CabinetActivity.class).addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP),
                PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
        Notification alert = new Notification.Builder(c, channel)
                .setSmallIcon(android.R.drawable.ic_dialog_info)
                .setContentTitle("Изменились статусы закупок")
                .setContentText("Закупок с изменениями: " + count + ". Откройте кабинет.")
                .setVisibility(Notification.VISIBILITY_PRIVATE)
                .setContentIntent(open).setAutoCancel(true).build();
        try { manager.notify(JOB, alert); }
        catch (SecurityException ignored) { /* Permission revoked during sync. */ }
    }

    private static SSLSocketFactory pinnedFactory(String pin) throws Exception {
        if (!pin.matches("[0-9A-Fa-f]{64}")) throw new CertificateException("Invalid fingerprint");
        byte[] expected = new byte[32];
        for (int i = 0; i < expected.length; i++)
            expected[i] = (byte) Integer.parseInt(pin.substring(2*i, 2*i+2), 16);
        X509TrustManager trust = new X509TrustManager() {
            public X509Certificate[] getAcceptedIssuers() { return new X509Certificate[0]; }
            public void checkClientTrusted(X509Certificate[] chain, String auth) throws CertificateException {
                throw new CertificateException("Client certificates unsupported");
            }
            public void checkServerTrusted(X509Certificate[] chain, String auth) throws CertificateException {
                if (chain == null || chain.length == 0) throw new CertificateException("Missing certificate");
                chain[0].checkValidity();
                try {
                    if (!MessageDigest.isEqual(expected, MessageDigest.getInstance("SHA-256").digest(chain[0].getEncoded())))
                        throw new CertificateException("Certificate fingerprint mismatch");
                } catch (java.security.NoSuchAlgorithmException e) { throw new CertificateException(e); }
            }
        };
        SSLContext tls = SSLContext.getInstance("TLS");
        tls.init(null, new TrustManager[]{trust}, null);
        return tls.getSocketFactory();
    }
}
