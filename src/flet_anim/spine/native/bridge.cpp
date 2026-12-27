// Python sees flat data only. All Spine objects and the scratch buffers
// belong to one worker. Rebuild once per runtime family, never mix ABIs.
#include <spine/spine.h>
#include <algorithm>
#include <cmath>
#include <map>
#include <memory>
#include <stdexcept>
#include <string>
#include <vector>
#include <unordered_map>
#include <unordered_set>

#ifdef _WIN32
#define API extern "C" __declspec(dllexport)
#else
#define API extern "C" __attribute__((visibility("default")))
#endif

namespace spine {
SpineExtension *getDefaultExtension() {
    static DefaultSpineExtension instance;
    return &instance;
}
}

namespace {
using namespace spine;

// Spine 4.3 split each object into a pose and an applied pose and replaced most
// pointers with references. These helpers keep one bridge for every family.
#if FAMILY >= 43
template<class T> using Vector = Array<T>;
template<class T> T &arg(T *p) { return *p; }
template<class T> T *ptr(T &v) { return &v; }
spine::BonePose &local(Bone &b) { return b.getPose(); }
spine::BonePose &world(Bone &b) { return b.getAppliedPose(); }
spine::SlotPose &local(Slot &s) { return s.getPose(); }
spine::SlotPose &applied(Slot &s) { return s.getAppliedPose(); }
spine::BonePose &setup(BoneData &b) { return b.getSetupPose(); }
#else
template<class T> T *arg(T *p) { return p; }
template<class T> T *ptr(T *p) { return p; }
Bone &local(Bone &b) { return b; }
Bone &world(Bone &b) { return b; }
Slot &local(Slot &s) { return s; }
Slot &applied(Slot &s) { return s; }
BoneData &setup(BoneData &b) { return b; }
#endif

struct Loader final : TextureLoader {
    void load(AtlasPage &, const String &) override {}
    void unload(void *) override {}
};

// A metadata reader only needs the exported attachment names and types.
// Never resolve or upload regions here. Older spine-cpp versions compute UVs
// while reading and require nonzero dimensions even for a detached attachment.
#if FAMILY >= 43
struct InventoryLoader final : AttachmentLoader {
    RegionAttachment *newRegionAttachment(Skin &, const String &, const String &name,
                                           const String &, Sequence *sequence) override {
        return new RegionAttachment(name, sequence);
    }
    MeshAttachment *newMeshAttachment(Skin &, const String &, const String &name,
                                       const String &, Sequence *sequence) override {
        return new MeshAttachment(name, sequence);
    }
#define SIMPLE(T) T *new##T(Skin &, const String &, const String &name) override { return new T(name); }
    SIMPLE(BoundingBoxAttachment)
    SIMPLE(PathAttachment)
    SIMPLE(PointAttachment)
    SIMPLE(ClippingAttachment)
#undef SIMPLE
};
#else
struct InventoryLoader final : AtlasAttachmentLoader {
    InventoryLoader() : AtlasAttachmentLoader(nullptr) {}
#if FAMILY >= 41
    RegionAttachment *newRegionAttachment(Skin &, const String &name,
                                           const String &, Sequence *) override {
        return new RegionAttachment(name);
    }
    MeshAttachment *newMeshAttachment(Skin &, const String &name,
                                       const String &, Sequence *) override {
        return new MeshAttachment(name);
    }
#else
    template<class T> T *make(const String &name) {
        auto *item = new T(name);
        item->setRegionWidth(1);
        item->setRegionHeight(1);
        item->setRegionOriginalWidth(1);
        item->setRegionOriginalHeight(1);
        return item;
    }
    RegionAttachment *newRegionAttachment(Skin &, const String &name,
                                           const String &) override {
        return make<RegionAttachment>(name);
    }
    MeshAttachment *newMeshAttachment(Skin &, const String &name,
                                       const String &) override {
        auto *item = make<MeshAttachment>(name);
        item->setRegionU2(1);
        item->setRegionV2(1);
        return item;
    }
#endif
};
#endif

struct Vertex {
    float x, y, u, v;
    float r, g, b, a;
    float darkR, darkG, darkB;
};
struct SlotRange { const char *name; size_t first, end; int slot; };
struct Batch { int page, blend, first, count; };
struct Frame {
    const Vertex *vertices;
    const Batch *batches;
    int vertexCount, batchCount;
};
const char *text(const String &s) { return s.buffer() ? s.buffer() : ""; }

// Optional inspect API, independent of the ABI 2 playback entry points.
// Strings belong to the loaded skeleton. The caller copies the arrays before
// the next inspection. No pointer crosses the rendering process boundary.
struct BoneInfo {
    const char *name;
    int parent;
    float length, x, y, rotation, scaleX, scaleY, shearX, shearY;
};
struct SlotInfo { const char *name, *attachment; int bone, blend; };
struct AttachmentInfo { const char *name, *type, *path; int slot, skin; };
struct SetupInfo {
    const BoneInfo *bones;
    const SlotInfo *slots;
    const AttachmentInfo *attachments;
    int boneCount, slotCount, attachmentCount;
};
struct BoneFrame { float x, y, a, b, c, d; int active; };
struct SlotFrame {
    const char *attachment;
    int index, hidden, first, count;
};
struct PoseInfo {
    const BoneFrame *bones;
    const SlotFrame *order;
    int boneCount, slotCount;
};

// Optional control API, also independent of the ABI 2 playback entry points.
struct EventInfo {
    int type, track;
    const char *animation, *name, *text, *audio;
    float time, number, volume, balance;
    int integer;
};
struct ConstraintInfo { const char *name, *target; int kind; };
struct Shape { const char *slot, *name; int kind, first, count; float rotation; };
struct ShapeInfo { const Shape *shapes; const float *points; int shapeCount; };

struct Notice {
    int type, track;
    std::string animation, name, text, audio;
    float time, number, volume, balance;
    int integer;
};
struct Tint { float r = 1, g = 1, b = 1, a = 1, dr = 0, dg = 0, db = 0; bool dark = false; };
// Seven local transform values: x, y, rotation, scale x/y, shear x/y.
struct BoneEdit { int mask, mode; float value[7]; };
enum { EditSet, EditAdd, EditWorld };

// Numbered for both sides of the C interface. Never reorder.
enum Field {
    Mix, Softness, Bend, Compress, Stretch, MixRotate, MixX, MixY, MixScaleX, MixScaleY,
    MixShearY, Position, Spacing, Inertia, Strength, Damping, MassInverse, Wind, Gravity,
    Time, FieldCount
};
// Optional ABI 2 query. The buffers belong to Player and are copied by Python
// before the next command. There is no allocation or copy in the drawing loop.
struct LocalBone { const char *name; float values[7]; };
struct LocalSlot {
    const char *name, *attachment;
    const float *deform;
    int size, sequence, dark;
    float color[7];
};
struct LocalConstraint { const char *name; int kind, mask; float values[FieldCount]; };
struct LocalPose {
    const LocalBone *bones;
    const LocalSlot *slots;
    const LocalConstraint *constraints;
    int boneCount, slotCount, constraintCount;
};
enum Kind { Ik, Transform, Path, PhysicsKind, SliderKind };
struct Handle { int kind; void *object; const char *name, *target; };

#define FIELD(ID, NAME) case ID: if (write) c.set##NAME(value); else value = c.get##NAME(); return true;
#define FLAG(ID, NAME) case ID: if (write) c.set##NAME(value != 0); else value = c.get##NAME() ? 1.f : 0.f; return true;
#if FAMILY >= 43
#define VALUES(T) auto &c = static_cast<T *>(item.object)->getPose();
#else
#define VALUES(T) auto &c = *static_cast<T *>(item.object);
#endif
bool access(const Handle &item, int field, float &value, bool write) {
    if (item.kind == Ik) {
        VALUES(IkConstraint)
        switch (field) {
            FIELD(Mix, Mix) FIELD(Softness, Softness)
            FLAG(Compress, Compress) FLAG(Stretch, Stretch)
            case Bend:
                if (write) c.setBendDirection(value < 0 ? -1 : 1);
                else value = static_cast<float>(c.getBendDirection());
                return true;
        }
    } else if (item.kind == Transform) {
        VALUES(TransformConstraint)
        switch (field) {
#if FAMILY >= 40
            FIELD(MixRotate, MixRotate) FIELD(MixX, MixX) FIELD(MixY, MixY)
            FIELD(MixScaleX, MixScaleX) FIELD(MixScaleY, MixScaleY) FIELD(MixShearY, MixShearY)
#else
            FIELD(MixRotate, RotateMix) FIELD(MixX, TranslateMix)
            FIELD(MixScaleX, ScaleMix) FIELD(MixShearY, ShearMix)
#endif
        }
    } else if (item.kind == Path) {
        VALUES(PathConstraint)
        switch (field) {
            FIELD(Position, Position) FIELD(Spacing, Spacing)
#if FAMILY >= 40
            FIELD(MixRotate, MixRotate) FIELD(MixX, MixX) FIELD(MixY, MixY)
#else
            FIELD(MixRotate, RotateMix) FIELD(MixX, TranslateMix)
#endif
        }
#if FAMILY >= 42
    } else if (item.kind == PhysicsKind) {
        VALUES(PhysicsConstraint)
        switch (field) {
            FIELD(Mix, Mix) FIELD(Inertia, Inertia) FIELD(Strength, Strength)
            FIELD(Damping, Damping) FIELD(MassInverse, MassInverse)
            FIELD(Wind, Wind) FIELD(Gravity, Gravity)
        }
#endif
#if FAMILY >= 43
    } else if (item.kind == SliderKind) {
        VALUES(Slider)
        switch (field) { FIELD(Mix, Mix) FIELD(Time, Time) }
#endif
    }
    return false;
}
#undef FIELD
#undef FLAG
#undef VALUES

template<class T> void values(T &b, float *v, bool write) {
    if (write) {
        b.setX(v[0]); b.setY(v[1]); b.setRotation(v[2]);
        b.setScaleX(v[3]); b.setScaleY(v[4]); b.setShearX(v[5]); b.setShearY(v[6]);
    } else {
        v[0] = b.getX(); v[1] = b.getY(); v[2] = b.getRotation();
        v[3] = b.getScaleX(); v[4] = b.getScaleY(); v[5] = b.getShearX(); v[6] = b.getShearY();
    }
}

struct Listener final : AnimationStateListenerObject {
    std::vector<Notice> queue;
    bool muted = false;
    void callback(AnimationState *, EventType type, TrackEntry *entry, Event *event) override {
        // A host that never drains the queue must not grow it without limit.
        if (muted || type == EventType_Dispose || queue.size() >= 1024) return;
        // The enumeration order changed in 4.3. Report stable numbers instead.
        const int code = type == EventType_Start ? 0 : type == EventType_Interrupt ? 1
                       : type == EventType_End ? 2 : type == EventType_Complete ? 3 : 4;
        Notice n{code, entry->getTrackIndex(),
                 text(ptr(entry->getAnimation())->getName()), "", "", "", 0, 0, 1, 0, 0};
        if (event) {
            auto &data = const_cast<EventData &>(event->getData());
            n.name = text(data.getName());
            n.audio = text(data.getAudioPath());
            n.time = event->getTime();
            n.volume = event->getVolume();
            n.balance = event->getBalance();
#if FAMILY >= 43
            n.integer = event->getInt();
            n.number = event->getFloat();
            n.text = text(event->getString());
#else
            n.integer = event->getIntValue();
            n.number = event->getFloatValue();
            n.text = text(event->getStringValue());
#endif
        }
        queue.push_back(std::move(n));
    }
};

struct Player {
    Listener listener;
    Loader loader;
    InventoryLoader inventoryLoader;
    std::unique_ptr<Atlas> atlas;
    std::unique_ptr<SkeletonData> data;
    std::unique_ptr<Skin> custom;
    std::unique_ptr<Skeleton> skeleton;
    std::unique_ptr<AnimationStateData> mixes;
    std::unique_ptr<AnimationState> state;
    std::unordered_map<AtlasPage *, int> pageIds;
    std::vector<Vertex> vertices;
    std::vector<Batch> batches;
    std::vector<SlotRange> ranges;
    std::vector<BoneInfo> boneInfo;
    std::vector<SlotInfo> slotInfo;
    std::vector<AttachmentInfo> attachmentInfo;
    std::vector<BoneFrame> bonePose;
    std::vector<SlotFrame> slotPose;
    std::unordered_set<std::string> hidden;
    SkeletonClipping clip;
    Vector<float> scratch;
    std::string error;

    std::vector<Handle> constraints;
    std::map<int, BoneEdit> boneEdits;
    std::map<std::pair<int, int>, float> constraintEdits;
    std::map<int, std::string> attachments;
    std::map<int, Tint> tints;
    Tint tint;
    bool physics = true;
    std::vector<Notice> delivered;
    std::vector<EventInfo> eventInfo;
    std::vector<ConstraintInfo> constraintInfo;
    std::vector<Shape> shapes;
    std::vector<LocalBone> localBones;
    std::vector<LocalSlot> localSlots;
    std::vector<LocalConstraint> localConstraints;
    std::vector<float> points;

    void load(const char *source, int length, bool binary, const char *atlasText, int bytes) {
        atlas.reset(new Atlas(atlasText, bytes, "", &loader, true));
        auto &pages = atlas->getPages();
        if (!pages.size()) throw std::runtime_error("Empty atlas");
        for (size_t i = 0; i < pages.size(); ++i) {
            pageIds[pages[i]] = static_cast<int>(i);
            if (pages[i]->width <= 0 || pages[i]->height <= 0)
                throw std::runtime_error("Atlas pages must specify size");
        }
        if (binary) {
            SkeletonBinary reader(arg(atlas.get()));
            data.reset(reader.readSkeletonData(reinterpret_cast<const unsigned char *>(source), length));
            if (!data) throw std::runtime_error(text(reader.getError()));
        } else {
            SkeletonJson reader(arg(atlas.get()));
            data.reset(reader.readSkeletonData(source));
            if (!data) throw std::runtime_error(text(reader.getError()));
        }
        skeleton.reset(new Skeleton(arg(data.get())));
        mixes.reset(new AnimationStateData(arg(data.get())));
        state.reset(new AnimationState(arg(mixes.get())));
        state->setListener(&listener);
        collectConstraints();
        pose(0, true);
    }

    template<class List> void collect(int kind, List &list) {
        for (size_t i = 0; i < list.size(); ++i) addConstraint(kind, *list[i]);
    }
    template<class T> void addConstraint(int kind, T &c) {
        constraints.push_back({kind, &c, text(c.getData().getName()), target(c)});
    }
    template<class T> const char *target(T &) { return ""; }
    const char *target(IkConstraint &c) { return text(ptr(c.getTarget())->getData().getName()); }
    void collectConstraints() {
#if FAMILY >= 43
        auto &all = skeleton->getConstraints();
        for (size_t i = 0; i < all.size(); ++i) {
            if (auto *ik = dynamic_cast<IkConstraint *>(all[i])) addConstraint(Ik, *ik);
            else if (auto *t = dynamic_cast<TransformConstraint *>(all[i])) addConstraint(Transform, *t);
            else if (auto *path = dynamic_cast<PathConstraint *>(all[i])) addConstraint(Path, *path);
            else if (auto *ph = dynamic_cast<PhysicsConstraint *>(all[i])) addConstraint(PhysicsKind, *ph);
            else if (auto *slider = dynamic_cast<Slider *>(all[i])) addConstraint(SliderKind, *slider);
        }
#else
        collect(Ik, skeleton->getIkConstraints());
        collect(Transform, skeleton->getTransformConstraints());
        collect(Path, skeleton->getPathConstraints());
#if FAMILY >= 42
        collect(PhysicsKind, skeleton->getPhysicsConstraints());
#endif
#endif
    }

    void setupPose() {
#if FAMILY >= 43
        skeleton->setupPose();
#else
        skeleton->setToSetupPose();
#endif
    }
    void setupSlots() {
#if FAMILY >= 43
        skeleton->setupPoseSlots();
#else
        skeleton->setSlotsToSetupPose();
#endif
    }
    TrackEntry *track(int index) {
        // Some families index this vector without checking its length.
        if (index < 0 || static_cast<size_t>(index) >= state->getTracks().size()) return nullptr;
        return state->getTracks()[index];
    }
    TrackEntry *start(int index, const char *name, bool loop) {
        auto *entry = ptr(state->setAnimation(index, arg(animation(name)), loop));
        // Recycled entries can keep an overlay's blend (3.8) or direction (4.0).
#if FAMILY >= 43
        entry->setAdditive(false);
#else
        entry->setMixBlend(MixBlend_Replace);
#endif
#if FAMILY >= 40
        entry->setReverse(false);
#endif
        return entry;
    }
    Animation *animation(const char *name) {
        auto *found = data->findAnimation(name);
        if (!found) throw std::runtime_error("Unknown animation");
        return found;
    }
    int slotIndex(const char *name) {
        auto *slot = data->findSlot(name);
        if (!slot) throw std::runtime_error("Unknown slot");
        return slot->getIndex();
    }
    void useSkin(Skin *skin) {
        skeleton->setSkin(skin);
        setupSlots();
        pose(0, true);
    }
    void updateWorld(bool reset, bool preview = false) {
#if FAMILY >= 42
        skeleton->updateWorldTransform(preview ? Physics_Pose : reset ? Physics_Reset
                                       : physics ? Physics_Update : Physics_None);
#else
        skeleton->updateWorldTransform();
#endif
    }

    void pose(float delta, bool reset = false) {
#if FAMILY != 41
        skeleton->update(delta);
#endif
        state->update(delta);
        // Additive tracks add to whatever is there. Bones that no lower track
        // keys would drift further on each frame without a fresh setup pose.
        auto &tracks = state->getTracks();
        for (size_t i = 0; i < tracks.size(); ++i) {
#if FAMILY >= 43
            if (!tracks[i] || !tracks[i]->getAdditive()) continue;
            skeleton->setupPoseBones();
#else
            if (!tracks[i] || tracks[i]->getMixBlend() != MixBlend_Add) continue;
            skeleton->setBonesToSetupPose();
#endif
            break;
        }
        state->apply(*skeleton);
        for (auto &item : attachments) {
            Slot &slot = *skeleton->getSlots()[item.first];
            auto *a = item.second.empty() ? nullptr
                      : skeleton->getAttachment(item.first, String(item.second.c_str()));
            // A skin may lack the replacement. Keep the animated attachment then.
            if (a || item.second.empty()) local(slot).setAttachment(a);
        }
        // Animations only write the properties they key. Put the local values
        // back after computing the world pose so that edits never accumulate.
        std::vector<std::pair<int, BoneEdit>> bones;
        std::vector<std::pair<const std::pair<int, int> *, float>> fields;
        for (auto &item : constraintEdits) {
            float before = 0, after = item.second;
            access(constraints[item.first.first], item.first.second, before, false);
            fields.push_back({&item.first, before});
            access(constraints[item.first.first], item.first.second, after, true);
        }
        bool previewed = false;
        for (auto &item : boneEdits) {
            auto &edit = item.second;
            Bone &bone = *skeleton->getBones()[item.first];
            BoneEdit before{0, 0, {}};
            values(local(bone), before.value, false);
            BoneEdit after = before;
            float goal[7];
            std::copy(edit.value, edit.value + 7, goal);
            if (edit.mode == EditWorld && bone.getParent()) {
                if (!previewed) updateWorld(reset, true);
                previewed = true;
                world(*bone.getParent()).worldToLocal(edit.value[0], edit.value[1], goal[0], goal[1]);
            } else if (edit.mode == EditWorld) {
                goal[0] -= skeleton->getX();
                goal[1] -= skeleton->getY();
            }
            for (int i = 0; i < 7; ++i) {
                if (!(edit.mask & (1 << i))) continue;
                if (edit.mode != EditAdd) after.value[i] = goal[i];
                else if (i == 3 || i == 4) after.value[i] *= goal[i];
                else after.value[i] += goal[i];
            }
            bones.push_back({item.first, before});
            values(local(bone), after.value, true);
        }
        updateWorld(reset);
        for (auto &item : bones) values(local(*skeleton->getBones()[item.first]), item.second.value, true);
        for (auto &item : fields)
            access(constraints[item.first->first], item.first->second, item.second, true);
    }

    template<class T>
    void append(Slot &slot, T &a, float *xy, size_t size, unsigned short *tri, size_t count) {
#if FAMILY >= 43
        auto &sequence = a.getSequence();
        const int frame = sequence.resolveIndex(applied(slot));
        auto *region = static_cast<AtlasRegion *>(sequence.getRegion(frame));
        auto *owner = region ? region->getPage() : nullptr;
        auto &uvs = sequence.getUVs(frame);
#else
#if FAMILY >= 41
        auto *region = static_cast<AtlasRegion *>(a.getRegion());
#else
        auto *region = static_cast<AtlasRegion *>(a.getRendererObject());
#endif
        auto *owner = region ? region->page : nullptr;
        auto &uvs = a.getUVs();
#endif
        if (!owner || !pageIds.count(owner)) return;
        const int page = pageIds.at(owner);
        const int blend = static_cast<int>(slot.getData().getBlendMode());
        float *uv = uvs.buffer();
        if (uvs.size() < size) throw std::runtime_error("Missing mesh UVs");
        if (clip.isClipping()) {
            clip.clipTriangles(xy, tri, count, uv, 2);
            xy = clip.getClippedVertices().buffer();
            uv = clip.getClippedUVs().buffer();
            tri = clip.getClippedTriangles().buffer();
            size = clip.getClippedVertices().size();
            count = clip.getClippedTriangles().size();
        }
        if (count < 3) return;
        auto &look = applied(slot);
        const Color &s = look.getColor(), &t = a.getColor(), &g = skeleton->getColor();
        Tint c;
        auto own = tints.find(slot.getData().getIndex());
        if (own != tints.end()) c = own->second;
        const float r = g.r*s.r*t.r*c.r*tint.r, green = g.g*s.g*t.g*c.g*tint.g;
        const float b = g.b*s.b*t.b*c.b*tint.b, alpha = g.a*s.a*t.a*c.a*tint.a;
        if (alpha <= 0) return;
        float dr = 0, dg = 0, db = 0;
        if (c.dark || tint.dark) {
            const Tint &d = c.dark ? c : tint;
            dr = d.dr; dg = d.dg; db = d.db;
        } else if (look.hasDarkColor()) {
            auto &d = look.getDarkColor();
            dr = d.r; dg = d.g; db = d.b;
        }
        if (batches.empty() || batches.back().page != page || batches.back().blend != blend)
            batches.push_back({page, blend, static_cast<int>(vertices.size()), 0});
        for (size_t i = 0; i < count; ++i) {
            const size_t k = 2u * tri[i];
            if (k + 1 >= size) throw std::runtime_error("Invalid mesh index");
            vertices.push_back({xy[k], xy[k+1], uv[k], uv[k+1], r, green, b, alpha, dr, dg, db});
        }
        batches.back().count += static_cast<int>(count);
    }

    void vertexWorld(Slot &slot, VertexAttachment &a, size_t n) {
        scratch.setSize(n, 0.f);
#if FAMILY >= 43
        a.computeWorldVertices(*skeleton, slot, 0, n, scratch, 0, 2);
#else
        a.computeWorldVertices(slot, 0, n, scratch, 0, 2);
#endif
    }
    Vector<Slot *> &order() {
#if FAMILY >= 43
        return skeleton->getDrawOrder().getAppliedPose();
#else
        return skeleton->getDrawOrder();
#endif
    }

    void mesh(Frame &out) {
        vertices.clear();
        batches.clear();
        ranges.clear();
        auto &order = this->order();
        for (size_t i = 0; i < order.size(); ++i) {
            Slot &slot = *order[i];
            Attachment *a = applied(slot).getAttachment();
            auto *name = text(slot.getData().getName());
            size_t first = vertices.size();
            if (hidden.count(name)) a = nullptr;
            if (a && slot.getBone().isActive()) {
                if (auto *mask = dynamic_cast<ClippingAttachment *>(a)) {
#if FAMILY >= 43
                    clip.clipStart(*skeleton, slot, mask);
#else
                    clip.clipStart(slot, mask);
#endif
                    continue;
                }
                if (auto *quad = dynamic_cast<RegionAttachment *>(a)) {
                    float corners[8];
                    unsigned short indices[] = {0,1,2,2,3,0};
#if FAMILY >= 43
                    quad->computeWorldVertices(slot, quad->getOffsets(applied(slot)).buffer(), corners, 0, 2);
#elif FAMILY >= 41
                    quad->computeWorldVertices(slot, corners, 0, 2);
#else
                    quad->computeWorldVertices(slot.getBone(), corners, 0, 2);
#endif
                    append(slot, *quad, corners, 8, indices, 6);
                } else if (auto *mesh = dynamic_cast<MeshAttachment *>(a)) {
                    const auto n = mesh->getWorldVerticesLength();
                    vertexWorld(slot, *mesh, n);
                    auto &indices = mesh->getTriangles();
                    append(slot, *mesh, scratch.buffer(), n, indices.buffer(), indices.size());
                }
            }
            if (first != vertices.size()) ranges.push_back({name, first, vertices.size(), slot.getData().getIndex()});
            clip.clipEnd(slot);
        }
        clip.clipEnd();
        out = {vertices.data(), batches.data(), static_cast<int>(vertices.size()),
               static_cast<int>(batches.size())};
    }
};

template<class Func> int attempt(Player *p, Func fn) noexcept {
    try { fn(); return 1; }
    catch (const std::exception &e) { p->error = e.what(); }
    catch (...) { p->error = "Unknown spine-cpp error"; }
    return 0;
}
} // namespace

API int fs_version() { return 200 + FAMILY; }
API Player *fs_create() {
#if FAMILY >= 43
    Bone::setYDown(false);  // This family defaults to screen coordinates.
#endif
    try { return new Player(); } catch (...) { return nullptr; }
}
API void fs_destroy(Player *p) { delete p; }
API const char *fs_error(Player *p) { return p->error.c_str(); }
API int fs_load(Player *p, const char *src, int length, int binary, const char *atlas, int bytes) {
    return attempt(p, [&] { p->load(src, length, binary != 0, atlas, bytes); });
}
API int fs_frame(Player *p, float dt, Frame *out) {
    return attempt(p, [&] { p->pose(dt); p->mesh(*out); });
}
API int fs_inspect_version() { return 1; }

// Use only on a fresh Player. No atlas, textures, Skeleton or animation
// state are created. Reading and playback have separate lifetimes.
API int fs_inspect_source(Player *p, const char *src, int length, int binary) {
    return attempt(p, [&] {
        if (p->data || !src || length <= 0) throw std::runtime_error("Invalid inventory request");
        if (binary) {
            SkeletonBinary reader(arg(static_cast<AttachmentLoader *>(&p->inventoryLoader)));
            p->data.reset(reader.readSkeletonData(reinterpret_cast<const unsigned char *>(src), length));
            if (!p->data) throw std::runtime_error(text(reader.getError()));
        } else {
            SkeletonJson reader(arg(static_cast<AttachmentLoader *>(&p->inventoryLoader)));
            p->data.reset(reader.readSkeletonData(src));
            if (!p->data) throw std::runtime_error(text(reader.getError()));
        }
    });
}

API int fs_inspect_setup(Player *p, SetupInfo *out) {
    return attempt(p, [&] {
        auto &bones = p->data->getBones();
        auto &slots = p->data->getSlots();
        auto &skins = p->data->getSkins();
        p->boneInfo.clear();
        p->slotInfo.clear();
        p->attachmentInfo.clear();
        for (size_t i = 0; i < bones.size(); ++i) {
            auto &b = *bones[i];
            auto *parent = b.getParent();
            auto &v = setup(b);
            p->boneInfo.push_back({text(b.getName()), parent ? parent->getIndex() : -1,
                                   b.getLength(), v.getX(), v.getY(), v.getRotation(),
                                   v.getScaleX(), v.getScaleY(), v.getShearX(), v.getShearY()});
        }
        for (size_t i = 0; i < slots.size(); ++i) {
            auto &s = *slots[i];
            p->slotInfo.push_back({text(s.getName()), text(s.getAttachmentName()),
                                   s.getBoneData().getIndex(), static_cast<int>(s.getBlendMode())});
        }
        for (size_t i = 0; i < skins.size(); ++i) {
            auto entries = skins[i]->getAttachments();
            while (entries.hasNext()) {
                auto &e = entries.next();
                auto *a = e._attachment;
                const char *type = "other", *path = "";
                if (auto *region = dynamic_cast<RegionAttachment *>(a)) {
                    type = "region";
                    path = text(region->getPath());
                } else if (auto *mesh = dynamic_cast<MeshAttachment *>(a)) {
                    type = "mesh";
                    path = text(mesh->getPath());
                } else if (dynamic_cast<ClippingAttachment *>(a)) type = "clipping";
                else if (dynamic_cast<BoundingBoxAttachment *>(a)) type = "boundingbox";
                else if (dynamic_cast<PathAttachment *>(a)) type = "path";
                else if (dynamic_cast<PointAttachment *>(a)) type = "point";
#if FAMILY >= 43
                const String &label = e._placeholder;
#else
                const String &label = e._name;
#endif
                p->attachmentInfo.push_back({text(label), type, path,
                                            static_cast<int>(e._slotIndex), static_cast<int>(i)});
            }
        }
        *out = {p->boneInfo.data(), p->slotInfo.data(), p->attachmentInfo.data(),
                static_cast<int>(p->boneInfo.size()), static_cast<int>(p->slotInfo.size()),
                static_cast<int>(p->attachmentInfo.size())};
    });
}

// Unprojected inputs to the skeleton. pose() restores temporary bone and
// constraint controls after updating the world matrices. Read those inputs
// without replaying a frame, advancing physics or triggering any events.
API int fs_local_pose(Player *p, LocalPose *out) {
    return attempt(p, [&] {
        auto &bones = p->skeleton->getBones();
        auto &order = p->order();
        p->localBones.clear();
        p->localSlots.clear();
        p->localConstraints.clear();
        for (size_t i = 0; i < bones.size(); ++i) {
            LocalBone row{text(bones[i]->getData().getName()), {}};
            values(local(*bones[i]), row.values, false);
            p->localBones.push_back(row);
        }
        for (size_t i = 0; i < order.size(); ++i) {
            Slot &slot = *order[i];
            auto &s = local(slot);
            auto *a = s.getAttachment();
            auto &color = s.getColor();
            auto &deform = s.getDeform();
            LocalSlot row{text(slot.getData().getName()), a ? text(a->getName()) : nullptr,
                          deform.size() ? deform.buffer() : nullptr, static_cast<int>(deform.size()),
                          -1, 0, {color.r, color.g, color.b, color.a}};
#if FAMILY >= 41
            row.sequence = s.getSequenceIndex();
#endif
            if (s.hasDarkColor()) {
                auto &d = s.getDarkColor();
                row.dark = 1;
                row.color[4] = d.r;
                row.color[5] = d.g;
                row.color[6] = d.b;
            }
            p->localSlots.push_back(row);
        }
        for (auto &c : p->constraints) {
            LocalConstraint row{c.name, c.kind, 0, {}};
            for (int field = 0; field < FieldCount; ++field)
                if (access(c, field, row.values[field], false)) row.mask |= (1 << field);
            p->localConstraints.push_back(row);
        }
        *out = {p->localBones.data(), p->localSlots.data(), p->localConstraints.data(),
                static_cast<int>(p->localBones.size()), static_cast<int>(p->localSlots.size()),
                static_cast<int>(p->localConstraints.size())};
    });
}

API int fs_inspect_pose(Player *p, PoseInfo *out) {
    return attempt(p, [&] {
        auto &bones = p->skeleton->getBones();
        auto &order = p->order();
        p->bonePose.clear();
        p->slotPose.clear();
        for (size_t i = 0; i < bones.size(); ++i) {
            auto &b = world(*bones[i]);
            p->bonePose.push_back({b.getWorldX(), b.getWorldY(), b.getA(), b.getB(),
                                   b.getC(), b.getD(), bones[i]->isActive() ? 1 : 0});
        }
        // The ranges produced by mesh() are a subsequence of draw order.
        size_t next = 0;
        for (size_t i = 0; i < order.size(); ++i) {
            auto &s = *order[i];
            auto *a = applied(s).getAttachment();
            int index = s.getData().getIndex();
            int first = 0, count = 0;
            if (next < p->ranges.size() && p->ranges[next].slot == index) {
                const auto &r = p->ranges[next++];
                first = static_cast<int>(r.first);
                count = static_cast<int>(r.end - r.first);
            }
            p->slotPose.push_back({a ? text(a->getName()) : "", index,
                                   p->hidden.count(text(s.getData().getName())) ? 1 : 0, first, count});
        }
        *out = {p->bonePose.data(), p->slotPose.data(),
                static_cast<int>(p->bonePose.size()), static_cast<int>(p->slotPose.size())};
    });
}

API int fs_slots(Player *p) { return static_cast<int>(p->skeleton->getSlots().size()); }
API const char *fs_slot(Player *p, int i) { return text(p->skeleton->getSlots()[i]->getData().getName()); }
API int fs_slot_visible(Player *p, const char *name, int visible) {
    return attempt(p, [&] {
        if (visible) p->hidden.erase(name);
        else p->hidden.insert(name);
    });
}
// Geometry hit test in draw order, including clipping. Does not sample alpha.
API const char *fs_hit(Player *p, float x, float y) {
    auto cross = [=](const Vertex &a, const Vertex &b) {
        return (a.x - x) * (b.y - y) - (a.y - y) * (b.x - x);
    };
    for (auto it = p->ranges.rbegin(); it != p->ranges.rend(); ++it) {
        for (size_t i = it->first; i + 2 < it->end; i += 3) {
            const Vertex *v = p->vertices.data() + i;
            float a = cross(v[0],v[1]), b = cross(v[1],v[2]), c = cross(v[2],v[0]);
            if (std::abs(a+b+c) < 1.e-7f) continue;
            if ((a >= 0 && b >= 0 && c >= 0) || (a <= 0 && b <= 0 && c <= 0))
                return it->name;
        }
    }
    return "";
}
API int fs_pages(Player *p) { return static_cast<int>(p->atlas->getPages().size()); }
API const char *fs_page(Player *p, int i) { return text(p->atlas->getPages()[i]->name); }
API int fs_pma(Player *p, int i) {
#if FAMILY >= 40
    return p->atlas->getPages()[i]->pma;
#else
    return 0;
#endif
}
API int fs_animations(Player *p) { return static_cast<int>(p->data->getAnimations().size()); }
API const char *fs_animation(Player *p, int i) { return text(p->data->getAnimations()[i]->getName()); }
API float fs_duration(Player *p, int i) { return p->data->getAnimations()[i]->getDuration(); }
API int fs_skins(Player *p) { return static_cast<int>(p->data->getSkins().size()); }
API const char *fs_skin(Player *p, int i) { return text(p->data->getSkins()[i]->getName()); }
API int fs_set_skin(Player *p, const char *name) {
    return attempt(p, [&] {
        auto *skin = p->data->findSkin(name);
        if (!skin) throw std::runtime_error("Unknown skin");
        p->useSkin(skin);
        p->custom.reset();
    });
}
API int fs_play(Player *p, const char *name, int loop) {
    return attempt(p, [&] {
        p->animation(name);  // Keep the current track if the name is unknown.
        p->state->clearTracks();
        p->setupPose();
        p->start(0, name, loop != 0);
        p->pose(0, true);
    });
}
// Keep overlay tracks alive when the base motion changes. The official
// runtime interpolates bones and attachments before computing the mesh.
API int fs_mix(Player *p, const char *name, int loop, int track, float mix, float alpha) {
    return attempt(p, [&] {
        if (track < 0 || track > 31 || !std::isfinite(mix) || mix < 0 ||
            !std::isfinite(alpha) || alpha < 0 || alpha > 1)
            throw std::runtime_error("Invalid Spine track arguments");
        p->animation(name);
        if (mix == 0) {
            p->state->clearTrack(track);
            p->setupPose();
        }
        auto *entry = p->start(track, name, loop != 0);
        entry->setMixDuration(mix);
        entry->setAlpha(alpha);
        p->pose(0);
    });
}
API int fs_clear_overlay(Player *p, int track, float mix) {
    return attempt(p, [&] {
        if (track < 1 || track > 31 || !std::isfinite(mix) || mix < 0)
            throw std::runtime_error("Invalid Spine overlay arguments");
        if (mix > 0) {
            p->state->setEmptyAnimation(track, mix);
        } else {
            p->state->clearTrack(track);
            p->setupPose();
        }
        p->pose(0);
    });
}
// Optional ABI 2 extension. Validate the complete request before moving any track.
API int fs_seek_tracks(Player *p, float seconds, const int *tracks, const float *times, int count) {
    return attempt(p, [&] {
        auto *entry = p->track(0);
        if (!entry) throw std::runtime_error("No animation selected");
        if (!std::isfinite(seconds) || seconds < 0 || count < 0 || count > 31 ||
            (count && (!tracks || !times)))
            throw std::runtime_error("Invalid Spine seek arguments");
        for (int i = 0; i < count; ++i) {
            if (tracks[i] < 1 || tracks[i] > 31 || !p->track(tracks[i]) ||
                !std::isfinite(times[i]) || times[i] < 0)
                throw std::runtime_error("Invalid overlay track or time");
        }
        p->setupPose();
        entry->setTrackTime(seconds);
        if (count) entry->resetRotationDirections();
        for (int i = 0; i < count; ++i) {
            auto *overlay = p->track(tracks[i]);
            // Blended rotations remember prior turns. Scrubbing is absolute.
            overlay->resetRotationDirections();
            overlay->setTrackTime(times[i]);
        }
        // Scrubbing jumps over a range. Only playback reports keyed events.
        struct Quiet {
            bool &flag;
            explicit Quiet(bool &f) : flag(f) { flag = true; }
            ~Quiet() { flag = false; }
        } quiet(p->listener.muted);
        p->pose(0, true);
    });
}

API int fs_seek(Player *p, float seconds) {
    return fs_seek_tracks(p, seconds, nullptr, nullptr, 0);
}

// Control API. Every edit is sticky: the bridge applies it after the animation
// on each frame until the caller clears it.
API int fs_control_version() { return 1; }

// Notices queued since the last call. The pointers stay valid until the next one.
API int fs_events(Player *p, const EventInfo **out) {
    p->delivered.clear();
    p->delivered.swap(p->listener.queue);
    p->eventInfo.clear();
    for (auto &n : p->delivered)
        p->eventInfo.push_back({n.type, n.track, n.animation.c_str(), n.name.c_str(), n.text.c_str(),
                                n.audio.c_str(), n.time, n.number, n.volume, n.balance, n.integer});
    *out = p->eventInfo.data();
    return static_cast<int>(p->eventInfo.size());
}
API int fs_event_names(Player *p) { return static_cast<int>(p->data->getEvents().size()); }
API const char *fs_event_name(Player *p, int i) { return text(p->data->getEvents()[i]->getName()); }
API int fs_constraints(Player *p, const ConstraintInfo **out) {
    p->constraintInfo.clear();
    for (auto &c : p->constraints) p->constraintInfo.push_back({c.name, c.target, c.kind});
    *out = p->constraintInfo.data();
    return static_cast<int>(p->constraintInfo.size());
}
API int fs_constraint_set(Player *p, int index, int field, int enabled, float value) {
    return attempt(p, [&] {
        float current = 0;
        if (index < 0 || static_cast<size_t>(index) >= p->constraints.size() || !std::isfinite(value) ||
            !access(p->constraints[index], field, current, false))
            throw std::runtime_error("This constraint has no such value");
        if (enabled) p->constraintEdits[{index, field}] = value;
        else p->constraintEdits.erase({index, field});
    });
}
API int fs_bone_set(Player *p, const char *name, int mask, int mode, const float *v) {
    return attempt(p, [&] {
        auto *bone = p->data->findBone(name);
        if (!bone) throw std::runtime_error("Unknown bone");
        if (!mask) { p->boneEdits.erase(bone->getIndex()); return; }
        BoneEdit edit{mask, mode, {}};
        for (int i = 0; i < 7; ++i) {
            if (!std::isfinite(v[i])) throw std::runtime_error("Bone values must be finite");
            edit.value[i] = v[i];
        }
        p->boneEdits[bone->getIndex()] = edit;
    });
}
// A null name returns the slot to its animation. An empty name shows nothing.
API int fs_attach(Player *p, const char *slot, const char *name) {
    return attempt(p, [&] {
        const int index = p->slotIndex(slot);
        if (!name) {
            if (!p->attachments.erase(index)) return;
            const String &original = p->data->getSlots()[index]->getAttachmentName();
            local(*p->skeleton->getSlots()[index]).setAttachment(p->skeleton->getAttachment(index, original));
            return;
        }
        if (*name && !p->skeleton->getAttachment(index, String(name)))
            throw std::runtime_error("The current skin has no such attachment");
        p->attachments[index] = name;
    });
}
// Seven factors: light RGBA and dark RGB. A null slot tints the whole skeleton.
API int fs_tint(Player *p, const char *slot, const float *v, int dark) {
    return attempt(p, [&] {
        Tint value;
        if (v) value = {v[0], v[1], v[2], v[3], v[4], v[5], v[6], dark != 0};
        if (!slot) p->tint = value;
        else if (v) p->tints[p->slotIndex(slot)] = value;
        else p->tints.erase(p->slotIndex(slot));
    });
}
// Combine skins in order. Later entries replace earlier attachments.
API int fs_compose_skin(Player *p, const char **names, int count) {
    return attempt(p, [&] {
        std::unique_ptr<Skin> mixed(new Skin("flet-anim"));
        for (int i = 0; i < count; ++i) {
            auto *skin = p->data->findSkin(names[i]);
            if (!skin) throw std::runtime_error("Unknown skin");
            mixed->addSkin(arg(skin));
        }
        p->useSkin(mixed.get());
        p->custom.swap(mixed);
    });
}
enum TrackField { Speed, Alpha, Reverse, Additive, ShortestRotation };
API int fs_track_set(Player *p, int track, int field, float value) {
    return attempt(p, [&] {
        auto *entry = p->track(track);
        if (!entry) throw std::runtime_error("No animation on this track");
        if (!std::isfinite(value)) throw std::runtime_error("Track values must be finite");
        if (field == Speed) entry->setTimeScale(value);
        else if (field == Alpha) entry->setAlpha(value);
#if FAMILY >= 43
        else if (field == Additive) entry->setAdditive(value != 0);
#else
        else if (field == Additive) entry->setMixBlend(value != 0 ? MixBlend_Add : MixBlend_Replace);
#endif
#if FAMILY >= 40
        else if (field == Reverse) entry->setReverse(value != 0);
#endif
#if FAMILY >= 41
        else if (field == ShortestRotation) entry->setShortestRotation(value != 0);
#endif
        else throw std::runtime_error("This Spine version has no such track option");
    });
}
API int fs_physics(Player *p, int enabled, int reset) {
    return attempt(p, [&] {
        p->physics = enabled != 0;
        if (reset) p->pose(0, true);
    });
}
API int fs_physics_move(Player *p, float x, float y) {
    return attempt(p, [&] {
#if FAMILY >= 42
        p->skeleton->physicsTranslate(x, y);
#else
        (void) x; (void) y;
        throw std::runtime_error("Physics needs a Spine 4.2 or newer skeleton");
#endif
    });
}
// Bounding boxes and points in front-to-back order for the current pose.
API int fs_shapes(Player *p, ShapeInfo *out) {
    return attempt(p, [&] {
        p->shapes.clear();
        p->points.clear();
        auto &order = p->order();
        for (size_t i = order.size(); i-- > 0;) {
            Slot &slot = *order[i];
            auto *a = applied(slot).getAttachment();
            auto *name = text(slot.getData().getName());
            if (!a || !slot.getBone().isActive() || p->hidden.count(name)) continue;
            const int first = static_cast<int>(p->points.size() / 2);
            if (auto *box = dynamic_cast<BoundingBoxAttachment *>(a)) {
                const size_t n = box->getWorldVerticesLength();
                p->vertexWorld(slot, *box, n);
                p->points.insert(p->points.end(), p->scratch.buffer(), p->scratch.buffer() + n);
                p->shapes.push_back({name, text(a->getName()), 0, first, static_cast<int>(n / 2), 0});
            } else if (auto *point = dynamic_cast<PointAttachment *>(a)) {
                float x = 0, y = 0;
                point->computeWorldPosition(world(slot.getBone()), x, y);
                p->points.push_back(x);
                p->points.push_back(y);
                p->shapes.push_back({name, text(a->getName()), 1, first, 1,
                                     point->computeWorldRotation(world(slot.getBone()))});
            }
        }
        *out = {p->shapes.data(), p->points.data(), static_cast<int>(p->shapes.size())};
    });
}
