package by.monitor.cabinet;

import android.app.job.*;
import android.content.*;
import android.util.AtomicFile;
import java.io.*;
import java.net.*;
import java.util.concurrent.*;
import javax.net.ssl.HttpsURLConnection;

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
        HttpsURLConnection conn = (HttpsURLConnection) endpoint(base).openConnection();
        try {
            conn.setInstanceFollowRedirects(false);
            conn.setConnectTimeout(10000);
            conn.setReadTimeout(15000);
            conn.setUseCaches(false);
            conn.setRequestProperty("Authorization", "Bearer " + token);
            int code = conn.getResponseCode();
            if (code != 200) throw new IOException("HTTP " + code);
            try (InputStream input = conn.getInputStream()) {
                Snapshot snapshot = new Snapshot(input);
                if (!base.equals(prefs.getString("base", "")) || !token.equals(prefs.getString("token", "")))
                    throw new IOException("Настройки изменились");
                snapshot.save(new AtomicFile(new File(c.getFilesDir(), "history.json")));
                return snapshot;
            }
        } finally { conn.disconnect(); }
    }
}
