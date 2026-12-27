package dev.fletanim.wallpaper;

import android.service.wallpaper.WallpaperService;
import android.view.SurfaceHolder;

/** Real Android live wallpaper. Android owns the home/lock-screen layer and visibility. */
public final class LiveWallpaper extends WallpaperService {
    @Override
    public Engine onCreateEngine() {
        return new Engine() {
            private final Playback player = new Playback(LiveWallpaper.this, null);
            private int width;
            private int height;

            @Override
            public void onCreate(SurfaceHolder holder) {
                super.onCreate(holder);
                setTouchEventsEnabled(false);
                setOffsetNotificationsEnabled(false);
            }

            @Override
            public void onVisibilityChanged(boolean visible) {
                if (visible) player.show(getSurfaceHolder().getSurface(), width, height);
                else player.hide(false);
            }

            @Override
            public void onSurfaceChanged(SurfaceHolder holder, int format, int w, int h) {
                super.onSurfaceChanged(holder, format, w, h);
                width = w;
                height = h;
                if (isVisible()) player.show(holder.getSurface(), w, h);
            }

            @Override
            public void onSurfaceDestroyed(SurfaceHolder holder) {
                width = height = 0;
                player.hide(true);
                super.onSurfaceDestroyed(holder);
            }

            @Override
            public void onDestroy() {
                player.destroy();
                super.onDestroy();
            }
        };
    }
}
