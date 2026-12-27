package dev.fletanim.wallpaper;

/** All calls, including shutdown, run on the EGL thread with the context current. */
final class Native {
    static {
        System.loadLibrary("fletwall");
    }

    private Native() {}

    static native void live(byte[] moc, byte[] physics, byte[] pose, byte[] motion,
                            String[] eyes, int width, int height);
    static native int spine(int family, byte[] skeleton, boolean binary, byte[] atlas);
    static native byte[] page(int index);
    static native void bind(int texture);
    static native void draw(float dt, int width, int height, float zoom, float offset);
    static native void close();
}
