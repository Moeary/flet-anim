"""Live2D playback over the local Cubism bridge. Only instantiated in the worker."""

import json
import math
import random
from pathlib import Path
from typing import Any

import numpy as np
from OpenGL import GL
from OpenGL.GL.EXT.framebuffer_object import glGenerateMipmapEXT
from PIL import Image

from ..actions import _live_labels
from ..core._names import unknown
from ..structure import LayerMesh, LayerPose, ModelPose
from . import opacity
from ._native import ADD, ADD_AFTER_PHYSICS, HOLD
from .inspection import labels
from .resources import motion_entries, motion_metadata, physics_outputs, stem, user_data
from .speech import RATE, level_at, read_levels

FORCE = 3


def _group(settings, name, fallback, parameters):
    """Parameters of an editor group, or the standard ones if the file has no such group."""
    groups = settings.get("Groups")
    found = None
    for group in groups if isinstance(groups, list) else ():
        if (
            isinstance(group, dict)
            and group.get("Target") == "Parameter"
            and group.get("Name") == name
        ):
            ids = group.get("Ids")
            found = (found or []) + [
                p for p in (ids if isinstance(ids, list) else ()) if p in parameters
            ]
    return list(dict.fromkeys([p for p in fallback if p in parameters] if found is None else found))


def _mouth_parameters(settings, parameters):
    names = ("ParamMouthOpenY", "PARAM_MOUTH_OPEN_Y")
    return _group(settings, "LipSync", names, parameters) or [p for p in names if p in parameters]


def _eye_parameters(settings, parameters):
    """An empty group is the author's choice not to blink."""
    names = ("ParamEyeLOpen", "ParamEyeROpen", "PARAM_EYE_L_OPEN", "PARAM_EYE_R_OPEN")
    return _group(settings, "EyeBlink", names, parameters)


def _hit_areas(settings, drawables):
    """ArtMesh indices by area name."""
    areas: dict[str, list[int]] = {}
    rows = settings.get("HitAreas")
    for row in rows if isinstance(rows, list) else ():
        if isinstance(row, dict) and isinstance(row.get("Name"), str) and row["Name"]:
            found = areas.setdefault(row["Name"], [])
            if row.get("Id") in drawables:
                found.append(drawables[row["Id"]])
    return areas


def _upload(path):
    """Upload one atlas page for trilinear minification."""
    with Image.open(path) as source:
        rgba = source.convert("RGBA")
    texture = GL.glGenTextures(1)
    GL.glBindTexture(GL.GL_TEXTURE_2D, texture)
    GL.glTexImage2D(
        GL.GL_TEXTURE_2D,
        0,
        GL.GL_RGBA,
        *rgba.size,
        0,
        GL.GL_RGBA,
        GL.GL_UNSIGNED_BYTE,
        rgba.tobytes(),
    )
    # Apple's legacy profile only has the EXT name.
    mipmap = GL.glGenerateMipmap if bool(GL.glGenerateMipmap) else glGenerateMipmapEXT
    mipmap(GL.GL_TEXTURE_2D)
    GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MIN_FILTER, GL.GL_LINEAR_MIPMAP_LINEAR)
    GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MAG_FILTER, GL.GL_LINEAR)
    return int(texture)


# Less than half a step of an 8-bit channel. Faded layers may keep such a remainder.
FAINT = 0.5 / 255


def _contains(points, triangles, x, y):
    """Whether any triangle of a mesh covers the point."""
    if not len(triangles) or not (
        (points.min(axis=0) <= (x, y)).all() and (points.max(axis=0) >= (x, y)).all()
    ):
        return False
    a, b, c = (points[triangles[:, i]].astype(float) for i in range(3))
    sides = [
        (q[:, 0] - p[:, 0]) * (y - p[:, 1]) - (q[:, 1] - p[:, 1]) * (x - p[:, 0])
        for p, q in ((a, b), (b, c), (c, a))
    ]
    area = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
    inside = np.all(np.array(sides) * np.sign(area) >= 0, axis=0)
    return bool((inside & (area != 0)).any())


class Renderer:
    def __init__(
        self,
        width,
        height,
        *,
        src,
        sdk,
        auto_blink=True,
        auto_breath=True,
        lip_sync_ids=None,
        motion=None,
        expression=None,
        loop=False,
        shuffle=False,
        extra_motions=None,
        extra_expressions=None,
        physics=True,
        motion_lip_sync=False,
        mirrored=False,
    ):
        self.mirrored = bool(mirrored)
        self._offset = (0.0, 0.0)
        self.width, self.height = width, height
        self.highlight = None
        self._scale = 1.0
        self.model: Any = None
        self._textures: list[int] = []
        self.parameters = {}
        self.lip_sync = None
        self.auto_blink = bool(auto_blink)
        self.auto_breath = bool(auto_breath)
        self.iterations = 0
        self.opacities = {}
        self._hidden: set[int] = set()
        self.events = []
        self.playing = False
        self._start_pending = False
        self.repeat = None
        self.return_to: tuple[str, int] | None = None
        self.motion: tuple[str, int, bool] | None = None
        self.expression: str | list[str] | None = None
        # Expression names by blending channel, and the rest of a temporary one.
        self._shown: dict[int, str] = {}
        self._temporary: float | None = None
        self.elapsed = 0.0
        self.priority = 0
        self.shuffle: str | bool = False
        self.return_shuffle: str | bool = False
        self.offsets = {}
        self.physics = True
        self.motion_lip_sync = bool(motion_lip_sync)
        self._tint = None
        self._model_opacity = 1.0
        self._opacity_curves: dict[
            tuple[str, int], tuple[opacity.Curve | None, dict[int, opacity.Curve]]
        ] = {}
        self._motion_parts: set[int] = set()
        self._posed_parts: set[str] = set()
        self._colors: dict[tuple[str, int], tuple] = {}
        # Levels, position, gain and whether the sound belongs to the motion.
        self._speech: tuple[list[float], float, float, bool] | None = None
        self._pending: list[tuple[float, str]] = []
        self._random = random.Random()
        try:
            src = Path(src)
            settings = json.loads(src.read_text(encoding="utf-8-sig"))
            refs = settings["FileReferences"]
            data = (src.parent / refs["Moc"]).read_bytes()
            self.model = m = sdk.model(data)
            self.structure = labels(m.structure, src, settings)
            self._drawables = {layer.id: layer.index for layer in self.structure.layers}
            self._order = {p.id: p.index for p in self.structure.parameters}
            self._parts = {p.id: p.index for p in self.structure.parts}
            parameters = {
                p.id: [p.minimum, p.maximum, p.default] for p in self.structure.parameters
            }
            self._areas = _hit_areas(settings, self._drawables)
            mouth = _mouth_parameters(settings, parameters)
            m.groups(_eye_parameters(settings, parameters), mouth)
            self.info = {
                "version": 3,
                "moc": self.structure.version,
                "sdk": sdk.version,
                "reset_dynamics": getattr(m, "can_reset_dynamics", False) is True,
                "parameters": parameters,
                "parts": list(self._parts),
                "hit_areas": list(self._areas),
                "lip_sync_ids": mouth,
                "drawables": list(self._drawables),
                "structure": self.structure.to_dict(),
            }
            self._load_resources(src, settings, extra_motions or {}, extra_expressions or {})
            if lip_sync_ids:
                for name in lip_sync_ids:
                    if name not in parameters:
                        raise unknown("lip sync parameter", name, parameters)
                self.info["lip_sync_ids"] = lip_sync_ids
            self._textures = [_upload(src.parent / name) for name in refs["Textures"]]
            m.start_renderer(width, height, self._textures)
            self._place()
            if not physics:
                self.command("physics", False)
            if motion is not None:
                self.command("motion", *motion, loop)
            elif shuffle is not False:
                self.command("random", shuffle, True)
            if expression is not None:
                self.command("expression", expression)
        except BaseException:
            self.close()
            raise

    def _load_resources(self, src, settings, extra_motions, extra_expressions):
        """Index every file, then load motions and expressions when they are first used."""
        refs = settings["FileReferences"]
        for key, load in (("Physics", self.model.load_physics), ("Pose", self.model.load_pose)):
            if isinstance(name := refs.get(key), str) and name:
                if key == "Pose":

                    def load_pose(data):
                        self._posed_parts = opacity.pose_ids(data)
                        return self.model.load_pose(data)

                    self._read(src.parent / name, load_pose)
                else:
                    self._read(src.parent / name, load)
        labels_by_group = {name: list(rows) for name, rows in _live_labels(settings).items()}
        groups = refs.get("Motions")
        counts = {
            name: len(rows)
            for name, rows in (groups.items() if isinstance(groups, dict) else ())
            if isinstance(rows, list) and rows
        }
        self._files: dict[tuple[str, int], tuple[Path, float, float]] = {}
        self._loaded: dict[tuple[str, int], int] = {}
        self._broken: set[tuple[str, int]] = set()
        self._timing: dict[
            tuple[str, int], tuple[float | None, list[tuple[float, str]], float | None]
        ] = {}
        self._sounds: dict[tuple[str, int], Path] = {}
        self._levels: dict[Path, list[float]] = {}
        for group, index, file, sound in motion_entries(settings):
            if file:
                entry, path = groups[group][index], src.parent / file
                fades = (entry.get("FadeInTime"), entry.get("FadeOutTime"))
                self._files[group, index] = (
                    path,
                    *(float(v) if isinstance(v, (int, float)) else -1.0 for v in fades),
                )
                self._timing[group, index] = motion_metadata(path)
            if sound and (src.parent / sound).is_file():
                self._sounds[group, index] = (src.parent / sound).resolve()
        for group, files in extra_motions.items():
            for file in files:
                index, path = counts.get(group, 0), Path(file)
                if not path.is_file():
                    raise ValueError(f"Cannot load the motion {path.name}")
                counts[group] = index + 1
                titles = labels_by_group.setdefault(group, [])
                titles.extend([""] * (index - len(titles)))
                titles[index:] = [stem(path)]
                self._files[group, index] = (path, -1.0, -1.0)
                self._timing[group, index] = motion_metadata(path)
        self._expressions: dict[str, Path] = {}
        rows = refs.get("Expressions")
        for row in rows if isinstance(rows, list) else ():
            if isinstance(row, dict) and isinstance(row.get("File"), str):
                name = row.get("Name")
                name = name if isinstance(name, str) and name else stem(Path(row["File"]))
                self._expressions[name] = src.parent / row["File"]
        for name, file in extra_expressions.items():
            if not Path(file).is_file():
                raise FileNotFoundError(f"Missing Live2D expression: {Path(file).name}")
            self._expressions[name] = Path(file)
        self._faces: dict[str | float, int] = {}
        self._fades: dict[str, float] = {}
        self._fade_in: dict[str, float] = {}
        self._transition = 0.0
        self.info["motions"] = counts
        self.info["motion_labels"] = labels_by_group
        self.info["expressions"] = list(self._expressions)
        self.info["motion_durations"] = {
            group: [self._timing.get((group, i), (None,))[0] for i in range(count)]
            for group, count in counts.items()
        }
        self.info["motion_sounds"] = [
            [group, index, str(path)] for (group, index), path in self._sounds.items()
        ]
        self.info["events"] = sorted(
            {value for _, rows, _ in self._timing.values() for _, value in rows}
        )
        self.info["user_data"] = user_data(src, settings)
        self._physics_outputs = physics_outputs(src, settings)

    @staticmethod
    def _read(path, load):
        try:
            return load(path.read_bytes())
        except FileNotFoundError as exc:
            raise FileNotFoundError(f"Missing Live2D asset: {path.name}") from exc
        except (OSError, ValueError, KeyError, TypeError, IndexError) as exc:
            detail = exc if isinstance(exc, (OSError, ValueError)) else "incomplete data"
            raise ValueError(f"Cannot load {path.name}: {detail}") from exc

    def _motion(self, group, index):
        """The bridge index of a motion, loading its file on first use."""
        key = group, index
        counts = self.info["motions"]
        if group not in counts:
            raise unknown("motion group", group, counts)
        if type(index) is not int or not 0 <= index < counts[group]:
            raise ValueError(
                f"Unknown motion {group}[{index}]. The group has {counts[group]}, counted from 0"
            )
        if key not in self._loaded:
            try:
                if key not in self._files:
                    raise ValueError(f"Motion {group!r}[{index}] has no file")
                path, *fades = self._files[key]

                def load(data):
                    tracks = opacity.channels(data, self._parts, self._posed_parts)
                    motion = self.model.add_motion(data, *fades)
                    self._opacity_curves[key] = tracks
                    return motion

                self._loaded[key] = self._read(path, load)
            except (OSError, ValueError) as exc:
                self._broken.add(key)
                raise ValueError(str(exc)) from exc
        return self._loaded[key]

    def _choose(self, group):
        """Pick a motion, avoiding an immediate repeat when there is an alternative."""
        counts = self.info["motions"]
        if group is not True and group not in counts:
            raise unknown("motion group", group, counts)
        groups = counts if group is True else [group]
        options = [(g, i) for g in groups for i in range(counts[g]) if (g, i) not in self._broken]
        if not options:
            raise ValueError("The model has no motions to choose from")
        current = self.motion[:2] if self.motion else None
        return self._random.choice([o for o in options if o != current] or options)

    def _random_motion(self, group, loop, *priority):
        """Start a chosen motion, reporting and skipping files that cannot be loaded."""
        while True:
            chosen = self._choose(group)
            try:
                self.command("motion", *chosen, loop, *priority)
                return chosen
            except ValueError as exc:
                if chosen not in self._broken:
                    raise
                self.events.append(["error", str(exc)])

    def _part(self, name):
        if name not in self._parts:
            raise unknown("part", name, self._parts)
        return self._parts[name]

    def _paint(self, released):
        """Reapply every color in call order, because a Part also colors its children."""
        self.model.color(*released, None, None)
        for kind in ("part", "layer"):
            for (target, index), (multiply, screen) in self._colors.items():
                if target == kind:
                    self.model.color(kind, index, multiply, screen)

    def _face(self, name):
        """The bridge index of an expression, loading its file on first use."""
        if name not in self._faces:
            path = self._expressions[name]

            def load(data):
                settings = json.loads(data.decode("utf-8-sig"))
                self._fades[name] = float(settings.get("FadeOutTime", 1.0))
                self._fade_in[name] = float(settings.get("FadeInTime", 1.0))
                return self.model.add_expression(data)

            self._faces[name] = self._read(path, load)
        return self._faces[name]

    def _blank(self, fade):
        """An expression without parameters, to fade out the previous one."""
        if fade not in self._faces:
            empty = {"FadeInTime": fade, "FadeOutTime": fade, "Parameters": []}
            self._faces[fade] = self.model.add_expression(json.dumps(empty).encode())
        return self._faces[fade]

    def _show(self, value):
        """Expressions in different channels add up. One channel cross-fades."""
        names = [value] if isinstance(value, str) else list(value or ())
        channels = list(self._expressions)
        wanted = {0: names[0]} if len(names) == 1 else {channels.index(n) + 1: n for n in names}
        loaded = {channel: self._face(name) for channel, name in wanted.items()}
        for channel, name in self._shown.items():
            if channel not in wanted:
                self.model.show_expression(channel, self._blank(self._fades[name]))
        for channel, name in wanted.items():
            if self._shown.get(channel) != name:
                self.model.show_expression(channel, loaded[channel])
        if wanted != self._shown:
            self._start_pending = True
            self._transition = max(
                1.0,
                self._transition,
                *(self._fades[n] for n in self._shown.values()),
                *(self._fade_in[n] for n in wanted.values()),
            )
        self._shown = wanted

    def _settle_expression(self):
        """Finish a fade on a still frame without advancing motion or physics."""
        if self._transition:
            # Cubism sets the start time on the first update of a channel.
            self.model.advance(0.0, physics=False, face=0.0)
            self.model.advance(0.0, physics=False, face=min(self._transition, 3600.0))
            self._transition = 0.0

    def _set_expression(self, value, duration=None):
        names = [value] if isinstance(value, str) else list(value or ())
        for name in names:
            if name not in self._expressions:
                raise unknown("expression", name, self._expressions)
        if duration is not None and (len(names) != 1 or not 0 < duration <= 3600):
            raise ValueError("Invalid temporary expression duration")
        self._show(names)
        self._temporary = duration
        if duration is None:
            self.expression = names if len(names) > 1 else names[0] if names else None

    def _speak(self, path, offset, gain, *, motion=False):
        if not self.info["lip_sync_ids"]:
            raise ValueError("No lip sync parameters in this model")
        if path not in self._levels:
            self._levels[path] = read_levels(path)
        self._speech = (self._levels[path], offset, gain, motion)

    def _follow_sound(self, offset):
        """Drive the mouth from the motion's own sound, unless speak() is active."""
        sound = self._sounds.get(self.motion[:2]) if self.motion else None
        if not self.motion_lip_sync or not sound or not self.info["lip_sync_ids"]:
            return
        if self._speech is None or self._speech[3]:
            try:
                self._speak(sound, offset, 1.0, motion=True)
            except (OSError, ValueError) as exc:
                self.events.append(["error", str(exc)])

    def _seek(self, seconds):
        duration = self._duration()
        if not self.motion or duration is None:
            raise ValueError("The current motion has no seekable timeline")
        group, index, loop = self.motion
        seconds = math.fmod(seconds, duration) if loop else min(seconds, duration)
        m, motion = self.model, self._motion(group, index)
        m.stop_motions()
        m.reset_pose()
        # Motions fade in over the saved pose. Start from the defaults so that
        # the same time always shows the same frame.
        m.reset_parameters()
        m.start_motion(motion)
        # The first update fixes the start time. Simulating the last seconds
        # lets hair and cloth follow the motion instead of jumping.
        self._advance(0.0, seeking=True)
        position = max(0.0, seconds - 4.0)
        if position:
            self._advance(position, seeking=True)
        while position < seconds:
            step = min(1 / 30, seconds - position)
            self._advance(step, seeking=True)
            position += step
        self.elapsed, self.playing = seconds, True
        self._pending = [e for e in self._timing[group, index][1] if e[0] > seconds]
        self._follow_sound(seconds)

    def _duration(self):
        return self._timing.get(self.motion[:2], (None,))[0] if self.motion else None

    def command(self, name, *args):
        m = self.model
        if name == "one_shot":
            group, index, resume = args
            shuffle: str | bool = False
            if resume is None:
                resume = self.return_to or self.repeat
                shuffle = self.shuffle or self.return_shuffle
            if resume is not None:
                idle, num = resume
                self._motion(idle, num)
            self.command("motion", group, index, False)
            if resume is not None:
                self.return_to = (idle, num)
                self.return_shuffle = shuffle
        elif name == "random":
            group, loop, *rest = args
            chosen = self._random_motion(group, loop, *rest)
            if loop and self.motion == (*chosen, loop):
                self.shuffle = group
        elif name == "motion":
            group, index, loop, *rest = args
            priority = rest[0] if rest else FORCE
            number = self._motion(group, index)
            if priority < FORCE and self.playing and priority <= self.priority:
                return  # Like the Cubism samples, only a higher priority interrupts.
            self.iterations = 0
            self._end_motion("replaced")
            m.start_motion(number)
            self._start_pending = True
            duration, timed, _ = self._timing.get((group, index), (None, [], None))
            sound = self._sounds.get((group, index))
            self.events.append(
                [
                    "motion_start",
                    {
                        "group": group,
                        "index": index,
                        "duration": duration,
                        "sound": str(sound) if sound else None,
                    },
                ]
            )
            self._pending = list(timed)
            self.playing = True
            self.priority = priority
            self.shuffle = self.return_shuffle = False
            self.motion = (group, index, loop)
            self.elapsed = 0.0
            self.return_to = None
            self.repeat = (group, index) if loop else None
            self._follow_sound(0.0)
        elif name == "restart":
            m.stop_motions()
            m.reset_pose()
            self.elapsed = 0.0
            if self.motion:
                shuffle, priority = self.shuffle, self.priority
                self.command("motion", *self.motion)
                self.shuffle, self.priority = shuffle, priority or FORCE
        elif name == "seek":
            self._seek(*args)
        elif name == "reset_dynamics":
            m.reset_dynamics()
        elif name == "reset_visibility":
            for index in self._hidden:
                self._restore_part(index)
            self._hidden.clear()
        elif name in ("part", "part_visible"):
            part, value = args
            index = self._part(part)
            if name == "part_visible":
                if value:
                    if index in self._hidden:
                        self._hidden.remove(index)
                        self._restore_part(index)
                else:
                    self._hidden.add(index)
            elif value is None:
                self.opacities.pop(index, None)
                self._restore_part(index)
            elif 0 <= value <= 1:
                self.opacities[index] = float(value)
            else:
                raise ValueError("Expected opacity between 0 and 1")
        elif name == "reset_parameters":
            self.parameters.clear()
            self.offsets.clear()
            self.lip_sync = None
            self._speech = None
            m.reset_parameters()
        elif name == "lip_sync":
            (level,) = args
            if level is not None and not 0 <= level <= 1:
                raise ValueError("Expected a lip sync level between 0 and 1")
            if level is not None and not self.info["lip_sync_ids"]:
                raise ValueError("No lip sync parameters in this model")
            self.lip_sync = level
        elif name == "speak":
            src, delay, gain = args
            self._speech = None
            if src is not None:
                self._speak(Path(src), -delay, gain)
        elif name == "physics":
            self.physics = bool(args[0])
        elif name == "tint":
            self._tint = None if args[0] is None and args[1] is None else tuple(args)
        elif name == "color":
            kind, identifier, color, *rest = args
            screen = rest[0] if rest else None
            if kind == "part":
                key = kind, self._part(identifier)
            elif identifier in self._drawables:
                key = kind, self._drawables[identifier]
            else:
                raise unknown("ArtMesh", identifier, self._drawables)
            self._colors.pop(key, None)
            if color is not None or screen is not None:
                self._colors[key] = (color, screen)
            self._paint(key)
        elif name == "stop_motion":
            self.iterations = 0
            self._end_motion("stopped")
            self.motion = None
            self.repeat = None
            self.return_to = None
            self.shuffle = self.return_shuffle = False
            m.stop_motions()
        elif name == "expression":
            self._set_expression(*args)
        elif name == "settle_expression":
            self._settle_expression()
        elif name == "offset":
            param, value = args
            if param not in self.info["parameters"]:
                raise unknown("parameter", param, self.info["parameters"])
            if value is None:
                self.offsets.pop(param, None)
            else:
                self.offsets[param] = value
        elif name == "parameter":
            param, value = args
            if param not in self.info["parameters"]:
                raise unknown("parameter", param, self.info["parameters"])
            if value is None:
                self.parameters.pop(param, None)
            else:
                lo, hi, _ = self.info["parameters"][param]
                if not math.isfinite(value):
                    raise ValueError("Parameter must be finite")
                self.parameters[param] = max(lo, min(hi, value))
        elif name == "highlight":
            (identifier,) = args
            if identifier is not None and identifier not in self._drawables:
                raise unknown("ArtMesh", identifier, self._drawables)
            self.highlight = identifier
        elif name == "drag":
            # As in the official samples, the height spans -1 to 1 with y up.
            x, y = self._column(args[0]), args[1]
            m.gaze((x - self.width / 2) * 2 / self.height, (self.height / 2 - y) * 2 / self.height)
        elif name == "hit":
            return {"x": args[0], "y": args[1], **self._hit(*args)}
        elif name == "view":
            scale, x, y = args
            self._scale, self._offset = scale, (x, y)
            self._place()
        elif name == "mirror":
            self.mirrored = bool(args[0])
            self._place()
        elif name == "blink":
            self.auto_blink = bool(args[0])
        elif name == "breath":
            self.auto_breath = bool(args[0])
        else:
            raise ValueError(f"Unknown Live2D command: {name}")

    def _column(self, x):
        """Map a displayed column to the unmirrored picture the SDK draws."""
        return self.width - x if self.mirrored else x

    def _place(self):
        """Fit the canvas into the view. The matrix is column-major like in GL."""
        width, height, left, top = self.model.canvas
        x, y = self._offset
        aspect = self.width / self.height
        fit = min(2 * max(aspect, 1) / width, 2 * max(1 / aspect, 1) / height)
        fit *= self._scale
        sx, sy = fit * min(1 / aspect, 1), fit * min(aspect, 1)
        x = (-x if self.mirrored else x) - left * sx
        self._matrix = [sx, 0, 0, 0, 0, sy, 0, 0, 0, 0, 1, 0, x, y - top * sy, 0, 1]

    def get_parameters(self):
        """Values of the latest pose, including motion, physics and overrides."""
        return dict(zip(self._order, self.model.parameters, strict=True))

    @property
    def tint(self):
        """Apply model opacity once, to the composited frame including clipped ArtMeshes."""
        if self._model_opacity == 1.0:
            return self._tint
        multiply, screen = self._tint or (None, None)
        r, g, b, alpha = multiply or (1.0, 1.0, 1.0, 1.0)
        return (r, g, b, alpha * self._model_opacity), screen

    def _motion_opacity(self) -> float:
        tracks = self._opacity_curves.get(self.motion[:2]) if self.motion else None
        if not self._motion_parts and (not tracks or not tracks[1]):
            return tracks[0].at(self.elapsed) if tracks and tracks[0] else 1.0
        active: set[int] = set()
        value = 1.0
        if tracks:
            model, direct = tracks
            if model is not None:
                value = model.at(self.elapsed)
            for index, curve in direct.items():
                self.model.set_part_opacity(index, curve.at(self.elapsed))
                active.add(index)
        for index in self._motion_parts - active:
            self._restore_part(index)
        self._motion_parts = active
        return value

    def _restore_part(self, index):
        self.model.set_part_opacity(
            index, self.opacities.get(index, self.structure.parts[index].opacity)
        )

    def _vertices(self, index):
        """Deformed vertices in frame pixels."""
        m = self._matrix
        points = self.model.vertices(index).astype(float)
        x = points[:, 0] * m[0] + m[12]
        y = points[:, 1] * m[5] + m[13]
        if self.mirrored:
            x = -x
        pixels = np.stack(((x + 1) * self.width / 2, (1 - y) * self.height / 2), axis=1)
        return tuple(map(tuple, pixels.tolist()))

    def _hit(self, column, row):
        """ArtMeshes and Parts below a pixel, front to back, and the named areas."""
        m, model = self._matrix, self.model
        x = (self._column(column) / self.width * 2 - 1 - m[12]) / m[0]
        y = (1 - row / self.height * 2 - m[13]) / m[5]
        layers, parts = self.structure.layers, model.part_opacities
        alpha, orders = model.opacities, model.orders
        hit = [
            i
            for i in sorted(range(len(layers)), key=lambda i: -orders[i])
            if alpha[i] * self._model_opacity > FAINT
            and _contains(model.vertices(i), model.triangles(i), x, y)
        ]
        areas = []
        for name, meshes in self._areas.items():
            # Like the official samples, the bounding box of the area counts.
            for points in map(model.vertices, meshes):
                if (points.min(axis=0) <= (x, y)).all() and (points.max(axis=0) >= (x, y)).all():
                    areas.append(name)
                    break
        owners = (layers[i].part for i in hit)
        return {
            "drawables": [layers[i].id for i in hit],
            "parts": [p for p in dict.fromkeys(owners) if p and parts[self._parts[p]] > FAINT],
            "areas": areas,
        }

    def get_mesh(self, identifier):
        if identifier not in self._drawables:
            raise unknown("ArtMesh", identifier, self._drawables)
        index = self._drawables[identifier]
        vertices = self._vertices(index)
        triangles = self.model.triangles(index)
        if len(triangles) and triangles.max() >= len(vertices):
            raise ValueError("Invalid ArtMesh triangle index")
        return LayerMesh(identifier, vertices, tuple(map(tuple, triangles.tolist())))

    def get_pose(self):
        alpha, orders = self.model.opacities, self.model.orders
        return ModelPose(
            self.elapsed,
            self.width,
            self.height,
            tuple(
                LayerPose(
                    identifier,
                    orders[index],
                    None,
                    alpha[index] * self._model_opacity > FAINT,
                    LayerMesh(identifier, self._vertices(index), ()).bounds,
                )
                for identifier, index in self._drawables.items()
            ),
        )

    def paint_overlay(self, buffer):
        from ..core.overlay import paint

        paint(buffer, self.width, self.height, mesh=self.get_mesh(self.highlight))

    def _end_motion(self, reason):
        if self.playing and self.motion:
            group, index, _ = self.motion
            self.events.append(["motion_end", {"group": group, "index": index, "reason": reason}])
        self.playing = False
        if self._speech and self._speech[3]:
            self._speech = None

    def _mouth(self):
        if self.lip_sync is not None or self._speech is None:
            return self.lip_sync
        levels, position, gain, _ = self._speech
        return min(1.0, level_at(levels, position) * gain)

    def _pose(self):
        pose = {}
        mouth = self._mouth()
        if mouth is not None:
            for param in self.info["lip_sync_ids"]:
                lo, hi, _ = self.info["parameters"][param]
                pose[param] = lo + mouth * (hi - lo)
        pose.update(self.parameters)
        return pose

    def _advance(self, delta, *, seeking=False):
        """Update the model, letting physics react to held parameters."""
        pose = self._pose()
        outputs = self._physics_outputs if self.physics else ()
        changes = [(self._order[name], HOLD, value) for name, value in pose.items()]
        changes += [
            (self._order[name], ADD_AFTER_PHYSICS if name in outputs else ADD, value)
            for name, value in self.offsets.items()
            if name not in pose
        ]
        self.model.advance(
            delta,
            changes,
            blink=self.auto_blink,
            breath=self.auto_breath,
            physics=self.physics,
            face=0.0 if seeking else delta,
        )
        self._start_pending = False
        if not seeking:
            self._transition = max(0.0, self._transition - delta)
        return pose

    def _timed_events(self, finished):
        """Motion user data passed since the previous frame."""
        if self.motion is None:
            return
        group, index, _ = self.motion
        while self._pending and (finished or self._pending[0][0] <= self.elapsed):
            time, value = self._pending.pop(0)
            self.events.append(
                ["animation_event", {"name": value, "time": time, "group": group, "index": index}]
            )

    def draw(self, delta):
        m = self.model
        if self.return_to and not self.playing:
            if (shuffle := self.return_shuffle) is not False:
                self.command("random", shuffle, True)
            else:
                self.command("motion", *self.return_to, True)
        elif self.repeat and not self.playing:
            count, priority, shuffle = self.iterations, self.priority, self.shuffle
            if shuffle is False:
                self.command("motion", *self.repeat, True, priority or FORCE)
            else:
                self._random_motion(shuffle, True, priority or FORCE)
            self.iterations, self.shuffle = count, shuffle
        # Cubism anchors a new motion or expression on its first update.
        # A session may request a nonzero time in that very first frame.
        if self._start_pending and delta:
            self._advance(0.0)
        self.elapsed += delta
        pose = self._advance(delta)
        if self._temporary is not None:
            self._temporary -= delta
            if self._temporary < 1e-6:  # Tolerate the rounding of summed frame times.
                self._temporary = None
                self._show(self.expression)
        speaking = self._speech is not None
        mouth = self._mouth()
        if self._speech:
            levels, position, gain, owned = self._speech
            position += delta
            self._speech = (levels, position, gain, owned)
            if position * RATE >= len(levels):
                self._speech = None
                if not owned:
                    self.events.append(["speech_end", {}])
        self._model_opacity = self._motion_opacity()
        for index, value in self.opacities.items():
            m.set_part_opacity(index, value)
        for index in self._hidden:
            m.set_part_opacity(index, 0.0)
        m.deform()
        m.draw(self._matrix)
        finished = m.motion_finished()
        crossed = int(bool(finished and self.playing and self.repeat))
        self.iterations += crossed
        if self.playing:
            self._timed_events(finished)
        if finished:
            self._end_motion("finished")
        events, self.events = self.events, []
        return {
            "time": self.elapsed,
            "duration": self._duration(),
            "motion_fps": self._timing[self.motion[:2]][2] if self.motion else None,
            "model_opacity": self._model_opacity,
            "shuffle": self.shuffle or self.return_shuffle,
            "physics": self.physics,
            "speaking": speaking,
            "mouth": mouth,
            "motion_finished": finished,
            "auto_blink": self.auto_blink,
            "auto_breath": self.auto_breath,
            "return_to": self.return_to,
            "expression": self.expression,
            "iterations": self.iterations,
            "loops_crossed": crossed,
            "parameters": pose,
            "parameter_overrides": self.parameters.copy(),
            "parameter_offsets": self.offsets.copy(),
            "lip_sync": self.lip_sync,
            "highlight": self.highlight,
            "hidden_parts": [self.info["parts"][i] for i in sorted(self._hidden)],
            "loop": self.repeat is not None,
            "motion": self.motion[:2] if self.motion else None,
            "_events": events,
        }

    def close(self):
        if self.model is not None:
            self.model.close()
        if self._textures:
            GL.glDeleteTextures(self._textures)
            self._textures = []
        self.model = None
