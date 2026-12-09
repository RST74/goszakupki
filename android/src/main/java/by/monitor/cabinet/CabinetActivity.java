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
import org.json.*;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.*;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public class CabinetActivity extends Activity {
    private static final int PICK = 1;
    private static final int LIMIT = 4 * 1024 * 1024;
    private static final ExecutorService IO = Executors.newSingleThreadExecutor();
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
        load(null);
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
        if (request == PICK && result == RESULT_OK && data != null && data.getData() != null) {
            load(data.getData());
        }
    }

    private void load(Uri uri) {
        pick.setEnabled(false);
        IO.execute(() -> {
            try (InputStream input = uri == null ? saved.openRead() : getContentResolver().openInputStream(uri)) {
                if (input == null) throw new IOException();
                ByteArrayOutputStream bytes = new ByteArrayOutputStream();
                byte[] buffer = new byte[8192];
                int count;
                while ((count = input.read(buffer)) != -1) {
                    if (bytes.size() + count > LIMIT) throw new IOException();
                    bytes.write(buffer, 0, count);
                }
                byte[] raw = bytes.toByteArray();
                JSONObject snapshot = new JSONObject(new String(raw, StandardCharsets.UTF_8));
                if (!"goszakupki-history-v1".equals(snapshot.getString("format"))) throw new IOException();
                String caption = (snapshot.getBoolean("demo") ? "Демонстрационный снимок" : "Снимок")
                    + " от " + java.time.OffsetDateTime.parse(snapshot.getString("exported"))
                    .format(java.time.format.DateTimeFormatter.ofPattern("dd.MM.yyyy HH:mm XXX"));
                JSONArray rows = snapshot.getJSONArray("history");
                Map<String, List<String[]>> next = new LinkedHashMap<>();
                for (int i = 0; i < rows.length(); i++) {
                    JSONArray row = rows.getJSONArray(i);
                    if (row.length() != 3) throw new IOException();
                    for (int j = 0; j < 3; j++) {
                        if (!(row.get(j) instanceof String) || row.getString(j).trim().isEmpty())
                            throw new IOException();
                    }
                    next.computeIfAbsent(row.getString(0), k -> new ArrayList<>())
                        .add(new String[]{row.getString(1), row.getString(2)});
                }
                if (next.isEmpty()) throw new IOException();
                if (uri != null) {
                    FileOutputStream out = saved.startWrite();
                    try { out.write(raw); saved.finishWrite(out); }
                    catch (IOException e) { saved.failWrite(out); throw e; }
                }
                runOnUiThread(() -> {
                    if (isDestroyed()) return;
                    history.clear();
                    history.putAll(next);
                    summary.setText(caption);
                    refresh();
                });
            } catch (Exception e) {
                if (!(uri == null && e instanceof FileNotFoundException))
                    runOnUiThread(() -> Toast.makeText(this, "Не удалось открыть снимок. Проверьте формат и размер файла (до 4 МиБ).", Toast.LENGTH_LONG).show());
            } finally {
                runOnUiThread(() -> pick.setEnabled(true));
            }
        });
    }
}
