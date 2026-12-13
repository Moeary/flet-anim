// Python sees flat data only. All Spine objects and the scratch buffers
// belong to one worker. Rebuild once per runtime family, never mix ABIs.
#include <spine/spine.h>
#include <cmath>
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
struct Loader final : TextureLoader {
    void load(AtlasPage &, const String &) override {}
    void unload(void *) override {}
};

// A metadata reader only needs the exported attachment names and types.
// Never resolve or upload regions here. Older spine-cpp versions compute UVs
// while reading and require nonzero dimensions even for a detached attachment.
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
struct BonePose { float x, y, a, b, c, d; int active; };
struct SlotPose {
    const char *attachment;
    int index, hidden, first, count;
};
struct PoseInfo {
    const BonePose *bones;
    const SlotPose *order;
    int boneCount, slotCount;
};

struct Player {
    Loader loader;
    InventoryLoader inventoryLoader;
    std::unique_ptr<Atlas> atlas;
    std::unique_ptr<SkeletonData> data;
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
    std::vector<BonePose> bonePose;
    std::vector<SlotPose> slotPose;
    std::unordered_set<std::string> hidden;
    SkeletonClipping clip;
    Vector<float> world;
    std::string error;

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
            SkeletonBinary reader(atlas.get());
            data.reset(reader.readSkeletonData(reinterpret_cast<const unsigned char *>(source), length));
            if (!data) throw std::runtime_error(text(reader.getError()));
        } else {
            SkeletonJson reader(atlas.get());
            data.reset(reader.readSkeletonData(source));
            if (!data) throw std::runtime_error(text(reader.getError()));
        }
        skeleton.reset(new Skeleton(data.get()));
        mixes.reset(new AnimationStateData(data.get()));
        state.reset(new AnimationState(mixes.get()));
        pose(0, true);
    }

    void pose(float delta, bool reset = false) {
#if FAMILY != 41
        skeleton->update(delta);
#endif
        state->update(delta);
        state->apply(*skeleton);
#if FAMILY >= 42
        skeleton->updateWorldTransform(reset ? Physics_Reset : Physics_Update);
#else
        skeleton->updateWorldTransform();
#endif
    }

    template<class T>
    void append(Slot &slot, T &a, float *xy, size_t size, unsigned short *tri, size_t count) {
#if FAMILY >= 41
        auto *region = static_cast<AtlasRegion *>(a.getRegion());
#else
        auto *region = static_cast<AtlasRegion *>(a.getRendererObject());
#endif
        if (!region || !pageIds.count(region->page)) return;
        const int page = pageIds.at(region->page);
        const int blend = static_cast<int>(slot.getData().getBlendMode());
        auto &uvs = a.getUVs();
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
        const Color &s = slot.getColor(), &t = a.getColor(), &g = skeleton->getColor();
        const float r = g.r*s.r*t.r, green = g.g*s.g*t.g, b = g.b*s.b*t.b, alpha = g.a*s.a*t.a;
        if (alpha <= 0) return;
        float dr = 0, dg = 0, db = 0;
        if (slot.hasDarkColor()) {
            auto &d = slot.getDarkColor();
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

    void mesh(Frame &out) {
        vertices.clear();
        batches.clear();
        ranges.clear();
        auto &order = skeleton->getDrawOrder();
        for (size_t i = 0; i < order.size(); ++i) {
            Slot &slot = *order[i];
            Attachment *a = slot.getAttachment();
            auto *name = text(slot.getData().getName());
            size_t first = vertices.size();
            if (hidden.count(name)) a = nullptr;
            if (a && slot.getBone().isActive()) {
                if (auto *mask = dynamic_cast<ClippingAttachment *>(a)) {
                    clip.clipStart(slot, mask);
                    continue;
                }
                if (auto *quad = dynamic_cast<RegionAttachment *>(a)) {
                    float corners[8];
                    unsigned short indices[] = {0,1,2,2,3,0};
#if FAMILY >= 41
                    quad->computeWorldVertices(slot, corners, 0, 2);
#else
                    quad->computeWorldVertices(slot.getBone(), corners, 0, 2);
#endif
                    append(slot, *quad, corners, 8, indices, 6);
                } else if (auto *mesh = dynamic_cast<MeshAttachment *>(a)) {
                    const auto n = mesh->getWorldVerticesLength();
                    world.setSize(n, 0.f);
                    mesh->computeWorldVertices(slot, 0, n, world, 0, 2);
                    auto &indices = mesh->getTriangles();
                    append(slot, *mesh, world.buffer(), n, indices.buffer(), indices.size());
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
API Player *fs_create() { try { return new Player(); } catch (...) { return nullptr; } }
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
            SkeletonBinary reader(&p->inventoryLoader);
            p->data.reset(reader.readSkeletonData(reinterpret_cast<const unsigned char *>(src), length));
            if (!p->data) throw std::runtime_error(text(reader.getError()));
        } else {
            SkeletonJson reader(&p->inventoryLoader);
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
            p->boneInfo.push_back({text(b.getName()), parent ? parent->getIndex() : -1,
                                   b.getLength(), b.getX(), b.getY(), b.getRotation(),
                                   b.getScaleX(), b.getScaleY(), b.getShearX(), b.getShearY()});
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
                p->attachmentInfo.push_back({text(e._name), type, path,
                                            static_cast<int>(e._slotIndex), static_cast<int>(i)});
            }
        }
        *out = {p->boneInfo.data(), p->slotInfo.data(), p->attachmentInfo.data(),
                static_cast<int>(p->boneInfo.size()), static_cast<int>(p->slotInfo.size()),
                static_cast<int>(p->attachmentInfo.size())};
    });
}

API int fs_inspect_pose(Player *p, PoseInfo *out) {
    return attempt(p, [&] {
        auto &bones = p->skeleton->getBones();
        auto &order = p->skeleton->getDrawOrder();
        p->bonePose.clear();
        p->slotPose.clear();
        for (size_t i = 0; i < bones.size(); ++i) {
            auto &b = *bones[i];
            p->bonePose.push_back({b.getWorldX(), b.getWorldY(), b.getA(), b.getB(),
                                   b.getC(), b.getD(), b.isActive() ? 1 : 0});
        }
        // The ranges produced by mesh() are a subsequence of draw order.
        size_t next = 0;
        for (size_t i = 0; i < order.size(); ++i) {
            auto &s = *order[i];
            auto *a = s.getAttachment();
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
        p->skeleton->setSkin(skin);
        p->skeleton->setSlotsToSetupPose();
        p->pose(0, true);
    });
}
API int fs_play(Player *p, const char *name, int loop) {
    return attempt(p, [&] {
        auto *animation = p->data->findAnimation(name);
        if (!animation) throw std::runtime_error("Unknown animation");
        p->state->clearTracks();
        p->skeleton->setToSetupPose();
        p->state->setAnimation(0, animation, loop != 0);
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
        auto *animation = p->data->findAnimation(name);
        if (!animation) throw std::runtime_error("Unknown animation");
        if (mix == 0) {
            p->state->clearTrack(track);
            p->skeleton->setToSetupPose();
        }
        auto *entry = p->state->setAnimation(track, animation, loop != 0);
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
            p->skeleton->setToSetupPose();
        }
        p->pose(0);
    });
}
API int fs_seek(Player *p, float seconds) {
    return attempt(p, [&] {
        auto *entry = p->state->getCurrent(0);
        if (!entry) throw std::runtime_error("No animation selected");
        p->skeleton->setToSetupPose();
        entry->setTrackTime(seconds);
        p->pose(0, true);
    });
}
