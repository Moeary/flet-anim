package dev.fletanim.wallpaper;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.WallpaperManager;
import android.content.ActivityNotFoundException;
import android.content.ComponentName;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.view.SurfaceHolder;
import android.view.SurfaceView;
import android.widget.SeekBar;
import android.widget.TextView;
import android.widget.Toast;
import java.io.IOException;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;

public final class MainActivity extends Activity implements SurfaceHolder.Callback {
    private static final int PICK = 42;
    private Playback player;
    private SurfaceView preview;
    private SeekBar zoom;
    private SeekBar offset;
    private TextView current;
    private String lastName;
    private boolean resumed;
    private int width;
    private int height;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        setContentView(R.layout.activity);
        findViewById(R.id.root).setOnApplyWindowInsetsListener((view, insets) -> {
            view.setPadding(insets.getSystemWindowInsetLeft(), insets.getSystemWindowInsetTop(),
                    insets.getSystemWindowInsetRight(), insets.getSystemWindowInsetBottom());
            return insets;
        });
        current = findViewById(R.id.current);
        player = new Playback(this, this::ready);
        preview = findViewById(R.id.preview);
        preview.getHolder().addCallback(this);
        zoom = findViewById(R.id.zoom);
        offset = findViewById(R.id.offset);
        zoom.setProgress(player.zoom());
        offset.setProgress(player.offset());
        displayLayout();
        SeekBar.OnSeekBarChangeListener changes = new SeekBar.OnSeekBarChangeListener() {
            @Override public void onProgressChanged(SeekBar bar, int value, boolean user) {
                displayLayout();
                player.layout(zoom.getProgress(), offset.getProgress());
            }
            @Override public void onStartTrackingTouch(SeekBar bar) {}
            @Override public void onStopTrackingTouch(SeekBar bar) {}
        };
        zoom.setOnSeekBarChangeListener(changes);
        offset.setOnSeekBarChangeListener(changes);
        findViewById(R.id.apply).setOnClickListener(view -> apply());
        findViewById(R.id.notices).setOnClickListener(view -> notices());
        findViewById(R.id.reset).setOnClickListener(view -> {
            zoom.setProgress(74);
            offset.setProgress(50);
            select(null);
        });
        findViewById(R.id.choose).setOnClickListener(view -> {
            Intent pick = new Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE)
                    .setType("*/*").putExtra(Intent.EXTRA_MIME_TYPES, new String[] {
                            "application/zip", "application/x-zip-compressed", "application/octet-stream"});
            try {
                startActivityForResult(pick, PICK);
            } catch (ActivityNotFoundException error) {
                Toast.makeText(this, R.string.missing_picker, Toast.LENGTH_LONG).show();
            }
        });
    }

    private void displayLayout() {
        TextView percent = findViewById(R.id.percent);
        TextView vertical = findViewById(R.id.vertical);
        percent.setText(zoom.getProgress() + "%");
        vertical.setText(Integer.toString(offset.getProgress() - 50));
    }

    private void select(Uri uri) {
        current.setText(R.string.loading);
        findViewById(R.id.apply).setEnabled(false);
        player.select(uri);
    }

    private void ready(String label, String error) {
        if (label != null) lastName = label;
        current.setText(lastName == null ? getString(R.string.invalid) : lastName);
        findViewById(R.id.apply).setEnabled(lastName != null);
        if (error != null) Toast.makeText(this, getString(R.string.invalid) + "\n" + error,
                Toast.LENGTH_LONG).show();
    }

    private void apply() {
        Intent preview = new Intent(WallpaperManager.ACTION_CHANGE_LIVE_WALLPAPER)
                .putExtra(WallpaperManager.EXTRA_LIVE_WALLPAPER_COMPONENT,
                        new ComponentName(this, LiveWallpaper.class));
        try {
            startActivity(preview);
        } catch (ActivityNotFoundException unavailable) {
            try {
                startActivity(new Intent(WallpaperManager.ACTION_LIVE_WALLPAPER_CHOOSER));
            } catch (ActivityNotFoundException missing) {
                Toast.makeText(this, R.string.unavailable, Toast.LENGTH_LONG).show();
            }
        }
    }

    private void notices() {
        try (InputStreamReader input = new InputStreamReader(getAssets().open("licenses.txt"),
                StandardCharsets.UTF_8)) {
            char[] buffer = new char[4096];
            StringBuilder text = new StringBuilder();
            int count;
            while ((count = input.read(buffer)) > 0) text.append(buffer, 0, count);
            new AlertDialog.Builder(this).setTitle(R.string.notices).setMessage(text)
                    .setPositiveButton(android.R.string.ok, null).show();
        } catch (IOException error) {
            Toast.makeText(this, error.getMessage(), Toast.LENGTH_LONG).show();
        }
    }

    @Override
    protected void onActivityResult(int request, int result, Intent data) {
        super.onActivityResult(request, result, data);
        if (request == PICK && result == RESULT_OK && data != null && data.getData() != null)
            select(data.getData());
    }

    @Override protected void onResume() {
        super.onResume();
        resumed = true;
        if (width > 0) player.show(preview.getHolder().getSurface(), width, height);
    }

    @Override protected void onPause() {
        resumed = false;
        player.hide(false);
        super.onPause();
    }

    @Override protected void onDestroy() {
        player.destroy();
        super.onDestroy();
    }

    @Override public void surfaceCreated(SurfaceHolder holder) {}

    @Override public void surfaceChanged(SurfaceHolder holder, int format, int w, int h) {
        width = w;
        height = h;
        if (resumed) player.show(holder.getSurface(), w, h);
    }

    @Override public void surfaceDestroyed(SurfaceHolder holder) {
        width = height = 0;
        player.hide(true);
    }
}
