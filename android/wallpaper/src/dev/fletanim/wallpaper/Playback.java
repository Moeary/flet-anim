package dev.fletanim.wallpaper;

import android.content.Context;
import android.net.Uri;
import android.os.Handler;
import android.os.HandlerThread;
import android.os.Looper;
import android.os.SystemClock;
import android.util.Log;
import android.view.Surface;
import java.io.File;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.StandardCopyOption;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;

/** Android may temporarily keep both the active wallpaper and a new preview alive.
 * Serialize the native runtime on one GL thread and restore the previous visible
 * surface when the system discards its preview. The launcher has its own process.
 */
final class Playback {
    interface Listener {
        void ready(String name, String error);
    }

    private static final String TAG = "FletAnim";
    private static final Handler MAIN = new Handler(Looper.getMainLooper());
    private static final Handler GL;
    private static final List<Playback> visible = new ArrayList<>();
    private static Playback active;

    static {
        HandlerThread thread = new HandlerThread("FletAnim GL");
        thread.start();
        GL = new Handler(thread.getLooper());
    }

    private final Context app;
    private final File selected;
    private final File settings;
    private final Listener listener;
    private final Runnable draw = this::tick;
    private final Runnable persist = this::saveLayout;
    private Surface surface;
    private int width;
    private int height;
    private File pending;
    private long previous;
    private EglWindow egl;
    private volatile boolean destroyed;
    private volatile int zoom = 74;
    private volatile int offset = 50;

    Playback(Context context, Listener callback) {
        app = context.getApplicationContext();
        selected = new File(app.getFilesDir(), "model.zip");
        settings = new File(app.getFilesDir(), "layout");
        listener = callback;
        loadLayout();
    }

    private void loadLayout() {
        if (!settings.isFile()) return;
        try {
            byte[] values = Files.readAllBytes(settings.toPath());
            if (values.length == 2 && values[0] >= 25 && values[0] <= 125
                    && values[1] >= 0 && values[1] <= 100) {
                zoom = values[0];
                offset = values[1];
            }
        } catch (IOException error) {
            Log.w(TAG, "Could not load layout", error);
        }
    }

    int zoom() { return zoom; }
    int offset() { return offset; }

    void layout(int scale, int vertical) {
        zoom = scale;
        offset = vertical;
        GL.removeCallbacks(persist);
        GL.postDelayed(persist, 100);
    }

    private void saveLayout() {
        File temp = new File(app.getFilesDir(), "layout.tmp");
        try {
            Files.write(temp.toPath(), new byte[] {(byte) zoom, (byte) offset});
            replace(temp, settings);
        } catch (IOException error) {
            report(null, error.getMessage());
        }
    }

    private static void replace(File from, File to) throws IOException {
        Files.move(from.toPath(), to.toPath(), StandardCopyOption.REPLACE_EXISTING,
                StandardCopyOption.ATOMIC_MOVE);
    }

    // The selected file is replaced only after the candidate produced its first GL frame.
    void select(Uri uri) {
        GL.post(() -> {
            if (destroyed) return;
            try {
                discard();
                pending = File.createTempFile("preview", ".zip", app.getFilesDir());
                ModelArchive.copy(uri == null ? app.getAssets().open("lumi.zip")
                        : app.getContentResolver().openInputStream(uri), pending);
                if (active == this) {
                    release();
                    start();
                }
            } catch (Exception error) {
                discard();
                report(null, error.getMessage());
            }
        });
    }

    private void discard() {
        if (pending != null) pending.delete();
        pending = null;
    }

    void show(Surface target, int w, int h) {
        GL.post(() -> {
            if (destroyed || !target.isValid() || w <= 0 || h <= 0) return;
            if (active == this && target == surface && width == w && height == h && egl != null)
                return;
            if (active != null) active.release();
            surface = target;
            width = w;
            height = h;
            visible.remove(this);
            visible.add(this);
            active = this;
            start();
        });
    }

    void hide(boolean surfaceDestroyed) {
        CountDownLatch done = new CountDownLatch(1);
        GL.post(() -> {
            visible.remove(this);
            if (active == this) {
                release();
                active = null;
            }
            surface = null;
            if (destroyed) discard();
            done.countDown();
            if (active == null && !visible.isEmpty()) {
                active = visible.get(visible.size() - 1);
                active.start();
            }
        });
        if (surfaceDestroyed) {
            try {
                if (!done.await(1, TimeUnit.SECONDS)) Log.w(TAG, "Surface release pending");
            } catch (InterruptedException interrupted) {
                Thread.currentThread().interrupt();
            }
        }
    }

    void destroy() {
        destroyed = true;
        hide(false);
    }

    private void start() {
        if (destroyed || surface == null || !surface.isValid()) return;
        if (listener == null) loadLayout();
        String error = null;
        // A failed import rolls back to the saved file. Missing or unusable
        // saved files fall back to the original project sample.
        List<File> candidates = new ArrayList<>();
        if (pending != null) candidates.add(pending);
        if (selected.isFile()) candidates.add(selected);
        candidates.add(null);
        for (File file : candidates) {
            try {
                egl = new EglWindow();
                egl.open(surface);
                File source = file;
                if (source == null) {
                    source = File.createTempFile("lumi", ".zip", app.getCacheDir());
                    ModelArchive.copy(app.getAssets().open("lumi.zip"), source);
                }
                String label;
                try (ModelArchive archive = new ModelArchive(source)) {
                    label = archive.load(width, height);
                } finally {
                    if (file == null) source.delete();
                }
                previous = 0;
                frame();
                if (pending != null && file == pending) {
                    replace(pending, selected);
                    pending = null;
                }
                report(label, error);
                Log.i(TAG, "Playing " + width + "x" + height);
                GL.postDelayed(draw, 42);
                return;
            } catch (Exception failure) {
                release();
                if (file != null && file == pending) discard();
                if (error == null) error = failure.getMessage();
                Log.w(TAG, "Unable to play model", failure);
            }
        }
        report(null, error);
    }

    private void tick() {
        if (destroyed || egl == null || surface == null || !surface.isValid()) return;
        long next = SystemClock.uptimeMillis() + 42;
        try {
            frame();
            GL.postAtTime(draw, next);
        } catch (RuntimeException failure) {
            release();
            report(null, failure.getMessage());
            Log.w(TAG, "Frame failed", failure);
        }
    }

    private void frame() {
        long now = SystemClock.elapsedRealtimeNanos();
        float dt = previous == 0 ? 0f : Math.min(0.1f, (now - previous) * 1e-9f);
        previous = now;
        Native.draw(dt, width, height, zoom / 100f, (offset - 50) / 65f);
        egl.swap();
    }

    private void report(String label, String error) {
        if (listener != null) MAIN.post(() -> {
            if (!destroyed) listener.ready(label, error);
        });
    }

    private void release() {
        GL.removeCallbacks(draw);
        if (egl != null) {
            egl.close();
            egl = null;
            Log.i(TAG, "Surface released");
        }
    }
}
