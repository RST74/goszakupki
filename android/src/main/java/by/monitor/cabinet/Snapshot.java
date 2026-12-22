package by.monitor.cabinet;

import android.util.AtomicFile;
import org.json.*;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.time.OffsetDateTime;
import java.time.format.DateTimeFormatter;
import java.util.*;

final class Snapshot {
    final Map<String, List<String[]>> history = new LinkedHashMap<>();
    final String caption;
    final boolean demo;
    final Map<String, Map<String, String>> details = new HashMap<>();
    private final byte[] raw;

    Snapshot(InputStream input) throws IOException, JSONException {
        if (input == null) throw new IOException("Missing snapshot");
        ByteArrayOutputStream data = new ByteArrayOutputStream();
        byte[] buffer = new byte[8192];
        int count;
        while ((count = input.read(buffer)) != -1) {
            if (data.size() + count > 4 * 1024 * 1024) throw new IOException("Snapshot too large");
            data.write(buffer, 0, count);
        }
        raw = data.toByteArray();
        JSONObject obj = new JSONObject(new String(raw, StandardCharsets.UTF_8));
        if (!"goszakupki-history-v1".equals(obj.getString("format"))) throw new IOException("Unknown format");
        demo = obj.getBoolean("demo");
        caption = (demo ? "Демонстрационный снимок" : "Снимок") + " от "
                + OffsetDateTime.parse(obj.getString("exported"))
                    .format(DateTimeFormatter.ofPattern("dd.MM.yyyy HH:mm XXX"));
        JSONArray rows = obj.getJSONArray("history");
        for (int i = 0; i < rows.length(); i++) {
            JSONArray row = rows.getJSONArray(i);
            if (row.length() != 3) throw new IOException("Invalid history");
            for (int j = 0; j < 3; j++)
                if (!(row.get(j) instanceof String) || row.getString(j).trim().isEmpty())
                    throw new IOException("Missing field");
            history.computeIfAbsent(row.getString(0), k -> new ArrayList<>())
                    .add(new String[]{row.getString(1), row.getString(2)});
        }
        if (history.isEmpty()) throw new IOException("Empty history");
        if (obj.has("details")) {
            JSONObject cards = obj.getJSONObject("details");
            for (String number : history.keySet()) {
                if (!cards.has(number)) continue;
                JSONObject card = cards.getJSONObject(number);
                Map<String, String> fields = new LinkedHashMap<>();
                for (String key : Arrays.asList("subject", "customer", "external", "procedure", "deadline", "price")) {
                    if (!card.has(key)) continue;
                    if (!(card.get(key) instanceof String)) throw new IOException("Invalid tender field");
                    if (!card.getString(key).trim().isEmpty()) fields.put(key, card.getString(key));
                }
                details.put(number, fields);
            }
        }
    }

    void save(AtomicFile file) throws IOException {
        FileOutputStream out = file.startWrite();
        try { out.write(raw); file.finishWrite(out); }
        catch (IOException e) { file.failWrite(out); throw e; }
    }
}
