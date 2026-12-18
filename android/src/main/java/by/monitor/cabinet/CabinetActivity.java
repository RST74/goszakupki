package by.monitor.cabinet;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.text.Editable;
import android.text.TextWatcher;
import android.util.AtomicFile;
import android.widget.*;
import com.journeyapps.barcodescanner.ScanOptions;
import com.google.zxing.client.android.Intents;

import java.io.*;

import java.util.*;



public class CabinetActivity extends Activity {
    private static final int PICK = 1;
    private static final int SCAN = 2;
    private boolean syncing;
    private final android.os.Handler timer = new android.os.Handler(android.os.Looper.getMainLooper());
    private final Map<String, List<String[]>> history = new LinkedHashMap<>();
    private final List<String> visible = new ArrayList<>();
    private AtomicFile saved;
    private EditText search;
    private TextView summary;
    private Button pick;
    private ArrayAdapter<String> adapter;

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        saved = new AtomicFile(new File(getFilesDir(), "history.json"));
        LinearLayout layout = new LinearLayout(this);
        layout.setOrientation(LinearLayout.VERTICAL);
        int pad = Math.round(16 * getResources().getDisplayMetrics().density);
        layout.setPadding(pad, pad, pad, pad);
        TextView title = new TextView(this);
        title.setTextSize(26);
        title.setText("Мои закупки");
        layout.addView(title);
        summary = new TextView(this);
        summary.setText("Откройте файл mobile.json, подготовленный на ПК.");
        layout.addView(summary);
        pick = new Button(this);
        pick.setText("Открыть файл снимка");
        pick.setOnClickListener(v -> {
            Intent intent = new Intent(Intent.ACTION_OPEN_DOCUMENT);
            intent.addCategory(Intent.CATEGORY_OPENABLE);
            intent.setType("*/*");
            startActivityForResult(intent, PICK);
        });
        layout.addView(pick);
        Button settings = new Button(this);
        settings.setText("Сервер обновлений");
        settings.setOnClickListener(v -> configure());
        layout.addView(settings);
        search = new EditText(this);
        search.setSingleLine();
        search.setHint("Поиск по номеру");
        layout.addView(search);
        ListView list = new ListView(this);
        adapter = new ArrayAdapter<>(this, android.R.layout.simple_list_item_1);
        list.setAdapter(adapter);
        list.setOnItemClickListener((parent, view, index, id) -> detail(visible.get(index)));
        layout.addView(list);
        setContentView(layout);
        search.addTextChangedListener(new TextWatcher() {
            public void beforeTextChanged(CharSequence s, int start, int count, int after) {}
            public void onTextChanged(CharSequence s, int start, int before, int count) { refresh(); }
            public void afterTextChanged(Editable s) {}
        });
    }

    private void refresh() {
        adapter.clear();
        visible.clear();
        String query = search.getText().toString().trim().toLowerCase(Locale.ROOT);
        for (String number : history.keySet()) {
            if (number.toLowerCase(Locale.ROOT).contains(query)) {
                visible.add(number);
                adapter.add(number + "\n" + history.get(number).get(0)[0]);
            }
        }
    }

    private void detail(String number) {
        StringBuilder text = new StringBuilder();
        for (String[] row : history.get(number)) {
            text.append(row[1]).append(" по Минску\n").append(row[0]).append("\n\n");
        }
        Uri url = Uri.parse("https://goszakupki.by/tenders/posted").buildUpon()
            .appendQueryParameter("TendersSearch[num]", number).build();
        new AlertDialog.Builder(this).setTitle(number).setMessage(text.toString().trim())
            .setPositiveButton("Закрыть", null)
            .setNeutralButton("На площадку", (d, w) -> {
                Intent intent = new Intent(Intent.ACTION_VIEW, url);
                try { startActivity(intent); }
                catch (android.content.ActivityNotFoundException e) {
                    Toast.makeText(this, "Браузер недоступен", Toast.LENGTH_SHORT).show();
                }
            }).show();
    }

    @Override protected void onActivityResult(int request, int result, Intent data) {
        super.onActivityResult(request, result, data);
        if (request == SCAN && result == RESULT_OK) {
            try {
                Pairing pairing = new Pairing(data == null ? null : data.getStringExtra(Intents.Scan.RESULT));
                configure(pairing);
            } catch (Exception e) {
                Toast.makeText(this, "Нужен QR-код подключения с рабочего ПК", Toast.LENGTH_LONG).show();
            }
        }
        if (request == PICK && result == RESULT_OK && data != null && data.getData() != null) {
            load(data.getData());
        }
    }

    private void load(Uri uri) {
        pick.setEnabled(false);
        MobileSync.IO.execute(() -> {
            try (InputStream input = uri == null ? saved.openRead() : getContentResolver().openInputStream(uri)) {
                Snapshot data = new Snapshot(input);
                if (uri != null) data.save(saved);
                display(data);
            } catch (Exception e) {
                if (!(uri == null && e instanceof FileNotFoundException))
                    runOnUiThread(() -> Toast.makeText(this, "Не удалось открыть снимок", Toast.LENGTH_LONG).show());
            } finally { runOnUiThread(() -> pick.setEnabled(true)); }
        });
    }

    private void display(Snapshot data) {
        runOnUiThread(() -> {
            if (isDestroyed()) return;
            history.clear();
            history.putAll(data.history);
            summary.setText(data.caption);
            refresh();
        });
    }

    private void configure() {
        configure(null);
    }

    private void configure(Pairing pairing) {
        android.content.SharedPreferences prefs = MobileSync.settings(this);
        LinearLayout form = new LinearLayout(this);
        form.setOrientation(LinearLayout.VERTICAL);
        Button scan = new Button(this);
        scan.setText("Сканировать QR-код");
        form.addView(scan);
        EditText url = new EditText(this);
        url.setSingleLine();
        url.setHint("https://server.example:8766");
        url.setText(pairing == null ? prefs.getString("base", "") : pairing.base);
        EditText token = new EditText(this);
        token.setSingleLine();
        token.setInputType(129);
        token.setHint("Ключ доступа");
        token.setText(pairing == null ? prefs.getString("token", "") : pairing.token);
        form.addView(url);
        form.addView(token);
        EditText fingerprint = new EditText(this);
        fingerprint.setSingleLine();
        fingerprint.setHint("SHA-256 с рабочего ПК (если указан)");
        fingerprint.setText(pairing == null ? prefs.getString("pin", "") : pairing.pin);
        form.addView(fingerprint);
        AlertDialog dialog = new AlertDialog.Builder(this).setTitle("Сервер обновлений")
            .setView(form).setNegativeButton("Отмена", null).setPositiveButton("Сохранить", null)
            .setNeutralButton("Отключить", (d,w) -> {
                prefs.edit().clear().apply();
                getSystemService(android.app.job.JobScheduler.class).cancel(MobileSync.JOB);
            }).create();
        dialog.show();
        scan.setOnClickListener(v -> {
            dialog.dismiss();
            ScanOptions options = new ScanOptions();
            options.setDesiredBarcodeFormats(ScanOptions.QR_CODE);
            options.setPrompt("Наведите камеру на QR-код рабочего ПК");
            options.setBeepEnabled(false);
            startActivityForResult(options.createScanIntent(this), SCAN);
        });
        dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v -> {
            String address = url.getText().toString().trim();
            String key = token.getText().toString().trim();
            try { MobileSync.endpoint(address); }
            catch (Exception e) { url.setError("Введите HTTPS-адрес без пути"); return; }
            if (!key.matches("[A-Za-z0-9_-]{32,}")) { token.setError("Проверьте ключ сервера"); return; }
            String pin = fingerprint.getText().toString().trim().replace(":", "");
            if (!pin.isEmpty() && !pin.matches("[A-Fa-f0-9]{64}")) {
                fingerprint.setError("Введите 64 шестнадцатеричные цифры SHA-256");
                return;
            }
            prefs.edit().putString("base", address).putString("token", key).putString("pin", pin).apply();
            MobileSync.schedule(this);
            dialog.dismiss();
            sync();
        });
    }

    private void sync() {
        if (syncing || MobileSync.settings(this).getString("base", "").isEmpty()) return;
        syncing = true;
        MobileSync.IO.execute(() -> {
            try { display(MobileSync.download(this)); }
            catch (Exception e) {
                runOnUiThread(() -> {
                    if (!isDestroyed()) {
                        String msg = e.getMessage();
                        Toast.makeText(this, msg != null && msg.matches("HTTP [0-9]{3}") ?
                            "Сервер: " + msg : "Обновление недоступно. Проверьте сеть и сервер.", Toast.LENGTH_LONG).show();
                    }
                });
            } finally { runOnUiThread(() -> syncing = false); }
        });
    }

    private final Runnable tick = new Runnable() {
        public void run() { sync(); timer.postDelayed(this, 5 * 60 * 1000L); }
    };

    @Override protected void onResume() {
        super.onResume();
        load(null);
        tick.run();
    }

    @Override protected void onPause() {
        timer.removeCallbacks(tick);
        super.onPause();
    }
}
