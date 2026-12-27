"""Spine animation, clipping and weights use spine-cpp. GL only draws the batches."""

import ctypes
import math
from collections import deque

import numpy as np
from OpenGL import GL
from OpenGL.GL.shaders import compileProgram, compileShader
from OpenGL.raw.GL.VERSION.GL_1_5 import glBufferData
from PIL import Image

from ..core._names import unknown
from ..structure import BonePose, LayerMesh, LayerPose, ModelPose, Shape
from ._native import CONSTRAINT_FIELDS, Skeleton
from .source import resolve_source

_VERTEX = """#version 330 core
layout(location=0) in vec2 point;
layout(location=1) in vec2 tex;
layout(location=2) in vec4 light;
layout(location=3) in vec3 dark;
uniform vec4 transform;
out vec2 uv;
out vec4 tint;
out vec3 shadow;
void main() {
    gl_Position = vec4(point * transform.xy + transform.zw, 0, 1);
    uv = tex;
    tint = light;
    shadow = dark;
}
"""
_FRAGMENT = """#version 330 core
uniform sampler2D atlas;
uniform int pma;
in vec2 uv;
in vec4 tint;
in vec3 shadow;
out vec4 result;
void main() {
    vec4 tex = texture(atlas, uv);
    if (pma == 0) tex.rgb *= tex.a;
    vec3 rgb = tex.rgb * tint.rgb + (tex.aaa - tex.rgb) * shadow;
    result = vec4(rgb * tint.a, tex.a * tint.a);
}
"""

_BLEND = (
    (GL.GL_ONE, GL.GL_ONE_MINUS_SRC_ALPHA),  # normal
    (GL.GL_ONE, GL.GL_ONE),  # additive
    (GL.GL_DST_COLOR, GL.GL_ONE_MINUS_SRC_ALPHA),  # multiply
    (GL.GL_ONE, GL.GL_ONE_MINUS_SRC_COLOR),  # screen
)


_FILTERS = {
    "nearest": GL.GL_NEAREST,
    "linear": GL.GL_LINEAR,
    "mipmap": GL.GL_LINEAR_MIPMAP_LINEAR,
    "mipmapnearestnearest": GL.GL_NEAREST_MIPMAP_NEAREST,
    "mipmaplinearnearest": GL.GL_LINEAR_MIPMAP_NEAREST,
    "mipmapnearestlinear": GL.GL_NEAREST_MIPMAP_LINEAR,
    "mipmaplinearlinear": GL.GL_LINEAR_MIPMAP_LINEAR,
}


def _upload(path, sampling=("Linear", "Linear", "none")):
    with Image.open(path) as src:
        rgba = src.convert("RGBA")
    texture = GL.glGenTextures(1)
    GL.glBindTexture(GL.GL_TEXTURE_2D, texture)
    GL.glTexImage2D(
        GL.GL_TEXTURE_2D,
        0,
        GL.GL_RGBA8,
        *rgba.size,
        0,
        GL.GL_RGBA,
        GL.GL_UNSIGNED_BYTE,
        rgba.tobytes(),
    )
    small, large, repeat = sampling
    for axis, name in ((GL.GL_TEXTURE_WRAP_S, "x"), (GL.GL_TEXTURE_WRAP_T, "y")):
        GL.glTexParameteri(
            GL.GL_TEXTURE_2D, axis, GL.GL_REPEAT if name in repeat else GL.GL_CLAMP_TO_EDGE
        )
    shrink = _FILTERS.get(small.lower(), GL.GL_LINEAR)
    if shrink not in (GL.GL_NEAREST, GL.GL_LINEAR):
        GL.glGenerateMipmap(GL.GL_TEXTURE_2D)
    GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MIN_FILTER, shrink)
    # Mipmaps only exist for minification.
    GL.glTexParameteri(
        GL.GL_TEXTURE_2D,
        GL.GL_TEXTURE_MAG_FILTER,
        GL.GL_NEAREST if large.lower() == "nearest" else GL.GL_LINEAR,
    )
    return texture


def _inside(points, x, y):
    """Even-odd test, so that concave hit boxes work."""
    inside = False
    for (ax, ay), (bx, by) in zip(points, points[1:] + points[:1], strict=True):
        if (ay > y) != (by > y) and x < (bx - ax) * (y - ay) / (by - ay) + ax:
            inside = not inside
    return inside


def _bounds(frame):
    if frame.vertex_count < 3:
        return None
    buf = (ctypes.c_float * (frame.vertex_count * 11)).from_address(frame.vertices)
    points = np.ctypeslib.as_array(buf).reshape(-1, 11)[:, :2]
    lo, hi = points.min(axis=0), points.max(axis=0)
    if not (np.isfinite(lo) & np.isfinite(hi)).all() or np.any(hi <= lo):
        return None
    return tuple(map(float, [*(lo + hi) * 0.5, *(hi - lo)]))


def _apart(a, b):
    return any(abs(a[i] - b[i]) * 2 >= a[i + 2] + b[i + 2] for i in (0, 1))


class Renderer:
    def __init__(
        self,
        width,
        height,
        *,
        src,
        atlas=None,
        family=None,
        animation=None,
        skin=None,
        loop=True,
        pma=None,
        fit=0.90,
        texture_filter="atlas",
        default_mix=0.0,
        follow=None,
        track_events=False,
        mirrored=False,
    ):
        self.mirrored = bool(mirrored)
        source = resolve_source(src, atlas, family)
        self.skeleton = sk = Skeleton(source)
        self.width, self.height = width, height
        self.fit = fit
        self.view = (1, 0, 0)
        self.projection = None
        self.animation = None
        self._base_mixed = False
        self.rate = 1.0
        self.reverse = False
        self.default_mix = default_mix
        self.mixes: dict[tuple[str, str], float] = {}
        self.follow = None
        self.track_events = bool(track_events)
        self.physics = True
        self._shove = (0.0, 0.0)
        self.highlight = None
        self.bones_visible = False
        self.selected_bone = None
        self._geometry = None
        self._slot_hides: set[str] = set()
        self._bone_hides: dict[str, bool] = {}
        self._hidden: set[str] = set()
        self.pending: deque[tuple[str, bool, float]] = deque()
        self.overlays = {}
        self.events = []
        self.skin = "default" if "default" in sk.skins else None
        self.time = 0.0
        self.iterations = 0
        self.loop = bool(loop)
        self.textures = []
        self.program = self.vao = self.vbo = 0
        try:
            if skin is not None:
                self.command("skin", skin)
            # Use setup-pose bounds as a fixed reference. Re-fitting each frame
            # would erase deliberate translations and make the model jitter.
            self.bounds = _bounds(sk.frame(0))
            if not self.bounds and skin is None:
                self._visible_skin()
            if animation is None and sk.animations:
                animation = next(
                    (key for key in sk.animations if key.lower() == "idle"),
                    next(iter(sk.animations)),
                )
            if animation is not None:
                self.command("animation", animation, loop)
            # Some clips play far away from the setup pose. Fit those to their first
            # frame instead of showing an empty view.
            posed = _bounds(sk.frame(0))
            if not self.bounds or (posed and _apart(self.bounds, posed)):
                self.bounds = posed
            for index, (path, flag) in enumerate(sk.pages):
                sampling = source.sampling[index] if index < len(source.sampling) else None
                if texture_filter != "atlas" or sampling is None:
                    name = "Linear" if texture_filter == "atlas" else texture_filter
                    sampling = (name, name, sampling[2] if sampling else "none")
                self.textures.append((_upload(path, sampling), flag if pma is None else pma))
            self.info: dict = {
                "version": source.version,
                "animations": sk.animations,
                "skins": sk.skins,
                "slots": sk.slots,
                "pages": len(self.textures),
                "binary": source.binary,
                "controls": sk.can_control,
                "seek_overlays": sk.can_seek_tracks,
                "local_pose": sk.can_read_locals,
                "events": sk.event_names,
                "constraints": sk.constraints,
            }
            self.structure = sk.structure() if sk.can_inspect else None
            if self.structure is not None:
                self.info["structure"] = self.structure.to_dict()
                self.info["bones"] = [bone.name for bone in self.structure.bones]
            else:
                self.info["inspection_error"] = (
                    f"Install an inspection-capable Spine runtime or rebuild {source.version}."
                )
            self._setup()
            if follow is not None:
                self.command("follow", follow)
        except BaseException:
            self.close()
            raise

    def _visible_skin(self):
        """Mix-and-match rigs show nothing by default. Start with the fullest skin."""
        best, count = None, 2
        for name in self.skeleton.skins[:64]:
            self.skeleton.skin(name)
            frame = self.skeleton.frame(0)
            if frame.vertex_count > count:
                best, count = name, frame.vertex_count
        if best is not None:
            self.command("skin", best)
            self.bounds = _bounds(self.skeleton.frame(0))
        elif self.skin is not None:
            self.command("skin", self.skin)

    def _setup(self):
        # compileProgram also validates the current GL state. Core Profile on
        # macOS requires a bound vertex array during that validation.
        self.vao = GL.glGenVertexArrays(1)
        self.vbo = GL.glGenBuffers(1)
        GL.glBindVertexArray(self.vao)
        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, self.vbo)
        for i, (size, offset) in enumerate(((2, 0), (2, 2), (4, 4), (3, 8))):
            GL.glEnableVertexAttribArray(i)
            GL.glVertexAttribPointer(i, size, GL.GL_FLOAT, False, 44, ctypes.c_void_p(offset * 4))
        self.program = compileProgram(
            compileShader(_VERTEX, GL.GL_VERTEX_SHADER),
            compileShader(_FRAGMENT, GL.GL_FRAGMENT_SHADER),
        )
        self.transform = GL.glGetUniformLocation(self.program, "transform")
        self.pma = GL.glGetUniformLocation(self.program, "pma")
        GL.glUseProgram(self.program)
        GL.glUniform1i(GL.glGetUniformLocation(self.program, "atlas"), 0)
        GL.glEnable(GL.GL_BLEND)
        GL.glActiveTexture(GL.GL_TEXTURE0)

    def _blend(self, animation, mix):
        """An explicit crossfade, or the table entry for this pair of animations."""
        if mix is not None:
            return mix
        if self.animation is None:
            return 0.0
        return self.mixes.get((self.animation, animation), self.default_mix)

    def _set_rate(self, speed, reverse):
        self.rate, self.reverse = 1.0, False
        if speed != 1:
            self.skeleton.set_track(0, "speed", speed)
            self.rate = float(speed)
        if reverse:
            self.skeleton.set_track(0, "reverse", True)
            self.reverse = True

    def _switch(self, animation, loop, mix=None, speed=1.0, reverse=False):
        if speed != 1 or reverse:
            self.skeleton.require_control()
        if reverse and self.skeleton.family == "3.8":
            raise ValueError("Reverse playback needs a Spine 4.0 or newer skeleton")
        loop = bool(loop)
        prev = self.animation
        mix = self._blend(animation, mix)
        if mix or self.overlays:
            self.skeleton.mix(animation, loop, 0, mix, 1.0)
        else:
            self.skeleton.play(animation, loop)
        self._base_mixed = bool(mix)
        self.animation, self.loop, self.time = animation, loop, 0.0
        self.iterations = 0
        self._set_rate(speed, reverse)
        if prev is not None:
            self.events.append(
                ["animation_change", {"previous": prev, "animation": animation, "mix": mix}]
            )

    def command(self, name, *args):
        if name == "animation":
            self._switch(*args)
            self.pending.clear()
        elif name == "one_shot":
            animation, resume, mix = args
            if resume is None:
                # Repeated reactions still return to the original idle track.
                resume = (
                    self.animation
                    if self.loop
                    else next((item[0] for item in self.pending if item[1]), None)
                )
            for key in (animation, resume):
                if key is not None and key not in self.skeleton.animations:
                    raise unknown("animation", key, self.skeleton.animations)
            if not math.isfinite(mix) or not 0 <= mix <= 3600:
                raise ValueError("Invalid mix duration")
            blend = min(mix, self.skeleton.animations[animation] / 2)
            self._switch(animation, False, blend)
            self.pending.clear()
            if resume is not None:
                self.pending.append((resume, True, blend))
        elif name == "queue":
            animation, loop, mix = args
            if animation not in self.skeleton.animations:
                raise unknown("animation", animation, self.skeleton.animations)
            if mix is not None and (not math.isfinite(mix) or mix < 0):
                raise ValueError("Invalid mix duration")
            self.pending.append((animation, bool(loop), mix))
        elif name == "clear_queue":
            self.pending.clear()
        elif name == "overlay":
            track, animation, loop, mix, alpha, *options = args
            if options:
                self.skeleton.require_control()
            if (
                self.skeleton.family == "3.8"
                and not self.skeleton.can_seek_tracks
                and self.skeleton.can_control
                and track in self.overlays
                and not mix
                and (animation is None or animation in self.skeleton.animations)
            ):
                # The old 3.8 entry pool did not reset the previous blend mode.
                self.skeleton.set_track(track, "additive", False)
            if animation is None:
                self.skeleton.clear_overlay(track, mix)
                self.overlays.pop(track, None)
            else:
                self.skeleton.mix(animation, bool(loop), track, mix, alpha)
                self.overlays[track] = animation
                for key, value in (options[0] if options else {}).items():
                    self.skeleton.set_track(track, key, value)
        elif name == "track":
            track, values = args
            self.skeleton.require_control()
            for key, value in values.items():
                self.skeleton.set_track(track, key, value)
                if track == 0 and key == "speed":
                    self.rate = float(value)
                elif track == 0 and key == "reverse":
                    self.reverse = bool(value)
        elif name == "mix":
            source, target, seconds = args
            if source is None:
                self.default_mix = seconds
                return
            for key in (source, target):
                if key not in self.skeleton.animations:
                    raise unknown("animation", key, self.skeleton.animations)
            self.mixes[source, target] = seconds
        elif name == "skin":
            if isinstance(args[0], str):
                self.skeleton.skin(args[0])
            else:
                self.skeleton.require_control()
                self.skeleton.compose_skin(args[0])
            self.skin = args[0]
        elif name in (
            "attachment",
            "tint",
            "bone",
            "move_bone",
            "follow",
            "constraint",
            "physics",
            "physics_move",
        ):
            self.skeleton.require_control()
            getattr(self, "_" + name)(*args)
        elif name == "track_events":
            self.track_events = bool(args[0])
        elif name == "drag":
            # Without a following bone, pointer tracking has nothing to move.
            if self.follow is not None:
                self._move_bone(self.follow, *args)
        elif name == "restart":
            if self.animation is not None:
                self.skeleton.mix(self.animation, self.loop, 0, 0.0, 1.0)
                self._set_rate(self.rate, self.reverse)
                self._base_mixed = False
            self.time = 0.0
            self.iterations = 0
        elif name == "seek":
            if self.animation is None:
                raise ValueError("Cannot seek without an animation")
            if not math.isfinite(args[0]) or args[0] < 0:
                raise ValueError("Time must be finite and non-negative")
            positions = args[1] if len(args) > 1 else ()
            if positions:
                if not self.skeleton.can_seek_tracks:
                    raise ValueError("Update the Spine bridge for multi-track seeking")
                for track, time in positions:
                    if type(track) is not int or track not in self.overlays:
                        raise ValueError(f"No active overlay on track {track}")
                    if type(time) not in (float, int) or not 0 <= time <= 3.40282346e38:
                        raise ValueError("Invalid overlay time")
            # Changing track time alone keeps the old mix weight. At delta=0
            # that can leave the previous pose visible for every scrub position.
            # Reset track zero only, retaining overlays and the Python queue.
            if self._base_mixed:
                # Replacing the blended entry is an implementation detail of
                # scrubbing, not a new start of the animation.
                self._collect()
                self.skeleton.mix(self.animation, self.loop, 0, 0.0, 1.0)
                for _ in self.skeleton.drain_events():
                    pass
                self._set_rate(self.rate, self.reverse)
                self._base_mixed = False
            target = self._track_time(args[0])
            self.skeleton.seek(target, positions)
            self.time = target
        elif name == "view":
            self.view = args
        elif name == "mirror":
            self.mirrored = bool(args[0])
        elif name == "hit":
            x, y = args
            slot, boxes = None, []
            if self.projection:
                point = self._unproject(x, y)
                slot = self.skeleton.hit(*point)
                boxes = [
                    label
                    for _, label, kind, points, _ in self.skeleton.shapes()
                    if kind == "box" and _inside(points, *point)
                ]
            hit = {"x": x, "y": y, "slot": slot, "boxes": boxes}
            if self.structure is not None and slot:
                hit["bone"] = self.structure.layer(slot).bone
            return hit
        elif name == "slot":
            slot, visible = args
            if slot not in self.skeleton.slots:
                raise unknown("slot", slot, self.skeleton.slots)
            (self._slot_hides.discard if visible else self._slot_hides.add)(slot)
            self._sync_visibility()
        elif name == "reset_visibility":
            self._slot_hides.clear()
            self._bone_hides.clear()
            self._sync_visibility()
        elif name in ("highlight", "bones", "bone_visible"):
            if self.structure is None:
                raise ValueError(self.info["inspection_error"])
            if name == "highlight":
                (slot,) = args
                if slot is not None and slot not in self.skeleton.slots:
                    raise unknown("slot", slot, self.skeleton.slots)
                self.highlight = slot
            elif name == "bones":
                visible, selected = args
                if selected is not None and selected not in self.info["bones"]:
                    raise unknown("bone", selected, self.info["bones"])
                self.bones_visible = bool(visible)
                self.selected_bone = selected if visible else None
            else:
                bone, visible, recursive = args
                if bone not in self.info["bones"]:
                    raise unknown("bone", bone, self.info["bones"])
                if visible:
                    self._bone_hides.pop(bone, None)
                else:
                    self._bone_hides[bone] = bool(recursive)
                self._sync_visibility()
        elif name == "refit":
            self.bounds = None
        else:
            raise ValueError(f"Unknown Spine command: {name}")

    def _attachment(self, slot, value, clear=False):
        self._known_slot(slot)
        try:
            self.skeleton.attach(slot, value, clear=clear)
        except ValueError:
            known = self.structure.attachments if self.structure else ()
            names = dict.fromkeys(a.name for a in known if a.slot == slot)
            if not names or value in names:
                raise
            raise unknown(f"attachment of slot {slot}", value, names) from None

    def _tint(self, slot, light, dark):
        if slot is not None:
            self._known_slot(slot)
        self.skeleton.tint(slot, light, dark)

    def _known_slot(self, name):
        if name not in self.skeleton.slots:
            raise unknown("slot", name, self.skeleton.slots)

    def _known_bone(self, name):
        if name not in self.info.get("bones", (name,)):
            raise unknown("bone", name, self.info["bones"])

    def _bone(self, name, values, mode="set"):
        self._known_bone(name)
        self.skeleton.set_bone(name, values or {}, mode)

    def _move_bone(self, name, x, y):
        self._known_bone(name)
        x, y = self._unproject(x, y)
        self.skeleton.set_bone(name, {"x": x, "y": y}, "world")

    def _follow(self, name):
        previous, self.follow = self.follow, None
        if previous is not None:
            self.skeleton.set_bone(previous, {}, "set")
        if name is not None:
            self._known_bone(name)
            self.skeleton.set_bone(name, {}, "set")  # Validate before storing the name.
            self.follow = name

    def _constraint(self, name, values, kind=None):
        found = [
            index
            for index, (label, family, _) in enumerate(self.skeleton.constraints)
            if label == name and kind in (None, family)
        ]
        if not found:
            labels = dict.fromkeys(label for label, *_ in self.skeleton.constraints)
            raise unknown("constraint", name, labels)
        if values is None:  # Release whatever was held, whichever kind it is.
            for index in found:
                for field in CONSTRAINT_FIELDS:
                    try:
                        self.skeleton.set_constraint(index, field, None)
                    except ValueError:
                        pass
            return
        for field, value in values.items():
            # Older skeletons may reuse a name for constraints of several kinds.
            failures = 0
            for index in found:
                try:
                    self.skeleton.set_constraint(index, field, value)
                except ValueError:
                    failures += 1
            if failures == len(found):
                raise ValueError(f"Constraint {name!r} has no value named {field!r}")

    def _physics(self, enabled, reset=False):
        self.physics = bool(enabled)
        self._shove = (0.0, 0.0)
        self.skeleton.physics(self.physics, reset)

    def _physics_move(self, x, y):
        (x0, y0), (x1, y1) = self._unproject(0, 0), self._unproject(x, y)
        self.skeleton.move_physics(0, 0)  # Report an unsupported family right away.
        # Spine limits a force by the elapsed time, so a paused frame would
        # swallow it. Keep it for the next step that advances.
        dx, dy = self._shove
        self._shove = dx + x1 - x0, dy + y1 - y0

    def get_local_pose(self, *, deform=False):
        return self.skeleton.local_pose(deform=deform)

    def get_shapes(self):
        if not self.projection:
            return ()
        return tuple(
            Shape(
                slot,
                name,
                kind,
                tuple(self._project(*p) for p in points),
                180 - rotation if self.mirrored and kind == "point" else rotation,
            )
            for slot, name, kind, points, rotation in self.skeleton.shapes()
        )

    def _unproject(self, x, y):
        if not self.projection:
            raise ValueError("The skeleton has no visible bounds to project")
        sx, sy, tx, ty = self.projection
        return (x * 2 / self.width - 1 - tx) / sx, (1 - y * 2 / self.height - ty) / sy

    def _collect(self):
        self.events.extend(
            event
            for event in self.skeleton.drain_events()
            if self.track_events or event[0] != "track_event"
        )

    def _sync_visibility(self):
        hidden = self._slot_hides.copy()
        if self.structure:
            for bone, recursive in self._bone_hides.items():
                hidden.update(
                    layer.id for layer in self.structure.list_layers(bone=bone, recursive=recursive)
                )
        for name in hidden ^ self._hidden:
            self.skeleton.slot_visible(name, name not in hidden)
        self._hidden = hidden

    def _project(self, x, y):
        if not self.projection:
            raise ValueError("The skeleton has no visible bounds to project")
        sx, sy, tx, ty = self.projection
        return ((1 + tx + x * sx) * self.width / 2, (1 - ty - y * sy) * self.height / 2)

    def _bones(self, pose):
        if self.structure is None:
            raise ValueError(self.info["inspection_error"])
        return tuple(
            BonePose(
                bone.name,
                self._project(p.x, p.y),
                self._project(p.x + bone.length * p.a, p.y + bone.length * p.c),
                bool(p.active),
            )
            for bone, p in zip(self.structure.bones, pose.bones[: pose.bone_count], strict=True)
        )

    def _points(self, slot):
        if not slot.count or not self.projection:
            return ()
        geometry = self._geometry
        if geometry is None:
            raise ValueError("Render a frame before reading geometry")
        if slot.first < 0 or slot.first + slot.count > geometry.vertex_count or slot.count % 3:
            raise ValueError("Invalid Spine mesh range")
        data = (ctypes.c_float * (slot.count * 11)).from_address(
            geometry.vertices + slot.first * 44
        )
        return tuple(self._project(data[i], data[i + 1]) for i in range(0, len(data), 11))

    def get_mesh(self, identifier):
        pose = self.skeleton.pose()
        for slot in pose.order[: pose.slot_count]:
            if self.skeleton.slots[slot.index] == identifier:
                points = self._points(slot)
                return LayerMesh(
                    identifier, points, tuple((i, i + 1, i + 2) for i in range(0, len(points), 3))
                )
        raise unknown("slot", identifier, self.skeleton.slots)

    def get_pose(self):
        pose = self.skeleton.pose()
        layers = []
        for order, slot in enumerate(pose.order[: pose.slot_count]):
            name = self.skeleton.slots[slot.index]
            points = self._points(slot)
            bounds = LayerMesh(name, points, ()).bounds
            layers.append(
                LayerPose(
                    name,
                    order,
                    slot.attachment.decode() or None,
                    bool(points) and not slot.hidden,
                    bounds,
                )
            )
        return ModelPose(self.time, self.width, self.height, tuple(layers), self._bones(pose))

    def paint_overlay(self, buffer):
        from ..core.overlay import paint

        if not self.projection:
            return
        bones = self._bones(self.skeleton.pose()) if self.bones_visible else ()
        paint(
            buffer,
            self.width,
            self.height,
            structure=self.structure,
            mesh=self.get_mesh(self.highlight) if self.highlight is not None else None,
            bones=bones,
            selected=self.selected_bone,
        )

    def _track_time(self, value):
        duration = self.skeleton.animations.get(self.animation, 0.0)
        return value % duration if self.loop and duration else min(value, duration)

    def draw(self, delta):
        if delta > 0 and any(self._shove):
            self.skeleton.move_physics(*self._shove)
            self._shove = (0.0, 0.0)
        # Split at each queued boundary. An export step may span more than
        # one transition, and its remaining time belongs to the next clip.
        while self.pending and delta > 0 and self.rate:
            name, loop, mix = self.pending[0]
            mix = self._blend(name, mix)
            remaining = max(0.0, self.skeleton.animations.get(self.animation, 0.0) - self.time)
            remaining /= self.rate
            before = max(0.0, remaining - mix)
            if before > delta + 1e-7:
                break
            self.pending.popleft()
            if before > 0:
                self.skeleton.frame(before)
                delta = max(0.0, delta - before)
            self._switch(name, loop, min(remaining, mix))
        frame = self.skeleton.frame(delta)
        self._geometry = frame
        duration = self.skeleton.animations.get(self.animation, 0.0)
        elapsed = self.time + delta * self.rate
        crossed = int(elapsed / duration) if self.loop and duration else 0
        self.iterations += crossed
        self.time = self._track_time(elapsed)
        if not self.bounds:
            self.bounds = _bounds(frame)
        if self.bounds:
            cx, cy, w, h = self.bounds
            zoom, x, y = self.view
            scale = self.fit * zoom * 2 * min(self.width / w, self.height / h)
            sx, sy = scale / self.width, scale / self.height
            if self.mirrored:
                sx = -sx
            self.projection = (sx, sy, x - cx * sx, y - cy * sy)
        if self.projection and frame.vertex_count:
            GL.glUniform4f(self.transform, *self.projection)
            glBufferData(
                GL.GL_ARRAY_BUFFER,
                frame.vertex_count * 44,
                ctypes.c_void_p(frame.vertices),
                GL.GL_STREAM_DRAW,
            )
            for index in range(frame.batch_count):
                batch = frame.batches[index]
                texture, flag = self.textures[batch.page]
                GL.glUniform1i(self.pma, int(flag))
                GL.glBindTexture(GL.GL_TEXTURE_2D, texture)
                GL.glBlendFuncSeparate(*_BLEND[batch.blend], GL.GL_ONE, GL.GL_ONE_MINUS_SRC_ALPHA)
                GL.glDrawArrays(GL.GL_TRIANGLES, batch.first, batch.count)
        self._collect()
        events, self.events = self.events, []
        return {
            "_events": events,
            "queue": [v[0] for v in self.pending],
            "return_to": next((name for name, loop, _ in self.pending if loop), None)
            if not self.loop
            else None,
            "bones_visible": self.bones_visible,
            "selected_bone": self.selected_bone,
            "highlight": self.highlight,
            "hidden_slots": sorted(self._hidden),
            "direct_hidden_slots": sorted(self._slot_hides),
            "hidden_bones": dict(self._bone_hides),
            "overlays": {str(index): name for index, name in self.overlays.items()},
            "time": self.time,
            "iterations": self.iterations,
            "loops_crossed": crossed,
            "loop": self.loop,
            "duration": self.skeleton.animations.get(self.animation, 0.0),
            "completed": bool(
                not self.loop
                and not self.pending
                and self.animation is not None
                and self.time >= self.skeleton.animations[self.animation]
            ),
            "skin": self.skin,
            "speed": self.rate,
            "reverse": self.reverse,
            "follow": self.follow,
            "physics": self.physics,
            "animation": self.animation,
            "vertices": frame.vertex_count,
            "batches": frame.batch_count,
        }

    def close(self):
        self.skeleton.close()
        if self.textures:
            GL.glDeleteTextures([tex for tex, _ in self.textures])
        if self.program:
            GL.glDeleteProgram(self.program)
        if self.vbo:
            GL.glDeleteBuffers(1, [self.vbo])
        if self.vao:
            GL.glDeleteVertexArrays(1, [self.vao])
