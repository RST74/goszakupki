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

    private static final int BLUE = 0xff414fd4, NAVY = 0xff19243e, MUTED = 0xff586987;
    private static final String ALL = "Все статусы";
    private final Map<String, Map<String, String>> details = new HashMap<>();
    private Spinner filter;
    private TextView counter;
    private Button update;

    private int dp(int value) {
        return Math.round(value * getResources().getDisplayMetrics().density);
    }

    private android.graphics.drawable.GradientDrawable surface(int color) {
        android.graphics.drawable.GradientDrawable bg = new android.graphics.drawable.GradientDrawable();
        bg.setColor(color);
        bg.setCornerRadius(dp(14));
        return bg;
    }

    private TextView label(String text, int size, int color) {
        TextView view = new TextView(this);
        view.setText(text);
        view.setTextSize(size);
        view.setTextColor(color);
        return view;
    }

    private Button action(String title, boolean primary) {
        Button b = new Button(this);
        b.setAllCaps(false);
        b.setText(title);
        b.setTextSize(14);
        b.setTextColor(primary ? 0xffffffff : BLUE);
        b.setBackground(surface(primary ? BLUE : 0xffffffff));
        b.setPadding(dp(6), dp(6), dp(6), dp(6));
        return b;
    }

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        saved = new AtomicFile(new File(getFilesDir(), "history.json"));
        getWindow().setStatusBarColor(BLUE);
        LinearLayout layout = new LinearLayout(this);
        layout.setOrientation(LinearLayout.VERTICAL);
        layout.setBackgroundColor(0xfff3f5fc);
        layout.setPadding(dp(14), dp(12), dp(14), 0);
        layout.setFocusableInTouchMode(true);
        TextView title = label("Мои закупки", 26, NAVY);
        title.setTypeface(null, android.graphics.Typeface.BOLD);
        layout.addView(title);
        summary = label("Подключите сервер ПК или откройте файл снимка.", 13, MUTED);
        summary.setPadding(0, dp(3), 0, dp(10));
        layout.addView(summary);

        LinearLayout actions = new LinearLayout(this);
        Button settings = action("Сервер обновлений", true);
        settings.setOnClickListener(v -> configure());
        actions.addView(settings, new LinearLayout.LayoutParams(0, -2, 1.5f));
        update = action("Обновить", false);
        update.setOnClickListener(v -> {
            if (MobileSync.settings(this).getString("base", "").isEmpty()) configure();
            else sync();
        });
        LinearLayout.LayoutParams right = new LinearLayout.LayoutParams(0, -2, 1);
        right.leftMargin = dp(8);
        actions.addView(update, right);
        layout.addView(actions);
        search = new EditText(this);
        search.setSingleLine();
        search.setTextSize(15);
        search.setHint("Поиск по номеру, ГИАС, предмету");
        search.setTextColor(NAVY);
        search.setHintTextColor(MUTED);
        search.setPadding(dp(14), 0, dp(14), 0);
        search.setBackground(surface(0xffffffff));
        search.setImeOptions(android.view.inputmethod.EditorInfo.IME_ACTION_DONE);
        LinearLayout.LayoutParams bar = new LinearLayout.LayoutParams(-1, dp(48));
        bar.topMargin = dp(10);
        layout.addView(search, bar);
        LinearLayout tools = new LinearLayout(this);
        tools.setGravity(android.view.Gravity.CENTER_VERTICAL);
        filter = new Spinner(this);
        tools.addView(filter, new LinearLayout.LayoutParams(0, dp(48), 1));
        counter = label("", 13, MUTED);
        tools.addView(counter);
        layout.addView(tools);
        ListView list = new ListView(this);
        list.setDivider(new android.graphics.drawable.ColorDrawable(0x00000000));
        list.setDividerHeight(dp(9));
        adapter = new ArrayAdapter<String>(this, android.R.layout.simple_list_item_1, visible) {
            @Override public android.view.View getView(int pos, android.view.View recycled, android.view.ViewGroup parent) {
                return card(getItem(pos));
            }
        };
        list.setAdapter(adapter);
        list.setOnItemClickListener((parent, view, index, id) -> detail(visible.get(index)));
        layout.addView(list, new LinearLayout.LayoutParams(-1, 0, 1));
        TextView empty = label("", 15, MUTED);
        empty.setGravity(android.view.Gravity.CENTER);
        layout.addView(empty, new LinearLayout.LayoutParams(-1, 0, 1));
        list.setEmptyView(empty);
        pick = action("Открыть файл снимка", false);
        pick.setOnClickListener(v -> {
            Intent intent = new Intent(Intent.ACTION_OPEN_DOCUMENT);
            intent.addCategory(Intent.CATEGORY_OPENABLE);
            intent.setType("*/*");
            startActivityForResult(intent, PICK);
        });
        layout.addView(pick);
        setContentView(layout);
        filter.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener() {
            public void onItemSelected(AdapterView<?> parent, android.view.View v, int pos, long id) { refresh(); }
            public void onNothingSelected(AdapterView<?> parent) {}
        });
        search.addTextChangedListener(new TextWatcher() {
            public void beforeTextChanged(CharSequence s, int start, int count, int after) {}
            public void onTextChanged(CharSequence s, int start, int before, int count) { refresh(); }
            public void afterTextChanged(Editable s) {}
        });
        emptyView = empty;
        rebuildFilters();
    }

    private TextView emptyView;

    private void rebuildFilters() {
        Object current = filter.getSelectedItem();
        Set<String> statuses = new LinkedHashSet<>();
        statuses.add(ALL);
        for (List<String[]> rows : history.values()) statuses.add(rows.get(0)[0]);
        List<String> options = new ArrayList<>(statuses);
        ArrayAdapter<String> menu = new ArrayAdapter<>(this, android.R.layout.simple_spinner_item, options);
        menu.setDropDownViewResource(android.R.layout.simple_spinner_dropdown_item);
        filter.setAdapter(menu);
        filter.setSelection(Math.max(0, options.indexOf(current)));
        refresh();
    }

    private void refresh() {
        visible.clear();
        Object status = filter.getSelectedItem();
        String query = search.getText().toString().trim().toLowerCase(Locale.ROOT);
        for (String number : history.keySet()) {
            if (status != null && !ALL.equals(status) && !status.equals(history.get(number).get(0)[0])) continue;
            String fields = String.join(" ", details.getOrDefault(number, Collections.emptyMap()).values());
            if ((number + " " + fields).toLowerCase(Locale.ROOT).contains(query)) visible.add(number);
        }
        counter.setText(visible.size() + " из " + history.size());
        emptyView.setText(history.isEmpty() ? "Здесь появятся закупки с рабочего ПК" : "Нет совпадений. Проверьте поиск и статус.");
        adapter.notifyDataSetChanged();
    }

    private LinearLayout card(String number) {
        Map<String, String> fields = details.getOrDefault(number, Collections.emptyMap());
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(dp(15), dp(12), dp(15), dp(12));
        box.setBackground(surface(0xffffffff));
        TextView heading = label(fields.getOrDefault("subject", number), 16, NAVY);
        heading.setTypeface(null, android.graphics.Typeface.BOLD);
        heading.setMaxLines(2);
        heading.setEllipsize(android.text.TextUtils.TruncateAt.END);
        box.addView(heading);
        if (fields.containsKey("subject")) box.addView(label(number, 13, MUTED));
        String status = history.get(number).get(0)[0];
        int ink = status.startsWith("Подача предложений") ? 0xff087760 :
                status.startsWith("Подача документов") ? 0xff6843ba :
                status.startsWith("Отмен") ? 0xffb23854 : BLUE;
        TextView badge = label(status, 13, ink);
        badge.setPadding(dp(10), dp(4), dp(10), dp(4));
        badge.setBackground(surface((ink & 0x00ffffff) | 0x16000000));
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(-2, -2);
        params.topMargin = dp(7);
        box.addView(badge, params);
        if (fields.containsKey("deadline") || fields.containsKey("price")) {
            TextView terms = label("Приём до " + fields.getOrDefault("deadline", "—") +
                    "   ·   " + fields.getOrDefault("price", "—"), 13, MUTED);
            terms.setPadding(0, dp(7), 0, 0);
            box.addView(terms);
        }
        return box;
    }


    private void detail(String number) {
        StringBuilder text = new StringBuilder();
        Map<String, String> fields = details.getOrDefault(number, Collections.emptyMap());
        String[][] labels = {{"subject","Предмет"}, {"customer","Организация"}, {"external","Регистрация"},
                {"procedure","Процедура"}, {"deadline","Приём до"}, {"price","Стоимость"}};
        for (String[] pair : labels) {
            if (fields.containsKey(pair[0]))
                text.append(pair[1]).append(": ").append(fields.get(pair[0])).append("\n");
        }
        text.append("\nИстория статусов\n\n");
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
            details.clear();
            details.putAll(data.details);
            summary.setText(data.caption);
            rebuildFilters();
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
            options.addExtra(com.google.zxing.DecodeHintType.TRY_HARDER.name(), true);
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
            if (android.os.Build.VERSION.SDK_INT >= 33 &&
                    checkSelfPermission(android.Manifest.permission.POST_NOTIFICATIONS)
                            != android.content.pm.PackageManager.PERMISSION_GRANTED) {
                requestPermissions(new String[]{android.Manifest.permission.POST_NOTIFICATIONS}, 3);
            }
            sync();
        });
    }

    private void sync() {
        if (syncing || MobileSync.settings(this).getString("base", "").isEmpty()) return;
        syncing = true;
        update.setEnabled(false);
        update.setText("Загрузка…");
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
            } finally { runOnUiThread(() -> {
                syncing = false;
                update.setText("Обновить");
                update.setEnabled(true);
            }); }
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
