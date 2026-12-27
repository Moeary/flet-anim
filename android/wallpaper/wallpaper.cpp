// The activity preview and WallpaperService each own one GL thread in their
// own process. Keep the model, its runtime and all GL names on that thread.
#include <GLES2/gl2.h>
#include <dlfcn.h>
#include <jni.h>

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstring>
#include <memory>
#include <stdexcept>
#include <string>
#include <vector>

#include <Live2DCubismCore.hpp>

using Bytes = std::vector<unsigned char>;
using Resolver = void* (*)(const char*);
using namespace Live2D::Cubism::Core;

// Cubism bridge ABI 1. The bridge owns the Framework objects.
extern "C" {
int fc_open(Resolver, Resolver);
void fc_close();
void* fc_new(const unsigned char*, unsigned);
void fc_free(void*);
const csmModel* fc_model(void*);
void fc_groups(void*, const char* const*, int, const char* const*, int);
int fc_physics(void*, const unsigned char*, unsigned);
int fc_pose(void*, const unsigned char*, unsigned);
int fc_add_motion(void*, const unsigned char*, unsigned, float, float);
void fc_start_motion(void*, int);
int fc_motion_finished(void*);
int fc_advance(void*, float, float, int, const void*, int);
void fc_deform(void*);
int fc_start_renderer(void*, int, int);
void fc_texture(void*, int, unsigned);
void fc_draw(void*, const float*);
}

namespace {
void require(bool ok, const char* message)
{
    if (!ok) throw std::runtime_error(message);
}

Bytes read(JNIEnv* env, jbyteArray input)
{
    if (!input) return {};
    const jsize length = env->GetArrayLength(input);
    require(length > 0, "Empty model file");
    // The Spine JSON reader expects a trailing NUL.
    Bytes bytes(length + 1);
    env->GetByteArrayRegion(input, 0, length, reinterpret_cast<jbyte*>(bytes.data()));
    require(!env->ExceptionCheck(), "Cannot read model data");
    return bytes;
}

struct Scene {
    std::vector<GLuint> textures;
    float cx = 0, cy = 0, width = 0, height = 0;
    virtual ~Scene()
    {
        glDeleteTextures(textures.size(), textures.data());
    }
    virtual const char* page(int) { return nullptr; }
    virtual void bind(GLuint texture) { textures.push_back(texture); }
    virtual void render(float dt, const float* transform) = 0;

    void draw(float dt, int w, int h, float zoom, float offset)
    {
        require(w > 0 && h > 0 && width > 0 && height > 0, "Invalid surface or model size");
        const float fit = 2 * zoom * std::min(w / width, h / height);
        const float sx = fit / w, sy = fit / h;
        const float transform[] = {sx, sy, -cx * sx, -cy * sy + offset};
        glViewport(0, 0, w, h);
        glDisable(GL_SCISSOR_TEST);
        glClearColor(.047f, .082f, .145f, 1);
        glClear(GL_COLOR_BUFFER_BIT);
        render(dt, transform);
    }
};

void* resolveCore(const char* name)
{
    static void* library = dlopen("libLive2DCubismCore.so", RTLD_NOW | RTLD_LOCAL);
    return library ? dlsym(library, name) : nullptr;
}

struct Cubism final : Scene {
    void* model = nullptr;
    int idle = -1;
    Cubism() { require(fc_open(resolveCore, nullptr), "Cannot initialize the Cubism Core"); }

    ~Cubism() override
    {
        if (model) fc_free(model);
        fc_close();
    }

    void load(const Bytes& moc, const Bytes& physics, const Bytes& pose, const Bytes& motion,
              const std::vector<std::string>& eyeIds, int w, int h)
    {
        require(moc.size() > 4 && !std::memcmp(moc.data(), "MOC3", 4), "Invalid Cubism moc3");
        model = fc_new(moc.data(), moc.size() - 1);
        require(model, "Cannot load this moc3");
        std::vector<const char*> blink;
        for (const auto& id : eyeIds) blink.push_back(id.c_str());
        fc_groups(model, blink.data(), blink.size(), nullptr, 0);
        if (!physics.empty())
            require(fc_physics(model, physics.data(), physics.size() - 1), "Invalid physics3");
        if (!pose.empty())
            require(fc_pose(model, pose.data(), pose.size() - 1), "Invalid pose3");
        if (!motion.empty()) {
            idle = fc_add_motion(model, motion.data(), motion.size() - 1, -1, -1);
            require(idle >= 0, "Invalid idle motion");
            fc_start_motion(model, idle);
        }
        csmVector2 canvas, origin;
        float scale = 0;
        csmReadCanvasInfo(fc_model(model), &canvas, &origin, &scale);
        require(scale > 0, "Invalid Cubism canvas");
        width = canvas.X / scale;
        height = canvas.Y / scale;
        cx = (canvas.X / 2 - origin.X) / scale;
        cy = (origin.Y - canvas.Y / 2) / scale;
        require(fc_start_renderer(model, w, h), "Cannot initialize the Cubism renderer");
    }

    void bind(GLuint texture) override
    {
        // Cubism switches every atlas to GL_LINEAR_MIPMAP_LINEAR at draw time.
        glBindTexture(GL_TEXTURE_2D, texture);
        glGenerateMipmap(GL_TEXTURE_2D);
        require(glGetError() == GL_NO_ERROR, "Cannot build Cubism texture mipmaps");
        fc_texture(model, textures.size(), texture);
        Scene::bind(texture);
    }

    void render(float dt, const float* t) override
    {
        if (idle >= 0 && fc_motion_finished(model)) fc_start_motion(model, idle);
        fc_advance(model, dt, 0, 7, nullptr, 0);  // blink, breath, physics
        fc_deform(model);
        const float matrix[] = {t[0], 0, 0, 0, 0, t[1], 0, 0, 0, 0, 1, 0, t[2], t[3], 0, 1};
        fc_draw(model, matrix);
    }
};

// Spine bridge ABI 2. Load exactly one matching runtime from our APK.
struct Vertex { float x, y, u, v, r, g, b, a, darkR, darkG, darkB; };
struct Batch { int page, blend, first, count; };
struct Frame {
    const Vertex* vertices;
    const Batch* batches;
    int vertexCount, batchCount;
};

struct Library {
    void* handle;
    explicit Library(int family)
    {
        require(family == 38 || (family >= 40 && family <= 43), "Unsupported Spine runtime");
        std::string name = "libfletspine" + std::to_string(family) + ".so";
        handle = dlopen(name.c_str(), RTLD_NOW | RTLD_LOCAL);
        require(handle, "Cannot open Spine runtime");
    }
    ~Library() { dlclose(handle); }
    template<typename T> T symbol(const char* name)
    {
        auto fn = reinterpret_cast<T>(dlsym(handle, name));
        require(fn, "Missing Spine bridge symbol");
        return fn;
    }
};

const char* vertexSource = R"(
attribute vec2 point;
attribute vec2 tex;
attribute vec4 light;
attribute vec3 dark;
uniform vec4 transform;
varying vec2 uv;
varying vec4 tint;
varying vec3 shadow;
void main() {
    gl_Position = vec4(point * transform.xy + transform.zw, 0., 1.);
    uv = tex;
    tint = light;
    shadow = dark;
})";

const char* fragmentSource = R"(
precision mediump float;
uniform sampler2D atlas;
uniform int pma;
varying vec2 uv;
varying vec4 tint;
varying vec3 shadow;
void main() {
    vec4 tex = texture2D(atlas, uv);
    if (pma == 0) tex.rgb *= tex.a;
    vec3 rgb = tex.rgb * tint.rgb + (tex.aaa - tex.rgb) * shadow;
    gl_FragColor = vec4(rgb * tint.a, tex.a * tint.a);
})";

void attach(GLuint program, GLenum kind, const char* text)
{
    GLuint shader = glCreateShader(kind);
    glShaderSource(shader, 1, &text, nullptr);
    glCompileShader(shader);
    GLint compiled = GL_FALSE;
    glGetShaderiv(shader, GL_COMPILE_STATUS, &compiled);
    if (compiled) glAttachShader(program, shader);
    glDeleteShader(shader);
    require(compiled, "Cannot compile Spine shader");
}

struct Spine final : Scene {
    Library api;
    void* player = nullptr;
    GLuint program = 0;
    GLint transform = -1, pma = -1;
    using P = void*;
    int (*frame)(P, float, Frame*) = api.symbol<decltype(frame)>("fs_frame");
    int (*premultiplied)(P, int) = api.symbol<decltype(premultiplied)>("fs_pma");
    const char* (*filename)(P, int) = api.symbol<decltype(filename)>("fs_page");
    void (*destroy)(P) = api.symbol<decltype(destroy)>("fs_destroy");
    explicit Spine(int family) : api(family)
    {
        require(api.symbol<int (*)()>("fs_version")() == 200 + family, "Spine ABI mismatch");
        player = api.symbol<P (*)()>("fs_create")();
        require(player, "Cannot create Spine player");
    }
    ~Spine() override
    {
        destroy(player);
        if (program) glDeleteProgram(program);
    }

    int load(const Bytes& skeleton, bool binary, const Bytes& atlas)
    {
        using Load = int (*)(P, const char*, int, int, const char*, int);
        auto load = api.symbol<Load>("fs_load");
        require(!skeleton.empty() && !atlas.empty() &&
                load(player, reinterpret_cast<const char*>(skeleton.data()), skeleton.size() - 1,
                     binary, reinterpret_cast<const char*>(atlas.data()), atlas.size() - 1),
                "Cannot read Spine skeleton or atlas");
        program = glCreateProgram();
        attach(program, GL_VERTEX_SHADER, vertexSource);
        attach(program, GL_FRAGMENT_SHADER, fragmentSource);
        glBindAttribLocation(program, 0, "point");
        glBindAttribLocation(program, 1, "tex");
        glBindAttribLocation(program, 2, "light");
        glBindAttribLocation(program, 3, "dark");
        glLinkProgram(program);
        GLint linked = GL_FALSE;
        glGetProgramiv(program, GL_LINK_STATUS, &linked);
        require(linked, "Cannot link Spine shaders");
        transform = glGetUniformLocation(program, "transform");
        pma = glGetUniformLocation(program, "pma");
        const int count = api.symbol<int (*)(P)>("fs_animations")(player);
        if (count > 0) {
            auto name = api.symbol<const char* (*)(P, int)>("fs_animation");
            const char* selected = name(player, 0);
            for (int i = 0; i < count; ++i) {
                if (strcasecmp(name(player, i), "idle") == 0) {
                    selected = name(player, i);
                    break;
                }
            }
            auto play = api.symbol<int (*)(P, const char*, int)>("fs_play");
            require(play(player, selected, 1), "Cannot start Spine animation");
        }
        Frame pose{};
        require(frame(player, 0, &pose) && pose.vertexCount, "Empty Spine pose");
        float left = pose.vertices[0].x, right = left, bottom = pose.vertices[0].y, top = bottom;
        for (int i = 1; i < pose.vertexCount; ++i) {
            const Vertex& v = pose.vertices[i];
            left = std::min(left, v.x);
            bottom = std::min(bottom, v.y);
            right = std::max(right, v.x);
            top = std::max(top, v.y);
        }
        width = right - left;
        height = top - bottom;
        cx = (right + left) / 2;
        cy = (top + bottom) / 2;
        return api.symbol<int (*)(P)>("fs_pages")(player);
    }

    const char* page(int index) override { return filename(player, index); }

    void render(float dt, const float* t) override
    {
        static const GLenum blends[][2] = {
            {GL_ONE, GL_ONE_MINUS_SRC_ALPHA}, {GL_ONE, GL_ONE},
            {GL_DST_COLOR, GL_ONE_MINUS_SRC_ALPHA}, {GL_ONE, GL_ONE_MINUS_SRC_COLOR}};
        Frame pose{};
        require(frame(player, dt, &pose), "Spine frame failed");
        if (!pose.vertexCount) return;
        glUseProgram(program);
        glDisable(GL_CULL_FACE);
        glDisable(GL_DEPTH_TEST);
        glEnable(GL_BLEND);
        glActiveTexture(GL_TEXTURE0);
        glUniform4fv(transform, 1, t);
        glBindBuffer(GL_ARRAY_BUFFER, 0);
        auto attr = [](GLuint index, GLint size, const float* data) {
            glEnableVertexAttribArray(index);
            glVertexAttribPointer(index, size, GL_FLOAT, GL_FALSE, sizeof(Vertex), data);
        };
        attr(0, 2, &pose.vertices->x);
        attr(1, 2, &pose.vertices->u);
        attr(2, 4, &pose.vertices->r);
        attr(3, 3, &pose.vertices->darkR);
        for (int i = 0; i < pose.batchCount; ++i) {
            const Batch& batch = pose.batches[i];
            require(unsigned(batch.page) < textures.size() && unsigned(batch.blend) < 4,
                    "Invalid Spine draw batch");
            glBindTexture(GL_TEXTURE_2D, textures[batch.page]);
            glUniform1i(pma, premultiplied(player, batch.page));
            const auto& factors = blends[batch.blend];
            glBlendFuncSeparate(factors[0], factors[1], GL_ONE, GL_ONE_MINUS_SRC_ALPHA);
            glDrawArrays(GL_TRIANGLES, batch.first, batch.count);
        }
        for (GLuint i = 0; i < 4; ++i) glDisableVertexAttribArray(i);
    }
};

std::unique_ptr<Scene> scene;
int pages = 0;

template<class Action> void protect(JNIEnv* env, Action run)
{
    try {
        run();
    } catch (const std::exception& error) {
        if (!env->ExceptionCheck())
            env->ThrowNew(env->FindClass("java/lang/IllegalArgumentException"), error.what());
    } catch (...) {
        if (!env->ExceptionCheck())
            env->ThrowNew(env->FindClass("java/lang/IllegalStateException"), "Renderer failed");
    }
}
} // namespace

#define NATIVE(type, name) extern "C" JNIEXPORT type JNICALL Java_dev_fletanim_wallpaper_Native_##name

NATIVE(void, live)(JNIEnv* env, jclass, jbyteArray moc, jbyteArray physics, jbyteArray pose,
                   jbyteArray motion, jobjectArray eyes, jint width, jint height)
{
    protect(env, [&] {
        scene.reset();
        std::vector<std::string> ids;
        for (int i = 0; i < env->GetArrayLength(eyes); ++i) {
            auto id = static_cast<jstring>(env->GetObjectArrayElement(eyes, i));
            const char* text = env->GetStringUTFChars(id, nullptr);
            require(text, "Invalid eye parameter");
            ids.emplace_back(text);
            env->ReleaseStringUTFChars(id, text);
            env->DeleteLocalRef(id);
        }
        auto model = std::make_unique<Cubism>();
        model->load(read(env, moc), read(env, physics), read(env, pose), read(env, motion),
                    ids, width, height);
        scene = std::move(model);
        pages = 0;
    });
}

NATIVE(jint, spine)(JNIEnv* env, jclass, jint family, jbyteArray data, jboolean binary,
                    jbyteArray atlas)
{
    protect(env, [&] {
        scene.reset();
        auto model = std::make_unique<Spine>(family);
        pages = model->load(read(env, data), binary, read(env, atlas));
        scene = std::move(model);
    });
    return pages;
}

NATIVE(jbyteArray, page)(JNIEnv* env, jclass, jint index)
{
    jbyteArray result = nullptr;
    protect(env, [&] {
        require(scene && index >= 0 && index < pages, "Invalid page");
        const char* name = scene->page(index);
        int size = std::strlen(name);
        result = env->NewByteArray(size);
        if (result) env->SetByteArrayRegion(result, 0, size, reinterpret_cast<const jbyte*>(name));
    });
    return result;
}

NATIVE(void, bind)(JNIEnv* env, jclass, jint texture)
{
    protect(env, [&] {
        require(scene && texture, "Missing texture");
        scene->bind(texture);
    });
}

NATIVE(void, draw)(JNIEnv* env, jclass, jfloat dt, jint w, jint h, jfloat zoom, jfloat offset)
{
    protect(env, [&] {
        require(scene != nullptr, "Model not loaded");
        scene->draw(dt, w, h, zoom, offset);
    });
}

NATIVE(void, close)(JNIEnv*, jclass)
{
    scene.reset();
}
