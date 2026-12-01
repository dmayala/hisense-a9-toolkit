package org.a9.drmprobe;

import android.app.Instrumentation;
import android.os.Bundle;

public final class ProbeInstrumentation extends Instrumentation {
    @Override public void onCreate(Bundle arguments) {
        super.onCreate(arguments);
        start();
    }

    @Override public void onStart() {
        int code = DrmProbe.run(getTargetContext());
        Bundle result = new Bundle();
        result.putString("result", code == 0 ? "COMPLETE" : "ERROR");
        result.putInt("probe_exit_code", code);
        result.putString("results_file", "files/results.jsonl");
        // Completion means the probe finished; per-scheme rows carry DRM outcomes.
        finish(code == 0 ? android.app.Activity.RESULT_OK : android.app.Activity.RESULT_CANCELED,
                result);
    }
}
