"""ctypes binding for the versioned local bridge. No Python ABI in the DLL."""

import ctypes as c
from pathlib import Path

from ..structure import Attachment, Bone, Layer, ModelStructure
from .runtime import ABI, LIBRARY, runtime_dir
from .source import Source

P, S, Int, F = c.c_void_p, c.c_char_p, c.c_int, c.c_float


class Batch(c.Structure):
    _fields_ = [("page", Int), ("blend", Int), ("first", Int), ("count", Int)]


class Geometry(c.Structure):
    _fields_ = [
        ("vertices", P),
        ("batches", c.POINTER(Batch)),
        ("vertex_count", Int),
        ("batch_count", Int),
    ]


class _BoneInfo(c.Structure):
    _fields_ = [
        ("name", S),
        ("parent", Int),
        ("length", F),
        ("x", F),
        ("y", F),
        ("rotation", F),
        ("scale_x", F),
        ("scale_y", F),
        ("shear_x", F),
        ("shear_y", F),
    ]


class _SlotInfo(c.Structure):
    _fields_ = [("name", S), ("attachment", S), ("bone", Int), ("blend", Int)]


class _AttachmentInfo(c.Structure):
    _fields_ = [("name", S), ("kind", S), ("path", S), ("slot", Int), ("skin", Int)]


class _Setup(c.Structure):
    _fields_ = [
        ("bones", c.POINTER(_BoneInfo)),
        ("slots", c.POINTER(_SlotInfo)),
        ("attachments", c.POINTER(_AttachmentInfo)),
        ("bone_count", Int),
        ("slot_count", Int),
        ("attachment_count", Int),
    ]


class _BonePose(c.Structure):
    _fields_ = [("x", F), ("y", F), ("a", F), ("b", F), ("c", F), ("d", F), ("active", Int)]


class _SlotPose(c.Structure):
    _fields_ = [("attachment", S), ("index", Int), ("hidden", Int), ("first", Int), ("count", Int)]


class PoseInfo(c.Structure):
    _fields_ = [
        ("bones", c.POINTER(_BonePose)),
        ("order", c.POINTER(_SlotPose)),
        ("bone_count", Int),
        ("slot_count", Int),
    ]


def bind(path: Path, family: str):
    if not path.is_file():
        raise FileNotFoundError(
            f"Spine {family} runtime missing at {path}. Run python -m flet_anim build-spine {family}"
        )
    lib = c.CDLL(str(path))
    lib.fs_version.argtypes = []
    lib.fs_version.restype = Int
    if lib.fs_version() != ABI * 100 + int(family.replace(".", "")):
        raise RuntimeError(
            f"Spine ABI mismatch. Rebuild with python -m flet_anim build-spine {family}"
        )
    signatures = {
        "version": (Int,),
        "create": (P,),
        "destroy": (None, P),
        "error": (S, P),
        "load": (Int, P, S, Int, Int, S, Int),
        "frame": (Int, P, F, c.POINTER(Geometry)),
        "slots": (Int, P),
        "slot": (S, P, Int),
        "slot_visible": (Int, P, S, Int),
        "hit": (S, P, F, F),
        "pages": (Int, P),
        "page": (S, P, Int),
        "pma": (Int, P, Int),
        "skins": (Int, P),
        "skin": (S, P, Int),
        "set_skin": (Int, P, S),
        "animations": (Int, P),
        "animation": (S, P, Int),
        "duration": (F, P, Int),
        "play": (Int, P, S, Int),
        "mix": (Int, P, S, Int, Int, F, F),
        "clear_overlay": (Int, P, Int, F),
        "seek": (Int, P, F),
    }
    # The inspection functions are additive. Keep playback working with the
    # older ABI 2 binaries, including existing 0.4 source build caches.
    if hasattr(lib, "fs_inspect_version"):
        lib.fs_inspect_version.argtypes = []
        lib.fs_inspect_version.restype = Int
        if lib.fs_inspect_version() == 1:
            signatures.update(
                {
                    "inspect_source": (Int, P, S, Int, Int),
                    "inspect_setup": (Int, P, c.POINTER(_Setup)),
                    "inspect_pose": (Int, P, c.POINTER(PoseInfo)),
                }
            )
    for name, (restype, *types) in signatures.items():
        function = getattr(lib, "fs_" + name)
        function.restype = restype
        function.argtypes = types
    return lib


def inspect_source(data: bytes, family: str, *, binary: bool = True) -> ModelStructure:
    """Read only SkeletonData. This function runs in a disposable child."""
    lib = bind(runtime_dir(family) / LIBRARY, family)
    if not hasattr(lib, "fs_inspect_source"):
        raise RuntimeError(
            f"Spine {family} bridge lacks inspection support. Rebuild with "
            f"python -m flet_anim build-spine {family}."
        )
    handle = lib.fs_create()
    if not handle:
        raise MemoryError("Could not allocate Spine reader")
    try:
        result = _Setup()
        if not lib.fs_inspect_source(handle, data, len(data), binary) or not lib.fs_inspect_setup(
            handle, c.byref(result)
        ):
            raise ValueError(lib.fs_error(handle).decode(errors="replace") or "Invalid skeleton")
        skins = [lib.fs_skin(handle, i).decode() for i in range(lib.fs_skins(handle))]
        animations = tuple(
            lib.fs_animation(handle, i).decode() for i in range(lib.fs_animations(handle))
        )
        return _decode_setup(result, family, skins, animations)
    finally:
        lib.fs_destroy(handle)


def _decode_setup(
    result: _Setup, family: str, skins: list[str], animations: tuple[str, ...]
) -> ModelStructure:
    bones = []
    for i in range(result.bone_count):
        b = result.bones[i]
        parent = result.bones[b.parent].name.decode() if b.parent >= 0 else None
        bones.append(
            Bone(
                b.name.decode(),
                parent,
                i,
                b.length,
                b.x,
                b.y,
                b.rotation,
                b.scale_x,
                b.scale_y,
                b.shear_x,
                b.shear_y,
            )
        )
    layers = []
    for i in range(result.slot_count):
        s = result.slots[i]
        name = s.name.decode()
        blend = ("normal", "additive", "multiply", "screen")[s.blend]
        layers.append(
            Layer(
                name,
                name,
                i,
                "slot",
                order=i,
                bone=bones[s.bone].name,
                attachment=s.attachment.decode() or None,
                blend=blend,
            )
        )
    attachments = []
    for i in range(result.attachment_count):
        a = result.attachments[i]
        attachments.append(
            Attachment(
                layers[a.slot].id,
                skins[a.skin],
                a.name.decode(),
                a.kind.decode(),
                a.path.decode() or None,
            )
        )
    return ModelStructure(
        "spine",
        family,
        "spine-runtime",
        tuple(layers),
        tuple(bones),
        skins=tuple(skins),
        attachments=tuple(attachments),
        animations=animations,
    )


class Skeleton:
    def __init__(self, source: Source, *, load_textures: bool = True):
        self.lib = lib = bind(runtime_dir(source.version) / LIBRARY, source.version)
        self.family = source.version
        self.can_inspect = hasattr(lib, "fs_inspect_version") and lib.fs_inspect_version() == 1
        self.handle = h = lib.fs_create()
        if not h:
            raise MemoryError("Could not allocate Spine skeleton")
        try:
            self._check(
                lib.fs_load(
                    h,
                    source.skeleton,
                    len(source.skeleton),
                    source.binary,
                    source.atlas,
                    len(source.atlas),
                )
            )
            self.pages = [
                (source.page(i, lib.fs_page(h, i).decode()), bool(lib.fs_pma(h, i)))
                for i in range(lib.fs_pages(h))
                if load_textures
            ]
            self.slots = [lib.fs_slot(h, i).decode() for i in range(lib.fs_slots(h))]
            self.skins = [lib.fs_skin(h, i).decode() for i in range(lib.fs_skins(h))]
            self.animations = {
                lib.fs_animation(h, i).decode(): lib.fs_duration(h, i)
                for i in range(lib.fs_animations(h))
            }
        except BaseException:
            self.close()
            raise

    def _check(self, success):
        if not success:
            raise RuntimeError(
                self.lib.fs_error(self.handle).decode(errors="replace") or "Spine runtime error"
            )

    def _require_inspection(self):
        if not self.can_inspect:
            raise RuntimeError(
                f"Spine {self.family} bridge lacks inspection support. Install the 0.5 runtime "
                f"wheel or rebuild with python -m flet_anim build-spine {self.family}."
            )

    def structure(self) -> ModelStructure:
        self._require_inspection()
        result = _Setup()
        self._check(self.lib.fs_inspect_setup(self.handle, c.byref(result)))
        return _decode_setup(result, self.family, self.skins, tuple(self.animations))

    def pose(self) -> PoseInfo:
        self._require_inspection()
        result = PoseInfo()
        self._check(self.lib.fs_inspect_pose(self.handle, c.byref(result)))
        return result

    def play(self, name, loop):
        if name not in self.animations:
            raise ValueError(f"Unknown animation: {name}")
        self._check(self.lib.fs_play(self.handle, name.encode(), loop))

    def mix(self, name, loop, track, mix, alpha):
        if name not in self.animations:
            raise ValueError(f"Unknown animation: {name}")
        self._check(self.lib.fs_mix(self.handle, name.encode(), loop, track, mix, alpha))

    def clear_overlay(self, track, mix):
        self._check(self.lib.fs_clear_overlay(self.handle, track, mix))

    def skin(self, name):
        if name not in self.skins:
            raise ValueError(f"Unknown skin: {name}")
        self._check(self.lib.fs_set_skin(self.handle, name.encode()))

    def hit(self, x, y):
        return self.lib.fs_hit(self.handle, x, y).decode() or None

    def slot_visible(self, name, visible):
        if name not in self.slots:
            raise ValueError(f"Unknown slot: {name}")
        self._check(self.lib.fs_slot_visible(self.handle, name.encode(), visible))

    def seek(self, seconds):
        self._check(self.lib.fs_seek(self.handle, seconds))

    def frame(self, delta):
        """Returned pointers are only valid until the next frame or close."""
        frame = Geometry()
        self._check(self.lib.fs_frame(self.handle, delta, c.byref(frame)))
        return frame

    def close(self):
        if self.handle:
            self.lib.fs_destroy(self.handle)
            self.handle = None
