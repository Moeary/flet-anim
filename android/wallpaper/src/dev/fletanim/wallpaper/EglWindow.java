package dev.fletanim.wallpaper;

import static android.opengl.EGL14.*;

import android.opengl.EGLConfig;
import android.opengl.EGLContext;
import android.opengl.EGLDisplay;
import android.opengl.EGLSurface;
import android.view.Surface;

/** A single context for either the in-app preview or an Android wallpaper surface. */
final class EglWindow implements AutoCloseable {
    private EGLDisplay display = EGL_NO_DISPLAY;
    private EGLContext context = EGL_NO_CONTEXT;
    private EGLSurface surface = EGL_NO_SURFACE;
    private boolean current;

    void open(Surface window) {
        display = eglGetDisplay(EGL_DEFAULT_DISPLAY);
        check(display != EGL_NO_DISPLAY && eglInitialize(display, null, 0, null, 0));
        int[] attrs = {EGL_SURFACE_TYPE, EGL_WINDOW_BIT, EGL_RENDERABLE_TYPE, EGL_OPENGL_ES2_BIT,
                EGL_RED_SIZE, 8, EGL_GREEN_SIZE, 8, EGL_BLUE_SIZE, 8, EGL_NONE};
        EGLConfig[] config = new EGLConfig[1];
        int[] count = new int[1];
        check(eglChooseConfig(display, attrs, 0, config, 0, 1, count, 0) && count[0] > 0);
        context = eglCreateContext(display, config[0], EGL_NO_CONTEXT,
                new int[] {EGL_CONTEXT_CLIENT_VERSION, 2, EGL_NONE}, 0);
        check(context != EGL_NO_CONTEXT);
        surface = eglCreateWindowSurface(display, config[0], window, new int[] {EGL_NONE}, 0);
        check(surface != EGL_NO_SURFACE && eglMakeCurrent(display, surface, surface, context));
        current = true;
    }

    void swap() {
        check(eglSwapBuffers(display, surface));
    }

    private static void check(boolean ok) {
        if (!ok) throw new IllegalStateException("EGL error 0x" + Integer.toHexString(eglGetError()));
    }

    @Override
    public void close() {
        if (display == EGL_NO_DISPLAY) return;
        if (current) {
            Native.close();
            eglMakeCurrent(display, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT);
        }
        if (surface != EGL_NO_SURFACE) eglDestroySurface(display, surface);
        if (context != EGL_NO_CONTEXT) eglDestroyContext(display, context);
        eglTerminate(display);
        eglReleaseThread();
        display = EGL_NO_DISPLAY;
    }
}
