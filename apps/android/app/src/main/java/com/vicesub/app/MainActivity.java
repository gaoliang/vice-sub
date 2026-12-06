package com.vicesub.app;

import android.Manifest;
import android.app.Activity;
import android.content.pm.PackageManager;
import android.content.res.ColorStateList;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.media.AudioFormat;
import android.media.AudioRecord;
import android.media.MediaRecorder;
import android.os.Bundle;
import android.view.Gravity;
import android.view.View;
import android.widget.AdapterView;
import android.widget.ArrayAdapter;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.Spinner;
import android.widget.TextView;

import com.chaquo.python.PyObject;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;

import org.json.JSONObject;

import java.io.File;
import java.util.Arrays;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public final class MainActivity extends Activity {
    private static final int MIC_REQUEST = 10;
    private static final int RATE = 16000;
    private static final int INK = 0xff171628;
    private static final int PANEL = 0xff242038;
    private static final int MINT = 0xff96f5dd;
    private static final int MUTED = 0xffd6c4e4;
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private volatile boolean listening;
    private boolean busy, installed, fullscreen;
    private TextView status, station, primary, secondary;
    private Button download, capture, full;
    private LinearLayout controls;
    private Spinner language;
    private String database;
    private JSONObject current = new JSONObject();

    @Override protected void onCreate(Bundle bundle) {
        super.onCreate(bundle);
        getWindow().addFlags(android.view.WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        buildView();
        operation(R.string.preparing, () -> {
            var radio = python().getModule("portable_radio");
            database = radio.callAttr("radio_path", getFilesDir().getAbsolutePath()).toString();
            installed = new File(database).isFile();
        });
    }

    private void buildView() {
        var shell = new LinearLayout(this);
        shell.setOrientation(LinearLayout.VERTICAL);
        shell.setBackgroundColor(INK);
        shell.setPadding(dp(20), dp(16), dp(20), dp(16));
        shell.setOnApplyWindowInsetsListener((view, insets) -> {
            view.setPadding(dp(20) + insets.getSystemWindowInsetLeft(),
                            dp(12) + insets.getSystemWindowInsetTop(),
                            dp(20) + insets.getSystemWindowInsetRight(),
                            dp(12) + insets.getSystemWindowInsetBottom());
            return insets;
        });
        setContentView(shell);
        var header = new LinearLayout(this);
        header.setGravity(Gravity.CENTER_VERTICAL);
        var name = label(24, Color.WHITE, true);
        name.setText(R.string.app_name);
        header.addView(name, new LinearLayout.LayoutParams(0, -2, 1));
        full = button(R.string.fullscreen);
        full.setOnClickListener(view -> toggleFullscreen());
        header.addView(full);
        shell.addView(header);
        status = label(14, MUTED, false);
        status.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        shell.addView(status);
        station = label(16, MINT, true);
        station.setPadding(0, dp(8), 0, dp(8));
        shell.addView(station);

        var stage = new ScrollView(this);
        stage.setFillViewport(true);
        var panel = new GradientDrawable();
        panel.setColor(PANEL);
        panel.setCornerRadius(dp(17));
        stage.setBackground(panel);
        var lines = new LinearLayout(this);
        lines.setGravity(Gravity.CENTER);
        lines.setOrientation(LinearLayout.VERTICAL);
        lines.setPadding(dp(16), dp(16), dp(16), dp(16));
        primary = label(29, Color.WHITE, true);
        secondary = label(18, MUTED, false);
        primary.setGravity(Gravity.CENTER);
        secondary.setGravity(Gravity.CENTER);
        lines.addView(primary, new LinearLayout.LayoutParams(-1, -2));
        lines.addView(secondary, new LinearLayout.LayoutParams(-1, -2));
        stage.addView(lines);
        shell.addView(stage, new LinearLayout.LayoutParams(-1, 0, 1));
        controls = new LinearLayout(this);
        controls.setOrientation(LinearLayout.VERTICAL);
        controls.setPadding(0, dp(8), 0, 0);
        language = new Spinner(this);
        var choices = new ArrayAdapter<>(this, android.R.layout.simple_spinner_item,
                                         new String[] {"中文", "中文 + English", "English"});
        choices.setDropDownViewResource(android.R.layout.simple_spinner_dropdown_item);
        language.setAdapter(choices);
        language.setSelection(getPreferences(MODE_PRIVATE).getInt("captions", 1));
        language.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener() {
            @Override public void onItemSelected(AdapterView<?> view, View child, int position, long id) {
                getPreferences(MODE_PRIVATE).edit().putInt("captions", position).apply();
                show(current);
            }
            @Override public void onNothingSelected(AdapterView<?> view) {}
        });
        controls.addView(language);
        download = button(R.string.download);
        download.setOnClickListener(view -> operation(R.string.downloading, () -> {
            database = python().getModule("portable_radio")
                               .callAttr("install_radio", getFilesDir().getAbsolutePath()).toString();
            installed = new File(database).isFile();
        }));
        controls.addView(download, new LinearLayout.LayoutParams(-1, -2));
        capture = button(R.string.start);
        capture.setOnClickListener(view -> toggleCapture());
        controls.addView(capture, new LinearLayout.LayoutParams(-1, -2));
        shell.addView(controls);
    }

    private void toggleFullscreen() {
        fullscreen = !fullscreen;
        getWindow().getDecorView().setSystemUiVisibility(fullscreen
            ? View.SYSTEM_UI_FLAG_FULLSCREEN | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
                | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY : 0);
        controls.setVisibility(fullscreen ? View.GONE : View.VISIBLE);
        full.setText(fullscreen ? R.string.exit_fullscreen : R.string.fullscreen);
    }

    private void toggleCapture() {
        if (listening) {
            listening = false;
        } else if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[] {Manifest.permission.RECORD_AUDIO}, MIC_REQUEST);
        } else {
            startCapture();
        }
    }

    @Override public void onRequestPermissionsResult(int code, String[] permissions, int[] grants) {
        super.onRequestPermissionsResult(code, permissions, grants);
        if (code == MIC_REQUEST) {
            if (grants.length > 0 && grants[0] == PackageManager.PERMISSION_GRANTED) startCapture();
            else status.setText(R.string.no_permission);
        }
    }

    private void startCapture() {
        if (busy || !installed) return;
        listening = true;
        operation(R.string.preparing, this::record);
    }

    private void record() throws Exception {
        PyObject session = python().getModule("portable_radio").callAttr("RadioSession", database, RATE);
        AudioRecord microphone = null;
        try {
            var samples = new short[1024];
            int buffer = Math.max(RATE * 4, AudioRecord.getMinBufferSize(RATE,
                AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT));
            microphone = new AudioRecord(MediaRecorder.AudioSource.MIC, RATE,
                    AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT, buffer);
            if (microphone.getState() != AudioRecord.STATE_INITIALIZED) throw new IllegalStateException("AudioRecord");
            if (!listening) return;
            microphone.startRecording();
            runOnUiThread(() -> status.setText(R.string.listening));
            while (listening) {
                int count = microphone.read(samples, 0, samples.length);
                if (count < 0) throw new IllegalStateException("AudioRecord " + count);
                if (count == 0) continue;
                short[] pcm = count == samples.length ? samples : Arrays.copyOf(samples, count);
                var snapshot = new JSONObject(session.callAttr("pcm16", (Object) pcm).toString());
                runOnUiThread(() -> {
                    if (listening && !isDestroyed()) show(snapshot);
                });
            }
        } finally {
            if (microphone != null) microphone.release();
            session.callAttr("close");
        }
    }

    private void operation(int description, Action action) {
        busy = true;
        status.setText(description);
        buttons();
        worker.execute(() -> {
            String error = null;
            try {
                action.run();
            } catch (Exception problem) {
                error = getString(R.string.failed) + " " + problem.getMessage();
            }
            final String message = error;
            runOnUiThread(() -> {
                if (isDestroyed()) return;
                busy = false;
                listening = false;
                buttons();
                show(new JSONObject());
                if (message != null) status.setText(message);
                else status.setText(installed ? R.string.ready : R.string.install_first);
            });
        });
    }

    private void buttons() {
        download.setVisibility(installed ? View.GONE : View.VISIBLE);
        download.setEnabled(!busy);
        capture.setEnabled(installed && (!busy || listening));
        capture.setText(listening ? R.string.stop : R.string.start);
    }

    private void show(JSONObject value) {
        current = value;
        station.setText(value.optString("title"));
        String en = value.optString("source_text"), zh = value.optString("translated_text");
        int mode = language.getSelectedItemPosition();
        primary.setText(mode == 2 ? en : mode == 0 || !zh.isEmpty() ? zh : en);
        secondary.setText(mode == 1 && !zh.isEmpty() && !zh.equals(en) ? en : "");
    }

    private Python python() {
        synchronized (Python.class) {
            if (!Python.isStarted()) Python.start(new AndroidPlatform(getApplicationContext()));
        }
        return Python.getInstance();
    }

    private TextView label(int size, int color, boolean bold) {
        var label = new TextView(this);
        label.setTextSize(size);
        label.setTextColor(color);
        if (bold) label.setTypeface(Typeface.DEFAULT_BOLD);
        return label;
    }

    private Button button(int title) {
        var button = new Button(this);
        button.setText(title);
        button.setAllCaps(false);
        button.setTextColor(INK);
        button.setBackgroundTintList(ColorStateList.valueOf(MINT));
        return button;
    }

    private int dp(int size) {
        return Math.round(size * getResources().getDisplayMetrics().density);
    }

    @Override protected void onStop() {
        listening = false;
        super.onStop();
    }

    @Override protected void onDestroy() {
        listening = false;
        worker.shutdown();
        super.onDestroy();
    }

    private interface Action { void run() throws Exception; }
}
