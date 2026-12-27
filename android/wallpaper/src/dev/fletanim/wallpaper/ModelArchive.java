package dev.fletanim.wallpaper;

import static java.nio.charset.StandardCharsets.UTF_8;

import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.opengl.GLES20;
import android.opengl.GLUtils;
import java.io.Closeable;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Iterator;
import java.util.List;
import java.util.Locale;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/** Read only referenced data from a trusted local export. Never extract user paths. */
final class ModelArchive implements Closeable {
    private static final int MIB = 1024 * 1024;
    private static final int MAX_PAGES = 32;
    private static final Pattern VERSION = Pattern.compile("(?<![0-9.])(3\\.8|4\\.[0-3])\\.[0-9]+");
    private final ZipFile zip;
    private long remaining = 128L * MIB;
    private long pixels = 24L * MIB;

    static void copy(InputStream source, File destination) throws IOException {
        if (source == null) throw new IOException("Could not open ZIP");
        try (InputStream input = source; FileOutputStream output = new FileOutputStream(destination)) {
            byte[] buffer = new byte[32768];
            int count, total = 0;
            while ((count = input.read(buffer)) >= 0) {
                total += count;
                if (total > 96 * MIB) throw new IOException("ZIP exceeds 96 MiB");
                output.write(buffer, 0, count);
            }
        }
    }

    ModelArchive(File file) throws IOException {
        zip = new ZipFile(file);
    }

    @Override
    public void close() throws IOException {
        zip.close();
    }

    String load(int width, int height) throws IOException, JSONException {
        if (zip.size() > 2048) throw new IOException("Too many ZIP entries");
        List<String> livemodels = new ArrayList<>();
        List<String> skeletons = new ArrayList<>();
        List<String> atlases = new ArrayList<>();
        List<String> json = new ArrayList<>();
        for (ZipEntry entry : Collections.list(zip.entries())) {
            if (entry.isDirectory() || entry.getName().startsWith("__MACOSX/")) continue;
            String name = entry.getName();
            String lower = name.toLowerCase(Locale.ROOT);
            if (lower.endsWith(".model3.json")) livemodels.add(name);
            else if (lower.endsWith(".skel") || lower.endsWith(".skel.bytes")) skeletons.add(name);
            else if (lower.endsWith(".json")) json.add(name);
            else if (lower.endsWith(".atlas") || lower.endsWith(".atlas.txt")
                    || lower.endsWith(".atlas.bytes")) atlases.add(name);
        }
        if (livemodels.size() == 1 && skeletons.isEmpty()) {
            String name = livemodels.get(0);
            cubism(name, width, height);
            return "Live2D  ·  " + basename(name);
        }
        if (!livemodels.isEmpty() || atlases.size() != 1)
            throw new IOException("Choose one model3.json or one Spine skeleton and atlas");
        if (skeletons.isEmpty()) {
            for (String candidate : json) {
                JSONObject obj = new JSONObject(new String(read(candidate, 8 * MIB), UTF_8));
                if (obj.optJSONObject("skeleton") != null && obj.has("bones"))
                    skeletons.add(candidate);
            }
        }
        if (skeletons.size() != 1) throw new IOException("Expected one Spine skeleton");
        String name = skeletons.get(0);
        String family = spine(name, atlases.get(0));
        return "Spine " + family + "  ·  " + basename(name);
    }

    private void cubism(String name, int width, int height) throws IOException, JSONException {
        String root = directory(name);
        JSONObject model = new JSONObject(new String(read(name, MIB), UTF_8));
        JSONObject files = model.getJSONObject("FileReferences");
        JSONArray textures = files.getJSONArray("Textures");
        if (textures.length() == 0 || textures.length() > MAX_PAGES)
            throw new IOException("Invalid Live2D texture count");
        List<String> eyes = new ArrayList<>();
        JSONArray groups = model.optJSONArray("Groups");
        for (int i = 0; groups != null && i < groups.length(); i++) {
            JSONObject group = groups.getJSONObject(i);
            if ("EyeBlink".equals(group.optString("Name"))) {
                JSONArray ids = group.getJSONArray("Ids");
                for (int j = 0; j < ids.length(); j++) eyes.add(ids.getString(j));
            }
        }
        byte[] idle = idleMotion(root, files.optJSONObject("Motions"));
        Native.live(read(root + files.getString("Moc"), 32 * MIB),
                optional(root, files.optString("Physics")),
                optional(root, files.optString("Pose")), idle, eyes.toArray(new String[0]),
                width, height);
        for (int i = 0; i < textures.length(); i++) texture(root + textures.getString(i));
    }

    // Match the desktop player's preference for a named idle group, an
    // idle filename and finally the first motion supplied with the model.
    private byte[] idleMotion(String root, JSONObject groups) throws IOException {
        if (groups == null) return null;
        String first = null;
        String idle = null;
        for (Iterator<String> names = groups.keys(); names.hasNext();) {
            String group = names.next();
            JSONArray entries = groups.optJSONArray(group);
            String key = group.trim().toLowerCase(Locale.ROOT);
            for (int i = 0; entries != null && i < entries.length(); i++) {
                JSONObject entry = entries.optJSONObject(i);
                if (entry == null || entry.optString("File").isEmpty()) continue;
                String file = safeName(root + entry.optString("File"));
                if (zip.getEntry(file) == null) continue;
                if (key.equals("idle") || key.equals("待机") || key.equals("待機"))
                    return read(file, 4 * MIB);
                if (first == null) first = file;
                if (idle == null && basename(file).toLowerCase(Locale.ROOT).contains("idle"))
                    idle = file;
            }
        }
        return first == null ? null : read(idle == null ? first : idle, 4 * MIB);
    }

    private String spine(String name, String atlas) throws IOException, JSONException {
        boolean binary = !name.toLowerCase(Locale.ROOT).endsWith(".json");
        byte[] skeleton = read(name, binary ? 32 * MIB : 8 * MIB);
        String version;
        if (binary) {
            if (skeleton.length < 32) throw new IOException("Incomplete Spine binary");
            version = new String(skeleton, 0, Math.min(skeleton.length, 96), UTF_8);
        } else {
            JSONObject doc = new JSONObject(new String(skeleton, UTF_8));
            version = doc.getJSONObject("skeleton").getString("spine");
            // Older runtimes require an attachment table, even on a bones-only skin.
            JSONArray skins = doc.optJSONArray("skins");
            for (int i = 0; skins != null && i < skins.length(); i++) {
                JSONObject skin = skins.getJSONObject(i);
                if (!skin.has("attachments")) skin.put("attachments", new JSONObject());
            }
            skeleton = doc.toString().getBytes(UTF_8);
        }
        Matcher matcher = VERSION.matcher(version);
        if (!matcher.find()) throw new IOException("Expected Spine 3.8 or 4.0 to 4.3");
        String family = matcher.group(1);
        int pages = Native.spine(Integer.parseInt(family.replace(".", "")), skeleton,
                binary, read(atlas, 4 * MIB));
        if (pages < 1 || pages > MAX_PAGES) throw new IOException("Invalid atlas page count");
        for (int i = 0; i < pages; i++)
            texture(directory(atlas) + new String(Native.page(i), UTF_8));
        return family;
    }

    private static String directory(String name) {
        return name.substring(0, name.lastIndexOf('/') + 1);
    }

    private static String basename(String name) {
        return name.substring(name.lastIndexOf('/') + 1);
    }

    private byte[] optional(String root, String name) throws IOException {
        return name.isEmpty() ? null : read(root + name, 4 * MIB);
    }

    private static String safeName(String path) throws IOException {
        String name = path.replace('\\', '/');
        if (name.startsWith("/") || ("/" + name + "/").contains("/../"))
            throw new IOException("Invalid model path");
        return name.replaceAll("(^|/)(?:\\./)+", "$1");
    }

    private byte[] read(String path, int limit) throws IOException {
        String name = safeName(path);
        ZipEntry entry = zip.getEntry(name);
        if (entry == null || entry.isDirectory()) throw new IOException("Missing " + name);
        long length = entry.getSize();
        if (length <= 0 || length > limit || length > remaining)
            throw new IOException("Empty or oversized model file");
        remaining -= length;
        byte[] bytes = new byte[(int) length];
        try (InputStream input = zip.getInputStream(entry)) {
            int read = 0;
            while (read < bytes.length) {
                int n = input.read(bytes, read, bytes.length - read);
                if (n < 0) throw new IOException("Incomplete model file");
                read += n;
            }
            if (input.read() != -1) throw new IOException("Invalid ZIP size");
        }
        return bytes;
    }

    private void texture(String name) throws IOException {
        byte[] bytes = read(name, 32 * MIB);
        BitmapFactory.Options options = new BitmapFactory.Options();
        options.inJustDecodeBounds = true;
        BitmapFactory.decodeByteArray(bytes, 0, bytes.length, options);
        int[] size = new int[1];
        GLES20.glGetIntegerv(GLES20.GL_MAX_TEXTURE_SIZE, size, 0);
        int w = options.outWidth, h = options.outHeight;
        if (w <= 0 || h <= 0 || w > size[0] || h > size[0] || (long) w * h > pixels)
            throw new IOException("Unsupported texture dimensions");
        pixels -= (long) w * h;
        options.inJustDecodeBounds = false;
        options.inPreferredConfig = Bitmap.Config.ARGB_8888;
        options.inPremultiplied = false;
        Bitmap image = BitmapFactory.decodeByteArray(bytes, 0, bytes.length, options);
        if (image == null) throw new IOException("Unsupported texture");
        try {
            int[] texture = new int[1];
            GLES20.glGenTextures(1, texture, 0);
            int target = GLES20.GL_TEXTURE_2D;
            GLES20.glActiveTexture(GLES20.GL_TEXTURE0);
            GLES20.glBindTexture(target, texture[0]);
            GLES20.glTexParameteri(target, GLES20.GL_TEXTURE_MIN_FILTER, GLES20.GL_LINEAR);
            GLES20.glTexParameteri(target, GLES20.GL_TEXTURE_MAG_FILTER, GLES20.GL_LINEAR);
            GLES20.glTexParameteri(target, GLES20.GL_TEXTURE_WRAP_S, GLES20.GL_CLAMP_TO_EDGE);
            GLES20.glTexParameteri(target, GLES20.GL_TEXTURE_WRAP_T, GLES20.GL_CLAMP_TO_EDGE);
            GLUtils.texImage2D(target, 0, image, 0);
            if (GLES20.glGetError() != GLES20.GL_NO_ERROR)
                throw new IOException("OpenGL texture upload failed");
            Native.bind(texture[0]);
        } finally {
            image.recycle();
        }
    }
}
