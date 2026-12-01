package org.a9.readerfixture;

import android.app.Activity;
import android.app.KeyguardManager;
import android.media.AudioManager;
import android.os.Bundle;
import android.os.PowerManager;
import android.view.KeyEvent;
import android.widget.TextView;
import java.io.FileOutputStream;
import java.nio.charset.StandardCharsets;

/** No permissions, wake flags, media, services or locks; only fixed numeric key evidence. */
public final class KeyCapture extends Activity {
    private void record(String line, boolean append) {
        try (FileOutputStream out = openFileOutput("events.txt", append ? MODE_APPEND : MODE_PRIVATE)) {
            out.write((line + "\n").getBytes(StandardCharsets.UTF_8));
        } catch (java.io.IOException error) {
            throw new IllegalStateException("key evidence unavailable", error);
        }
    }

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        String token = getIntent().getStringExtra("token");
        if (token == null || !token.matches("[0-9a-f]{24}")) { finish(); return; }
        boolean locked = getSystemService(KeyguardManager.class).isKeyguardLocked();
        boolean awake = getSystemService(PowerManager.class).isInteractive();
        record("ready=" + token + " locked=" + (locked ? 1 : 0) + " awake=" + (awake ? 1 : 0), false);
        TextView text = new TextView(this);
        text.setText("Silent key capture\nVolume Down only; no media or wake lock.");
        setContentView(text);
    }

    @Override public void onWindowFocusChanged(boolean focused) {
        super.onWindowFocusChanged(focused);
        record("focus=" + (focused ? 1 : 0), true);
    }

    @Override public boolean dispatchKeyEvent(KeyEvent event) {
        int key = event.getKeyCode();
        if (key == KeyEvent.KEYCODE_PAGE_UP || key == KeyEvent.KEYCODE_PAGE_DOWN
                || key == KeyEvent.KEYCODE_VOLUME_UP || key == KeyEvent.KEYCODE_VOLUME_DOWN) {
            record("key=" + key + " action=" + event.getAction() + " repeat=" + event.getRepeatCount()
                    + " canceled=" + (event.isCanceled() ? 1 : 0), true);
            // Exercise normal Down volume handling with flags=0: no UI/sound.
            // Up is always consumed, including an unexpected physical press.
            if (key == KeyEvent.KEYCODE_VOLUME_DOWN && event.getAction() == KeyEvent.ACTION_DOWN
                    && !event.isCanceled()) {
                getSystemService(AudioManager.class).adjustVolume(AudioManager.ADJUST_LOWER, 0);
            }
            return true;
        }
        return super.dispatchKeyEvent(event);
    }
}
