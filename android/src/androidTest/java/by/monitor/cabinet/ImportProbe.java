package by.monitor.cabinet;

import android.app.Activity;
import android.app.Instrumentation;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import java.io.File;

/** Provides a deterministic picker result to the installed app on the CI emulator. */
public class ImportProbe extends Instrumentation {
    @Override public void onCreate(Bundle arguments) {
        super.onCreate(arguments);
        start();
    }

    @Override public void onStart() {
        Bundle result = new Bundle();
        try {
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
}
