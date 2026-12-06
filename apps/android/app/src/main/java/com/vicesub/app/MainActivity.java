package com.vicesub.app;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.content.res.ColorStateList;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.media.AudioFormat;
import android.media.AudioManager;
import android.media.AudioRecord;
import android.media.MediaRecorder;
import android.net.Uri;
import android.os.Bundle;
import android.text.format.Formatter;
import android.view.Gravity;
import android.view.View;
import android.widget.AdapterView;
import android.widget.ArrayAdapter;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.Spinner;
import android.widget.Switch;
import android.widget.TextView;

import com.chaquo.python.PyObject;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.HashSet;
import java.util.Locale;
import java.util.Set;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public final class MainActivity extends Activity {
    private static final int MIC_REQUEST = 10;
    private static final int RATE = 16000;
    private static final String ENABLED_LIBRARIES = "enabled_resources";
    private static final String PROJECT = "https://github.com/gaoliang/vice-sub";
    private static final String AUTHOR_HOME = "https://gaoliang.me";
    private static final String AUTHOR_GITHUB = "https://github.com/gaoliang";
    private static final int INK = 0xff171628;
    private static final int PANEL = 0xff242038;
    private static final int MINT = 0xff96f5dd;
    private static final int MUTED = 0xffd6c4e4;
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private volatile boolean listening;
    private boolean busy, fullscreen;
    private TextView status, station, primary, secondary;
    private Button resourceButton, capture, full;
    private LinearLayout controls;
    private Spinner language;
    private JSONArray libraries = new JSONArray();
    private JSONObject current = new JSONObject();

    @Override protected void onCreate(Bundle bundle) {
        super.onCreate(bundle);
        getWindow().addFlags(android.view.WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        buildView();
        operation(R.string.preparing, () -> refreshLibraries(null));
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
        var about = new Button(this);
        about.setText(R.string.about);
        about.setAllCaps(false);
        about.setOnClickListener(view -> showAbout());
        header.addView(about);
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
        resourceButton = button(R.string.resources);
        resourceButton.setOnClickListener(view -> showResources());
        controls.addView(resourceButton, new LinearLayout.LayoutParams(-1, -2));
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
        var selected = enabledLibraries();
        if (busy || selected.isEmpty()) return;
        listening = true;
        String selection = new JSONArray(selected).toString();
        operation(R.string.preparing, () -> record(selection));
    }

    private void record(String selection) throws Exception {
        PyObject session = python().getModule("vicesub_resources").callAttr("ResourceSession",
            getFilesDir().getAbsolutePath(), selection, RATE, Locale.getDefault().getLanguage());
        AudioRecord microphone = null;
        try {
            var samples = new short[1024];
            if (!listening) return;
            microphone = openMicrophone();
            microphone.startRecording();
            if (microphone.getRecordingState() != AudioRecord.RECORDSTATE_RECORDING) {
                throw new IllegalStateException(getString(R.string.microphone_unavailable));
            }
            JSONArray unavailable = new JSONArray(session.callAttr("unavailable").toString());
            StringBuilder names = new StringBuilder();
            for (int index = 0; index < unavailable.length(); index++) {
                if (index > 0) names.append(", ");
                names.append(getString(libraryTitle(unavailable.getString(index))));
            }
            runOnUiThread(() -> {
                if (unavailable.length() == 0) status.setText(R.string.listening);
                else status.setText(getString(R.string.libraries_unavailable, names.toString()));
            });
            while (listening) {
                int count = microphone.read(samples, 0, samples.length);
                if (count < 0) throw new IllegalStateException("AudioRecord " + count);
                if (count == 0) continue;
                short[] pcm = count == samples.length ? samples : Arrays.copyOf(samples, count);
                String result = session.callAttr("pcm16", (Object) pcm).toString();
                if (result.isEmpty()) continue;
                var snapshot = new JSONObject(result);
                runOnUiThread(() -> {
                    if (listening && !isDestroyed()) show(snapshot);
                });
            }
        } finally {
            if (microphone != null) microphone.release();
            session.callAttr("close");
        }
    }

    private AudioRecord openMicrophone() {
        var manager = getSystemService(AudioManager.class);
        boolean raw = manager != null && "true".equalsIgnoreCase(
            manager.getProperty(AudioManager.PROPERTY_SUPPORT_AUDIO_SOURCE_UNPROCESSED));
        int[] sources = raw
            ? new int[] {MediaRecorder.AudioSource.UNPROCESSED, MediaRecorder.AudioSource.VOICE_RECOGNITION,
                         MediaRecorder.AudioSource.MIC}
            : new int[] {MediaRecorder.AudioSource.VOICE_RECOGNITION, MediaRecorder.AudioSource.MIC};
        int minimum = AudioRecord.getMinBufferSize(RATE, AudioFormat.CHANNEL_IN_MONO,
                                                   AudioFormat.ENCODING_PCM_16BIT);
        if (minimum > 0) {
            for (int source : sources) {
                AudioRecord recorder;
                try {
                    recorder = new AudioRecord(source, RATE, AudioFormat.CHANNEL_IN_MONO,
                                               AudioFormat.ENCODING_PCM_16BIT, Math.max(RATE * 4, minimum));
                } catch (IllegalArgumentException unsupported) {
                    continue;
                }
                if (recorder.getState() == AudioRecord.STATE_INITIALIZED) return recorder;
                recorder.release();
            }
        }
        throw new IllegalStateException(getString(R.string.microphone_unavailable));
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
                else status.setText(readyMessage());
            });
        });
    }

    private void buttons() {
        resourceButton.setEnabled(!busy);
        capture.setEnabled(!enabledLibraries().isEmpty() && (!busy || listening));
        capture.setText(listening ? R.string.stop : R.string.start);
    }

    private void show(JSONObject value) {
        current = value;
        JSONObject song = value.optJSONObject("now_playing");
        String title = value.optString("title");
        if (song != null && (title.isEmpty() || "music".equals(value.optString("source_kind")))) {
            String artist = song.optString("artist");
            title = song.optString("title") + (artist.isEmpty() ? "" : " · " + artist);
        }
        station.setText(title);
        String en = value.optString("source_text"), zh = value.optString("translated_text");
        int mode = language.getSelectedItemPosition();
        primary.setText(mode == 2 ? en : mode == 0 || !zh.isEmpty() ? zh : en);
        secondary.setText(mode == 1 && !zh.isEmpty() && !zh.equals(en) ? en : "");
    }

    private int libraryTitle(String id) {
        return switch (id) {
            case "radio" -> R.string.library_radio;
            case "music" -> R.string.library_music;
            case "npc" -> R.string.library_npc;
            case "police", "police_unified" -> R.string.library_police;
            default -> R.string.resources;
        };
    }

    private Set<String> enabledLibraries() {
        var stored = getPreferences(MODE_PRIVATE).getStringSet(ENABLED_LIBRARIES, null);
        Set<String> active = new HashSet<>();
        for (int index = 0; index < libraries.length(); index++) {
            JSONObject row = libraries.optJSONObject(index);
            String id = row.optString("id");
            if (row.optBoolean("supported") && row.optBoolean("installed")
                && (stored == null || stored.contains(id))) active.add(id);
        }
        return active;
    }

    private int readyMessage() {
        if (!enabledLibraries().isEmpty()) return R.string.ready;
        for (int index = 0; index < libraries.length(); index++) {
            JSONObject row = libraries.optJSONObject(index);
            if (row.optBoolean("supported") && row.optBoolean("installed")) return R.string.enable_first;
        }
        return R.string.install_first;
    }

    private void refreshLibraries(Set<String> selection) throws org.json.JSONException {
        var workerModule = python().getModule("vicesub_resources");
        JSONArray updated = new JSONArray(workerModule.callAttr("catalog", getFilesDir().getAbsolutePath()).toString());
        runOnUiThread(() -> {
            if (isDestroyed()) return;
            libraries = updated;
            if (selection != null) {
                getPreferences(MODE_PRIVATE).edit().putStringSet(ENABLED_LIBRARIES, selection).apply();
            }
        });
    }

    private void showResources() {
        var body = dialogBody();
        var container = new ScrollView(this);
        container.addView(body);
        var dialog = new AlertDialog.Builder(this).setTitle(R.string.resources).setView(container)
            .setPositiveButton(android.R.string.ok, null).create();
        Set<String> enabled = enabledLibraries();
        for (int index = 0; index < libraries.length(); index++) {
            JSONObject item = libraries.optJSONObject(index);
            String id = item.optString("id");
            String title = getString(libraryTitle(id));
            var row = new LinearLayout(this);
            row.setGravity(Gravity.CENTER_VERTICAL);
            row.setPadding(0, dp(7), 0, dp(7));
            var labels = new LinearLayout(this);
            labels.setOrientation(LinearLayout.VERTICAL);
            var name = label(16, Color.WHITE, true);
            name.setText(title);
            labels.addView(name);
            var detail = label(13, MUTED, false);
            boolean supported = item.optBoolean("supported"), installed = item.optBoolean("installed");
            if (!supported) detail.setText(R.string.library_unavailable);
            else if (installed) detail.setText(R.string.library_installed);
            else detail.setText(Formatter.formatShortFileSize(this, item.optLong("bytes")));
            labels.addView(detail);
            row.addView(labels, new LinearLayout.LayoutParams(0, -2, 1));
            if (supported && installed) {
                var toggle = new Switch(this);
                toggle.setChecked(enabled.contains(id));
                toggle.setContentDescription(getString(R.string.library_enable, title));
                toggle.setOnCheckedChangeListener((view, checked) -> {
                    if (checked) enabled.add(id);
                    else enabled.remove(id);
                    getPreferences(MODE_PRIVATE).edit().putStringSet(ENABLED_LIBRARIES, new HashSet<>(enabled)).apply();
                    buttons();
                    status.setText(readyMessage());
                });
                row.addView(toggle);
            } else if (supported) {
                var install = button(R.string.download);
                install.setContentDescription(getString(R.string.library_download, title));
                install.setOnClickListener(view -> {
                    dialog.dismiss();
                    var selection = new HashSet<>(enabled);
                    selection.add(id);
                    operation(R.string.downloading, () -> {
                        python().getModule("vicesub_resources").callAttr("download", getFilesDir().getAbsolutePath(),
                            id, Locale.getDefault().getLanguage());
                        refreshLibraries(selection);
                    });
                });
                row.addView(install);
            }
            body.addView(row, new LinearLayout.LayoutParams(-1, -2));
        }
        dialog.show();
    }

    private LinearLayout dialogBody() {
        var body = new LinearLayout(this);
        body.setOrientation(LinearLayout.VERTICAL);
        body.setPadding(dp(24), dp(6), dp(24), dp(12));
        return body;
    }

    private void showAbout() {
        var body = dialogBody();
        try {
            var packageInfo = getPackageManager().getPackageInfo(getPackageName(), 0);
            var version = label(14, MUTED, false);
            version.setText(getString(R.string.about_version, packageInfo.versionName, packageInfo.versionCode));
            body.addView(version);
        } catch (PackageManager.NameNotFoundException ignored) {
            // The links and notices remain accessible if version lookup fails.
        }
        addLink(body, R.string.about_project, PROJECT);
        addLink(body, R.string.about_home, AUTHOR_HOME);
        addLink(body, R.string.about_github, AUTHOR_GITHUB);
        var copyright = label(14, MUTED, false);
        copyright.setText(R.string.about_copyright);
        copyright.setPadding(0, dp(10), 0, dp(8));
        body.addView(copyright);
        addLink(body, R.string.about_radio_source, "https://github.com/liusihang/GTAVI-Radio-ZH");
        addLink(body, R.string.about_other_source, "https://github.com/liusihang/Veyra-LocalizationPlus");
        var container = new ScrollView(this);
        container.addView(body);
        new AlertDialog.Builder(this).setTitle(R.string.about).setView(container)
            .setNeutralButton(R.string.about_license, (dialog, which) -> showLicense())
            .setPositiveButton(android.R.string.ok, null).show();
    }

    private void addLink(LinearLayout body, int title, String url) {
        var link = new Button(this);
        link.setText(title);
        link.setAllCaps(false);
        link.setOnClickListener(view -> {
            try {
                startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url)));
            } catch (ActivityNotFoundException error) {
                var address = label(14, Color.WHITE, false);
                address.setText(url);
                address.setTextIsSelectable(true);
                var content = dialogBody();
                content.addView(address);
                new AlertDialog.Builder(this).setTitle(title).setView(content)
                    .setPositiveButton(android.R.string.ok, null).show();
            }
        });
        body.addView(link, new LinearLayout.LayoutParams(-1, -2));
    }

    private void showLicense() {
        var text = label(13, Color.WHITE, false);
        text.setTextIsSelectable(true);
        try (var stream = new BufferedReader(new InputStreamReader(
                getAssets().open("LICENSE-GPL-3.0.txt"), StandardCharsets.UTF_8))) {
            var contents = new StringBuilder();
            for (String line; (line = stream.readLine()) != null; ) contents.append(line).append('\n');
            text.setText(contents);
        } catch (IOException error) {
            text.setText(R.string.about_license_error);
        }
        var content = dialogBody();
        content.addView(text);
        var container = new ScrollView(this);
        container.addView(content);
        new AlertDialog.Builder(this).setTitle(R.string.about_license).setView(container)
            .setPositiveButton(android.R.string.ok, null).show();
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
