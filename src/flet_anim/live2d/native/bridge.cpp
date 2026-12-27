// A small C interface over the official Cubism Framework. Python reads every
// file and owns the GL context, playback policy and projection.
#include "bridge.hpp"

#include <algorithm>
#include <GL/glew.h>

#include <CubismFramework.hpp>
#include <ICubismAllocator.hpp>
#include <Id/CubismIdManager.hpp>
#include <Math/CubismMatrix44.hpp>
#include <Model/CubismUserModel.hpp>
#include <Motion/CubismMotion.hpp>
#include <Motion/CubismMotionQueueEntry.hpp>
#include <Rendering/OpenGL/CubismRenderer_OpenGLES2.hpp>

#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <memory>
#include <vector>

#if defined(_WIN32)
#define API extern "C" __declspec(dllexport)
#else
#define API extern "C" __attribute__((visibility("default")))
#endif

#define FLET_GL_DEFINE(R, NAME, ARGS) R(APIENTRY* fletgl##NAME) ARGS = nullptr;
extern "C" {
FLET_GL(FLET_GL_DEFINE)
}
#undef FLET_GL_DEFINE

using namespace Live2D::Cubism::Framework;
namespace Core = Live2D::Cubism::Core;
using Rendering::CubismRenderer_OpenGLES2;

namespace {

struct Shader {
    const char* name;
    const char* text;
};
const Shader shaders[] = {
#include "shaders.inc"
};

std::string last_error;
bool blend_shaders = true;

void log_message(const char* message) { last_error = message; }

class Allocator : public ICubismAllocator {
    void* Allocate(const csmSizeType size) override { return std::malloc(size); }
    void Deallocate(void* memory) override { std::free(memory); }
    void* AllocateAligned(const csmSizeType size, const csmUint32 alignment) override
    {
        void* memory = std::malloc(size + alignment + sizeof(void*));
        if (!memory) return nullptr;
        auto address = reinterpret_cast<std::uintptr_t>(memory) + sizeof(void*);
        address = (address + alignment - 1) / alignment * alignment;
        reinterpret_cast<void**>(address)[-1] = memory;
        return reinterpret_cast<void*>(address);
    }
    void DeallocateAligned(void* memory) override
    {
        if (memory) std::free(static_cast<void**>(memory)[-1]);
    }
} allocator;

csmByte* load_shader(const std::string path, csmSizeInt* size)
{
    const std::string name = path.substr(path.find_last_of('/') + 1);
    // Cubism 5.3 blend modes need about 500 more programs. Compile them only
    // for a model that uses them.
    if (!blend_shaders && name.find("Blend") != std::string::npos) return nullptr;
    for (const Shader& shader : shaders) {
        if (name != shader.name) continue;
        const std::size_t length = std::strlen(shader.text);
        csmByte* copy = static_cast<csmByte*>(std::malloc(length));
        if (copy) {
            std::memcpy(copy, shader.text, length);
            *size = static_cast<csmSizeInt>(length);
        }
        return copy;
    }
    return nullptr;
}

void release_shader(csmByte* data) { std::free(data); }

CubismFramework::Option options;

CubismIdHandle id(const char* name) { return CubismFramework::GetIdManager()->GetId(name); }

struct MotionDeleter {
    void operator()(ACubismMotion* motion) const { ACubismMotion::Delete(motion); }
};
typedef std::unique_ptr<ACubismMotion, MotionDeleter> Motion;

// One parameter change. The order is the ABI.
struct Change {
    int parameter;
    int kind;  // 0 holds a value, 1 adds before physics, 2 adds after physics
    float value;
};

enum Flags { Blink = 1, Breath = 2, Physics = 4 };

struct Model : CubismUserModel {
    std::vector<Motion> motions, expressions;
    std::vector<std::unique_ptr<CubismExpressionMotionManager>> channels;
    std::vector<int> showing;
    csmVector<CubismIdHandle> blink_ids, lip_ids;
    std::vector<csmByte> physics_data;
    bool physics_advanced = false, breath_advanced = false;

    ~Model() override
    {
        // Queue entries point into the motions.
        _motionManager->StopAllMotions();
        channels.clear();
    }

    // Models converted from Cubism 2 keep the old parameter names.
    CubismIdHandle named(const char* current, const char* legacy)
    {
        const CubismIdHandle modern = id(current), old = id(legacy);
        return known(modern) || !known(old) ? modern : old;
    }

    bool known(CubismIdHandle name)
    {
        for (int i = 0; i < _model->GetParameterCount(); ++i)
            if (_model->GetParameterId(i) == name) return true;
        return false;
    }

    void setup()
    {
        const CubismIdHandle x = named("ParamAngleX", "PARAM_ANGLE_X");
        const CubismIdHandle y = named("ParamAngleY", "PARAM_ANGLE_Y");
        const CubismIdHandle z = named("ParamAngleZ", "PARAM_ANGLE_Z");
        const CubismIdHandle body = named("ParamBodyAngleX", "PARAM_BODY_ANGLE_X");
        // The values of the official samples.
        typedef CubismBreath::BreathParameterData Wave;
        csmVector<Wave> waves;
        waves.PushBack(Wave(x, 0.0f, 15.0f, 6.5345f, 0.5f));
        waves.PushBack(Wave(y, 0.0f, 8.0f, 3.5345f, 0.5f));
        waves.PushBack(Wave(z, 0.0f, 10.0f, 5.5345f, 0.5f));
        waves.PushBack(Wave(body, 0.0f, 4.0f, 15.5345f, 0.5f));
        waves.PushBack(Wave(named("ParamBreath", "PARAM_BREATH"), 0.5f, 0.5f, 3.2345f, 0.5f));
        _breath = CubismBreath::Create();
        _breath->SetParameters(waves);
        typedef CubismLook::LookParameterData Look;
        csmVector<Look> look;
        look.PushBack(Look(x, 30.0f));
        look.PushBack(Look(y, 0.0f, 30.0f));
        look.PushBack(Look(z, 0.0f, 0.0f, -30.0f));
        look.PushBack(Look(body, 10.0f));
        look.PushBack(Look(named("ParamEyeBallX", "PARAM_EYE_BALL_X"), 1.0f));
        look.PushBack(Look(named("ParamEyeBallY", "PARAM_EYE_BALL_Y"), 0.0f, 1.0f));
        _look = CubismLook::Create();
        _look->SetParameters(look);
    }

    void groups(const char* const* blink, int blinks, const char* const* lips, int mouths)
    {
        for (int i = 0; i < blinks; ++i) blink_ids.PushBack(id(blink[i]));
        for (int i = 0; i < mouths; ++i) lip_ids.PushBack(id(lips[i]));
        if (blinks) {
            _eyeBlink = CubismEyeBlink::Create();
            _eyeBlink->SetParameterIds(blink_ids);
        }
    }

    bool physics(const csmByte* data, csmSizeInt size)
    {
        // CubismUserModel::LoadPhysics just assigns the pointer. Applications
        // can switch rigs many times while tuning a model. Validate a candidate
        // before retiring the old rig and its simulation state.
        auto* rig = CubismPhysics::Create(data, size);
        if (!rig) return false;
        CubismPhysics::Delete(_physics);
        _physics = rig;
        physics_data.assign(data, data + size);
        physics_advanced = false;
        return true;
    }

    bool pose(const csmByte* data, csmSizeInt size)
    {
        auto* next = CubismPose::Create(data, size);
        if (!next) return false;
        CubismPose::Delete(_pose);
        _pose = next;
        return true;
    }

    int add_motion(const csmByte* data, csmSizeInt size, float fade_in, float fade_out)
    {
        Motion motion(LoadMotion(data, size, nullptr));
        if (!motion) return -1;
        if (fade_in >= 0) motion->SetFadeInTime(fade_in);
        if (fade_out >= 0) motion->SetFadeOutTime(fade_out);
        static_cast<CubismMotion*>(motion.get())->SetEffectIds(blink_ids, lip_ids);
        motions.push_back(std::move(motion));
        return static_cast<int>(motions.size()) - 1;
    }

    int add_expression(const csmByte* data, csmSizeInt size)
    {
        Motion expression(LoadExpression(data, size, nullptr));
        if (!expression) return -1;
        expressions.push_back(std::move(expression));
        return static_cast<int>(expressions.size()) - 1;
    }

    // Each channel cross-fades between its own expressions, so several
    // channels combine. Clearing a channel means fading to an empty one.
    void show(int channel, int expression)
    {
        while (static_cast<int>(channels.size()) <= channel) {
            channels.emplace_back(new CubismExpressionMotionManager());
            showing.push_back(-1);
        }
        channels[channel]->StartMotion(expressions[expression].get(), false);
        showing[channel] = expression;
    }

    bool motion_finished() { return _motionManager->IsFinished(); }

    void stop_motions() { _motionManager->StopAllMotions(); }

    void start_motion(int index)
    {
        _motionManager->StartMotionPriority(motions[index].get(), false, 3);
    }

    void reset_parameters()
    {
        for (int i = 0; i < _model->GetParameterCount(); ++i)
            _model->SetParameterValue(i, _model->GetParameterDefaultValue(i));
        _model->SaveParameters();
    }

    void reset_pose()
    {
        // Called after stop_motions() at the start of an absolute seek or
        // restart. Stopping alone retains a float clock. Even a short series
        // of seeks then evaluates the same key at slightly different times.
        auto* clock = CSM_NEW CubismMotionManager();
        clock->SetEventCallback(CubismDefaultMotionEventCallback, this);
        CSM_DELETE(_motionManager);
        _motionManager = clock;
        reset_dynamics();
        if (_pose) _pose->Reset(_model);
    }

    void reset_dynamics()
    {
        if (breath_advanced) {
            auto* fresh = CubismBreath::Create();
            fresh->SetParameters(_breath->GetParameters());
            CubismBreath::Delete(_breath);
            _breath = fresh;
            breath_advanced = false;
        }
        // Reset() leaves the fractional simulation step and previous outputs
        // alive. A new solver starts at the same state as a newly loaded model.
        if (physics_advanced) {
            auto* rig = CubismPhysics::Create(physics_data.data(),
                                             static_cast<csmSizeInt>(physics_data.size()));
            if (rig) {
                CubismPhysics::Delete(_physics);
                _physics = rig;
                physics_advanced = false;
            }
        }
    }

    // The motion result is saved before anything else is applied, so that
    // expressions, gaze, breathing and application values never accumulate.
    bool advance(float delta, float face, int flags, const Change* changes, int count)
    {
        const auto apply = [&](int kind) {
            for (int i = 0; i < count; ++i) {
                const Change& c = changes[i];
                if (c.kind != kind) continue;
                if (kind)
                    _model->AddParameterValue(c.parameter, c.value);
                else
                    _model->SetParameterValue(c.parameter, c.value);
            }
        };
        _model->LoadParameters();
        const bool moving =
            !_motionManager->IsFinished() && _motionManager->UpdateMotion(_model, delta);
        _model->SaveParameters();
        if (flags & Blink && _eyeBlink && !moving) _eyeBlink->UpdateParameters(_model, delta);
        for (auto& channel : channels) channel->UpdateMotion(_model, face);
        _dragManager->Update(face);
        _look->UpdateParameters(_model, _dragManager->GetX(), _dragManager->GetY());
        if (flags & Breath) {
            _breath->UpdateParameters(_model, delta);
            if (delta > 0) breath_advanced = true;
        }
        apply(0);
        apply(1);
        if (flags & Physics && _physics) {
            _physics->Evaluate(_model, delta);
            if (delta > 0) physics_advanced = true;
        }
        apply(2);
        if (_pose) _pose->UpdateParameters(_model, delta);
        apply(0);  // A held value also wins over physics.
        return moving;
    }

    CubismRenderer_OpenGLES2* renderer() { return GetRenderer<CubismRenderer_OpenGLES2>(); }
};

}  // namespace

API int fc_abi() { return 1; }

// The most recent message of the Framework or Core.
API const char* fc_error() { return last_error.c_str(); }

API int fc_open(flet::Resolver core, flet::Resolver gl)
{
    std::string missing;
    if (!flet::open_core(core, missing)) {
        last_error = "Cubism Core does not provide " + missing;
        return 0;
    }
    if (gl) {
#define LOAD(R, NAME, ARGS) \
    fletgl##NAME = reinterpret_cast<R(APIENTRY*) ARGS>(gl("gl" #NAME)); \
    if (!fletgl##NAME) missing = "gl" #NAME;
        FLET_GL(LOAD)
#undef LOAD
        if (!missing.empty()) {
            last_error = "OpenGL does not provide " + missing;
            return 0;
        }
    }
    options.LogFunction = log_message;
    options.LoggingLevel = CubismFramework::Option::LogLevel_Error;
    options.LoadFileFunction = load_shader;
    options.ReleaseBytesFunction = release_shader;
    if (!CubismFramework::StartUp(&allocator, &options)) return 0;
    CubismFramework::Initialize();
    last_error.clear();
    return 1;
}

API void fc_close()
{
    // Releases the shared shader programs, so the GL context must be current.
    CubismFramework::Dispose();
    CubismFramework::CleanUp();
}

API Model* fc_new(const csmByte* data, unsigned int size)
{
    last_error.clear();
    std::unique_ptr<Model> model(new Model());
    model->LoadModel(data, size, true);
    if (!model->GetModel()) return nullptr;
    model->setup();
    return model.release();
}

API void fc_free(Model* model) { delete model; }

// The csmModel for read access through the public Core API.
API const void* fc_model(Model* model) { return model->GetModel()->GetModel(); }

API void fc_groups(Model* model, const char* const* blink, int blinks, const char* const* lips,
                   int mouths)
{
    model->groups(blink, blinks, lips, mouths);
}

API int fc_physics(Model* model, const csmByte* data, unsigned int size)
{
    return model->physics(data, size);
}

API int fc_pose(Model* model, const csmByte* data, unsigned int size)
{
    return model->pose(data, size);
}

API int fc_add_motion(Model* model, const csmByte* data, unsigned int size, float fade_in,
                      float fade_out)
{
    return model->add_motion(data, size, fade_in, fade_out);
}

API int fc_add_expression(Model* model, const csmByte* data, unsigned int size)
{
    return model->add_expression(data, size);
}

API void fc_start_motion(Model* model, int motion) { model->start_motion(motion); }

API void fc_stop_motions(Model* model) { model->stop_motions(); }

API int fc_motion_finished(Model* model) { return model->motion_finished(); }

API void fc_show_expression(Model* model, int channel, int expression)
{
    model->show(channel, expression);
}

API void fc_gaze(Model* model, float x, float y) { model->SetDragging(x, y); }

API void fc_reset_parameters(Model* model) { model->reset_parameters(); }

API void fc_reset_pose(Model* model) { model->reset_pose(); }

API void fc_reset_dynamics(Model* model) { model->reset_dynamics(); }

API int fc_advance(Model* model, float delta, float face, int flags, const Change* changes,
                   int count)
{
    return model->advance(delta, face, flags, changes, count);
}

API int fc_start_renderer(Model* model, int width, int height)
{
    blend_shaders = model->GetModel()->IsBlendModeEnabled();
    // One buffer holds at most 32 masks. Two keep small masks sharp.
    const auto* core = model->GetModel();
    const auto masked = [](const csmInt32* counts, csmInt32 size) {
        return static_cast<int>(std::count_if(counts, counts + size, [](int n) { return n > 0; }));
    };
    const int masks = std::max(masked(core->GetDrawableMaskCounts(), core->GetDrawableCount()),
                               masked(core->GetOffscreenMaskCounts(), core->GetOffscreenCount()));
    model->CreateRenderer(width, height, std::max(2, (masks + 31) / 32));
    if (!model->renderer()) return 0;
    model->renderer()->IsPremultipliedAlpha(false);
    // The Framework also queries the programs that load_shader left out.
    while (glGetError() != GL_NO_ERROR) {
    }
    return 1;
}

API void fc_texture(Model* model, int index, unsigned int texture)
{
    model->renderer()->BindTexture(index, texture);
}

// Null leaves the color to the model. A Part also sets its children.
API void fc_color(Model* model, int part, int index, const float* multiply, const float* screen)
{
    auto& colors = model->GetModel()->GetOverrideMultiplyAndScreenColor();
    const float none[3] = {0, 0, 0}, white[3] = {1, 1, 1};
    const float* m = multiply ? multiply : white;
    const float* s = screen ? screen : none;
    if (part) {
        colors.SetPartMultiplyColorEnabled(index, multiply != nullptr);
        colors.SetPartMultiplyColor(index, m[0], m[1], m[2]);
        colors.SetPartScreenColorEnabled(index, screen != nullptr);
        colors.SetPartScreenColor(index, s[0], s[1], s[2]);
    } else {
        colors.SetDrawableMultiplyColorEnabled(index, multiply != nullptr);
        colors.SetDrawableMultiplyColor(index, m[0], m[1], m[2]);
        colors.SetDrawableScreenColorEnabled(index, screen != nullptr);
        colors.SetDrawableScreenColor(index, s[0], s[1], s[2]);
    }
}

// Deform the meshes for the current parameters and Part opacities.
API void fc_deform(Model* model) { model->GetModel()->Update(); }

API void fc_draw(Model* model, const float* matrix)
{
    CubismMatrix44 projection;
    projection.SetMatrix(const_cast<csmFloat32*>(matrix));
    model->renderer()->SetMvpMatrix(&projection);
    model->renderer()->DrawModel();
}
