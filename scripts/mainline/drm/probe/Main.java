package org.a9.drmprobe;

import android.app.Activity;
import android.os.Bundle;

/** A translucent activity keeps this bounded worker foreground; no media or UI. */
public final class Main extends Activity {
    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        final android.content.Context context = getApplicationContext();
        new Thread(() -> {
            final int result = DrmProbe.run(context);
            runOnUiThread(() -> {
                finishAndRemoveTask();
                System.exit(result);
            });
        }, "A9DRM-worker").start();
    }
}
