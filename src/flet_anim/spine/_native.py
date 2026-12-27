"""ctypes binding for the versioned local bridge. No Python ABI in the DLL."""

import ctypes as c
from pathlib import Path

from .._python import remedy
from ..core._names import unknown
from ..structure import (
    Attachment,
    Bone,
    Layer,
    LocalBone,
    LocalConstraint,
    LocalPose,
    LocalSlot,
    ModelStructure,
)
from .runtime import ABI, LIBRARY, repair_hint, runtime_dir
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


class _EventInfo(c.Structure):
    _fields_ = [
        ("type", Int),
        ("track", Int),
        ("animation", S),
        ("name", S),
        ("text", S),
        ("audio", S),
        ("time", F),
        ("number", F),
        ("volume", F),
        ("balance", F),
        ("integer", Int),
    ]


class _ConstraintInfo(c.Structure):
    _fields_ = [("name", S), ("target", S), ("kind", Int)]


class _Shape(c.Structure):
    _fields_ = [
        ("slot", S),
        ("name", S),
        ("kind", Int),
        ("first", Int),
        ("count", Int),
        ("rotation", F),
    ]


class _ShapeInfo(c.Structure):
    _fields_ = [("shapes", c.POINTER(_Shape)), ("points", c.POINTER(F)), ("shape_count", Int)]


# These tables mirror the enumerations in bridge.cpp. Their order is the ABI.
CONSTRAINT_KINDS = ("ik", "transform", "path", "physics", "slider")
CONSTRAINT_FIELDS = (
    "mix",
    "softness",
    "bend",
    "compress",
    "stretch",
    "mix_rotate",
    "mix_x",
    "mix_y",
    "mix_scale_x",
    "mix_scale_y",
    "mix_shear_y",
    "position",
    "spacing",
    "inertia",
    "strength",
    "damping",
    "mass_inverse",
    "wind",
    "gravity",
    "time",
)
BONE_FIELDS = ("x", "y", "rotation", "scale_x", "scale_y", "shear_x", "shear_y")
BONE_MODES = ("set", "add", "world")
TRACK_FIELDS = ("speed", "alpha", "reverse", "additive", "shortest_rotation")
TRACK_EVENTS = ("start", "interrupt", "end", "complete")  # Then keyed events.


class _LocalBone(c.Structure):
    _fields_ = [("name", S), ("values", F * len(BONE_FIELDS))]


class _LocalSlot(c.Structure):
    _fields_ = [
        ("name", S),
        ("attachment", S),
        ("deform", c.POINTER(F)),
        ("size", Int),
        ("sequence", Int),
        ("dark", Int),
        ("color", F * 7),
    ]


class _LocalConstraint(c.Structure):
    _fields_ = [
        ("name", S),
        ("kind", Int),
        ("mask", Int),
        ("values", F * len(CONSTRAINT_FIELDS)),
    ]


class _LocalPose(c.Structure):
    _fields_ = [
        ("bones", c.POINTER(_LocalBone)),
        ("slots", c.POINTER(_LocalSlot)),
        ("constraints", c.POINTER(_LocalConstraint)),
        ("bone_count", Int),
        ("slot_count", Int),
        ("constraint_count", Int),
    ]


def bind(path: Path, family: str):
    if not path.is_file():
        raise FileNotFoundError(
            f"Spine {family} runtime missing at {path}. " + remedy(repair_hint(family))
        )
    lib = c.CDLL(str(path))
    lib.fs_version.argtypes = []
    lib.fs_version.restype = Int
    if lib.fs_version() != ABI * 100 + int(family.replace(".", "")):
        raise RuntimeError("Spine ABI mismatch. " + remedy(repair_hint(family)))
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
    if hasattr(lib, "fs_local_pose"):
        signatures["local_pose"] = (Int, P, c.POINTER(_LocalPose))
    if hasattr(lib, "fs_seek_tracks"):
        signatures["seek_tracks"] = (Int, P, F, c.POINTER(Int), c.POINTER(F), Int)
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
    if hasattr(lib, "fs_control_version"):
        lib.fs_control_version.argtypes = []
        lib.fs_control_version.restype = Int
        if lib.fs_control_version() == 1:
            signatures.update(
                {
                    "events": (Int, P, c.POINTER(c.POINTER(_EventInfo))),
                    "event_names": (Int, P),
                    "event_name": (S, P, Int),
                    "constraints": (Int, P, c.POINTER(c.POINTER(_ConstraintInfo))),
                    "constraint_set": (Int, P, Int, Int, Int, F),
                    "bone_set": (Int, P, S, Int, Int, c.POINTER(F)),
                    "attach": (Int, P, S, S),
                    "tint": (Int, P, S, c.POINTER(F), Int),
                    "compose_skin": (Int, P, c.POINTER(S), Int),
                    "track_set": (Int, P, Int, Int, F),
                    "physics": (Int, P, Int, Int),
                    "physics_move": (Int, P, F, F),
                    "shapes": (Int, P, c.POINTER(_ShapeInfo)),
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
        self.can_seek_tracks = hasattr(lib, "fs_seek_tracks")
        self.can_read_locals = hasattr(lib, "fs_local_pose")
        self.can_inspect = hasattr(lib, "fs_inspect_version") and lib.fs_inspect_version() == 1
        self.can_control = hasattr(lib, "fs_control_version") and lib.fs_control_version() == 1
        self.constraints: list[tuple[str, str, str]] = []
        self.event_names: list[str] = []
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
            if self.can_control:
                self.event_names = [
                    lib.fs_event_name(h, i).decode() for i in range(lib.fs_event_names(h))
                ]
                rows = c.POINTER(_ConstraintInfo)()
                self.constraints = [
                    (row.name.decode(), CONSTRAINT_KINDS[row.kind], row.target.decode())
                    for row in rows[: lib.fs_constraints(h, c.byref(rows))]
                ]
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

    def local_pose(self, *, deform=False) -> LocalPose:
        if not self.can_read_locals:
            raise ValueError("Update the Spine bridge for local pose inspection")
        snapshot = _LocalPose()
        self._check(self.lib.fs_local_pose(self.handle, c.byref(snapshot)))
        return LocalPose(
            tuple(
                LocalBone(b.name.decode(), *b.values) for b in snapshot.bones[: snapshot.bone_count]
            ),
            tuple(
                LocalSlot(
                    s.name.decode(),
                    s.attachment.decode() if s.attachment is not None else None,
                    tuple(s.color[:4]),
                    tuple(s.color[4:]) if s.dark else None,
                    s.sequence,
                    (tuple(s.deform[: s.size]) if s.size else ()) if deform else None,
                )
                for s in snapshot.slots[: snapshot.slot_count]
            ),
            tuple(
                LocalConstraint(
                    CONSTRAINT_KINDS[row.kind],
                    row.name.decode(),
                    tuple(
                        (key, row.values[i])
                        for i, key in enumerate(CONSTRAINT_FIELDS)
                        if row.mask & 1 << i
                    ),
                )
                for row in snapshot.constraints[: snapshot.constraint_count]
            ),
        )

    def pose(self) -> PoseInfo:
        self._require_inspection()
        result = PoseInfo()
        self._check(self.lib.fs_inspect_pose(self.handle, c.byref(result)))
        return result

    def play(self, name, loop):
        if name not in self.animations:
            raise unknown("animation", name, self.animations)
        self._check(self.lib.fs_play(self.handle, name.encode(), loop))

    def mix(self, name, loop, track, mix, alpha):
        if name not in self.animations:
            raise unknown("animation", name, self.animations)
        self._check(self.lib.fs_mix(self.handle, name.encode(), loop, track, mix, alpha))

    def clear_overlay(self, track, mix):
        self._check(self.lib.fs_clear_overlay(self.handle, track, mix))

    def skin(self, name):
        if name not in self.skins:
            raise unknown("skin", name, self.skins)
        self._check(self.lib.fs_set_skin(self.handle, name.encode()))

    def hit(self, x, y):
        return self.lib.fs_hit(self.handle, x, y).decode() or None

    def slot_visible(self, name, visible):
        if name not in self.slots:
            raise unknown("slot", name, self.slots)
        self._check(self.lib.fs_slot_visible(self.handle, name.encode(), visible))

    def seek(self, seconds, overlays=()):
        if not overlays:
            self._check(self.lib.fs_seek(self.handle, seconds))
            return
        if not self.can_seek_tracks:
            raise ValueError("Update the Spine bridge for multi-track seeking")
        tracks, times = zip(*overlays, strict=True)
        count = len(tracks)
        ids = (Int * count)(*tracks)
        offsets = (F * count)(*times)
        self._control(self.lib.fs_seek_tracks(self.handle, seconds, ids, offsets, count))

    def require_control(self):
        if not self.can_control:
            raise ValueError(
                f"The installed Spine {self.family} bridge lacks runtime controls. Update the "
                f"runtime wheel or rebuild with python -m flet_anim build-spine {self.family}."
            )

    def _control(self, success, name=None):
        # Invalid edits leave the skeleton untouched. Report them as command
        # errors, which do not end playback.
        if not success:
            message = self.lib.fs_error(self.handle).decode(errors="replace")
            raise ValueError((message or "Invalid Spine command") + (f": {name}" if name else ""))

    def drain_events(self):
        if not self.can_control:
            return
        rows = c.POINTER(_EventInfo)()
        for row in rows[: self.lib.fs_events(self.handle, c.byref(rows))]:
            base = {"track": row.track, "animation": row.animation.decode()}
            # Spine implements a fade-out as an internal animation.
            if base["animation"] == "<empty>":
                base["animation"] = None
            if row.type < len(TRACK_EVENTS):
                yield ["track_event", {"type": TRACK_EVENTS[row.type], **base}]
            else:
                yield [
                    "animation_event",
                    {
                        "name": row.name.decode(),
                        "time": row.time,
                        **base,
                        "int": row.integer,
                        "float": row.number,
                        "string": row.text.decode(),
                        "audio": row.audio.decode() or None,
                        "volume": row.volume,
                        "balance": row.balance,
                    },
                ]

    def set_constraint(self, index, field, value):
        self._control(
            self.lib.fs_constraint_set(
                self.handle, index, CONSTRAINT_FIELDS.index(field), value is not None, value or 0
            )
        )

    def set_bone(self, name, values, mode):
        mask = sum(1 << i for i, key in enumerate(BONE_FIELDS) if key in values)
        data = (F * 7)(*(values.get(key, 0) for key in BONE_FIELDS))
        self._control(
            self.lib.fs_bone_set(self.handle, name.encode(), mask, BONE_MODES.index(mode), data),
            name,
        )

    def attach(self, slot, name, *, clear=False):
        value = None if clear else (name or "").encode()
        # The message tells a missing slot from a missing attachment.
        known = slot in self.slots
        self._control(
            self.lib.fs_attach(self.handle, slot.encode(), value), name if known else slot
        )

    def tint(self, slot, light, dark):
        values = None
        if light is not None or dark is not None:
            values = (F * 7)(*(light or (1, 1, 1, 1)), *(dark or (0, 0, 0)))
        self._control(
            self.lib.fs_tint(
                self.handle, None if slot is None else slot.encode(), values, dark is not None
            ),
            slot,
        )

    def compose_skin(self, names):
        for name in names:
            if name not in self.skins:
                raise unknown("skin", name, self.skins)
        self._control(
            self.lib.fs_compose_skin(
                self.handle, (S * len(names))(*(n.encode() for n in names)), len(names)
            )
        )

    def set_track(self, track, field, value):
        self._control(
            self.lib.fs_track_set(self.handle, track, TRACK_FIELDS.index(field), float(value))
        )

    def physics(self, enabled, reset=False):
        self._control(self.lib.fs_physics(self.handle, enabled, reset))

    def move_physics(self, x, y):
        self._control(self.lib.fs_physics_move(self.handle, x, y))

    def shapes(self):
        """(slot, name, kind, points, rotation) from front to back, in skeleton units."""
        if not self.can_control:
            return
        info = _ShapeInfo()
        self._control(self.lib.fs_shapes(self.handle, c.byref(info)))
        for shape in info.shapes[: info.shape_count]:
            flat = info.points[shape.first * 2 : (shape.first + shape.count) * 2]
            yield (
                shape.slot.decode(),
                shape.name.decode(),
                ("box", "point")[shape.kind],
                list(zip(flat[::2], flat[1::2], strict=True)),
                shape.rotation,
            )

    def frame(self, delta):
        """Returned pointers are only valid until the next frame or close."""
        frame = Geometry()
        self._check(self.lib.fs_frame(self.handle, delta, c.byref(frame)))
        return frame

    def close(self):
        if self.handle:
            self.lib.fs_destroy(self.handle)
            self.handle = None
