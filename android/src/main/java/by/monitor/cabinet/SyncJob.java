package by.monitor.cabinet;

import android.app.job.*;
import java.util.concurrent.Future;

public class SyncJob extends JobService {
    private Future<?> task;
    @Override public boolean onStartJob(JobParameters params) {
        task = MobileSync.IO.submit(() -> {
            boolean retry = false;
            try { MobileSync.download(this); }
            catch (Exception e) { retry = true; }
            if (!Thread.currentThread().isInterrupted()) jobFinished(params, retry);
        });
        return true;
    }
    @Override public boolean onStopJob(JobParameters params) {
        if (task != null) task.cancel(true);
        return true;
    }
}
