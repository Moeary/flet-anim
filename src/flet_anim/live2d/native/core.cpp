// Forward the public Cubism Core C API to a library chosen at run time. The
// proprietary Core is therefore neither linked into nor copied into the bridge.
#include "bridge.hpp"

#include <string>

// clang-format off
#define CORE_MODEL(X) \
    X(const int*, csmGetRenderOrders) \
    X(int, csmGetParameterCount) \
    X(const char**, csmGetParameterIds) \
    X(const csmParameterType*, csmGetParameterTypes) \
    X(const float*, csmGetParameterMinimumValues) \
    X(const float*, csmGetParameterMaximumValues) \
    X(const float*, csmGetParameterDefaultValues) \
    X(const int*, csmGetParameterRepeats) \
    X(int, csmGetPartCount) \
    X(const char**, csmGetPartIds) \
    X(const int*, csmGetPartParentPartIndices) \
    X(const int*, csmGetPartOffscreenIndices) \
    X(int, csmGetDrawableCount) \
    X(const char**, csmGetDrawableIds) \
    X(const csmFlags*, csmGetDrawableConstantFlags) \
    X(const csmFlags*, csmGetDrawableDynamicFlags) \
    X(const int*, csmGetDrawableBlendModes) \
    X(const int*, csmGetDrawableTextureIndices) \
    X(const float*, csmGetDrawableOpacities) \
    X(const int*, csmGetDrawableMaskCounts) \
    X(const int**, csmGetDrawableMasks) \
    X(const int*, csmGetDrawableVertexCounts) \
    X(const csmVector2**, csmGetDrawableVertexPositions) \
    X(const csmVector2**, csmGetDrawableVertexUvs) \
    X(const int*, csmGetDrawableIndexCounts) \
    X(const unsigned short**, csmGetDrawableIndices) \
    X(const csmVector4*, csmGetDrawableMultiplyColors) \
    X(const csmVector4*, csmGetDrawableScreenColors) \
    X(const int*, csmGetDrawableParentPartIndices) \
    X(int, csmGetOffscreenCount) \
    X(const int*, csmGetOffscreenBlendModes) \
    X(const float*, csmGetOffscreenOpacities) \
    X(const int*, csmGetOffscreenOwnerIndices) \
    X(const csmVector4*, csmGetOffscreenMultiplyColors) \
    X(const csmVector4*, csmGetOffscreenScreenColors) \
    X(const int*, csmGetOffscreenMaskCounts) \
    X(const int**, csmGetOffscreenMasks) \
    X(const csmFlags*, csmGetOffscreenConstantFlags)

#define CORE_OTHER(X) \
    X(csmVersion, csmGetVersion, (), ()) \
    X(csmMocVersion, csmGetLatestMocVersion, (), ()) \
    X(csmMocVersion, csmGetMocVersion, (const void* a, const unsigned int b), (a, b)) \
    X(int, csmHasMocConsistency, (void* a, const unsigned int b), (a, b)) \
    X(csmLogFunction, csmGetLogFunction, (), ()) \
    X(void, csmSetLogFunction, (csmLogFunction a), (a)) \
    X(csmMoc*, csmReviveMocInPlace, (void* a, const unsigned int b), (a, b)) \
    X(unsigned int, csmGetSizeofModel, (const csmMoc* a), (a)) \
    X(csmModel*, csmInitializeModelInPlace, (const csmMoc* a, void* b, const unsigned int c), (a, b, c)) \
    X(void, csmUpdateModel, (csmModel* a), (a)) \
    X(void, csmReadCanvasInfo, (const csmModel* a, csmVector2* b, csmVector2* c, float* d), (a, b, c, d)) \
    X(float*, csmGetParameterValues, (csmModel* a), (a)) \
    X(float*, csmGetPartOpacities, (csmModel* a), (a)) \
    X(void, csmResetDrawableDynamicFlags, (csmModel* a), (a))
// clang-format on

using namespace Live2D::Cubism::Core;

namespace {
#define SLOT(R, NAME, ...) decltype(&NAME) p_##NAME = nullptr;
CORE_MODEL(SLOT)
CORE_OTHER(SLOT)
#undef SLOT
}  // namespace

namespace Live2D { namespace Cubism { namespace Core {
extern "C" {
#define FORWARD(R, NAME) \
    R csmCallingConvention NAME(const csmModel* model) { return p_##NAME(model); }
CORE_MODEL(FORWARD)
#undef FORWARD
#define FORWARD(R, NAME, TYPES, ARGS) \
    R csmCallingConvention NAME TYPES { return p_##NAME ARGS; }
CORE_OTHER(FORWARD)
#undef FORWARD
}
}}}  // namespace Live2D::Cubism::Core

bool flet::open_core(Resolver resolve, std::string& missing)
{
#define LOAD(R, NAME, ...) \
    p_##NAME = reinterpret_cast<decltype(p_##NAME)>(resolve(#NAME)); \
    if (!p_##NAME) missing = #NAME;
    CORE_MODEL(LOAD)
    CORE_OTHER(LOAD)
#undef LOAD
    return missing.empty();
}
