"""Native live2d-py backend. This module is only instantiated in the worker."""

import json
import math
import random
from pathlib import Path

from ..actions import _live_labels
from ..structure import LayerMesh, LayerPose, ModelPose
from .inspection import core_path, from_sdk, labels, read_live
from .resources import motion_entries, motion_timing, physics_outputs, stem, user_data
from .speech import RATE, level_at, read_levels

FORCE = 3
WHITE = (1.0, 1.0, 1.0)


def validate_source(src: str) -> Path:
    path = Path(src).resolve(strict=True)
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError(f"Invalid Live2D model settings: {path.name}")
    refs = data.get("FileReferences")
    if isinstance(refs, dict):
        moc, textures = refs.get("Moc"), refs.get("Textures")
    else:
        moc, textures = data.get("model"), data.get("textures")
    if not isinstance(moc, str) or not moc.lower().endswith((".moc", ".moc3")):
        raise ValueError("Expected a model JSON referencing .moc or .moc3")
    if not isinstance(textures, list) or not textures:
        raise ValueError("Missing Live2D texture list")
    for name in [moc, *textures]:
        if not isinstance(name, str) or not (path.parent / name).is_file():
            raise FileNotFoundError(f"Missing Live2D asset: {name}")
    return path


def _interaction_info(settings, parameters):
    def records(key):
        entries = settings.get(key)
        if isinstance(entries, list):
            yield from (entry for entry in entries if isinstance(entry, dict))

    names = []
    for collection, key in (("HitAreas", "Name"), ("hit_areas", "name")):
        for item in records(collection):
            name = item.get(key)
            if isinstance(name, str) and name:
                names.append(name)
    lips: list[str] = []
    for group in records("Groups"):
        if group.get("Target") == "Parameter" and group.get("Name") == "LipSync":
            ids = group.get("Ids")
            if isinstance(ids, list):
                lips.extend(p for p in ids if isinstance(p, str) and p in parameters)
    if not lips:
        lips = [p for p in ("ParamMouthOpenY", "PARAM_MOUTH_OPEN_Y") if p in parameters]
    return {"hit_areas": list(dict.fromkeys(names)), "lip_sync_ids": list(dict.fromkeys(lips))}


class Renderer:
    def __init__(
        self,
        width,
        height,
        *,
        src,
        sdk,
        core=None,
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
        self.model = sdk.Model()
        self.parameters = {}
        self.lip_sync = None
        self.auto_blink = bool(auto_blink)
        self.auto_breath = bool(auto_breath)
        self.iterations = 0
        self.opacities = {}
        self._hidden: set[int] = set()
        self.events = []
        self.playing = False
        self.repeat = None
        self.return_to: tuple[str, int] | None = None
        self.motion: tuple[str, int, bool] | None = None
        self.expression: str | list[str] | None = None
        self.elapsed = 0.0
        self.priority = 0
        self.shuffle: str | bool = False
        self.return_shuffle: str | bool = False
        self.offsets = {}
        self.physics = True
        self.motion_lip_sync = bool(motion_lip_sync)
        self.tint = None
        self._colors: dict[tuple[str, int], tuple[float, ...]] = {}
        self._painted: set[int] = set()
        # Levels, position, gain and whether the sound belongs to the motion.
        self._speech: tuple[list[float], float, float, bool] | None = None
        self._pending: list[tuple[float, str]] = []
        self._random = random.Random()
        try:
            m = self.model
            # Explicitly separate parsing and renderer creation so that SDK
            # builds with different default renderer settings behave alike.
            m.LoadModelJson(str(src), False)
            m.CreateRenderer()
            m.Resize(width, height)
            m.SetAutoBlink(auto_blink)
            m.SetAutoBreath(auto_breath)
            self.info = {
                "version": m.Version(),
                "sdk": sdk.__version__,
                "motions": m.GetMotionGroups(),
                "expressions": m.GetExpressions(),
                "parameters": {
                    name: [
                        m.GetParamMinByIndex(i),
                        m.GetParamMaxByIndex(i),
                        m.GetParamDefaultByIndex(i),
                    ]
                    for i, name in enumerate(m.GetParamIds())
                },
                "parts": m.GetPartIds(),
            }
            settings = json.loads(Path(src).read_text(encoding="utf-8-sig"))
            # The SDK can enumerate groups in a different order from the JSON.
            # Keep file order for known groups and use the actual playable counts.
            labels_by_group = _live_labels(settings)
            counts = self.info["motions"]
            self.info["motions"] = {
                name: counts[name] for name in (*labels_by_group, *counts) if name in counts
            }
            self.info["motion_labels"] = labels_by_group
            self._load_resources(Path(src), settings, extra_motions or {}, extra_expressions or {})
            self.info.update(_interaction_info(settings, self.info["parameters"]))
            library = core_path(core)
            if library and m.Version() == 3:
                self.structure = read_live(Path(src), library)
                if [layer.id for layer in self.structure.layers] != list(m.GetDrawableIds()):
                    raise ValueError("The Core and renderer disagree about the ArtMesh IDs")
            else:
                self.structure = labels(from_sdk(m, self.info["parameters"]), Path(src), settings)
            self._drawables = {layer.id: layer.index for layer in self.structure.layers}
            self.info.update(drawables=list(self._drawables), structure=self.structure.to_dict())
            if lip_sync_ids:
                for name in lip_sync_ids:
                    if name not in self.info["parameters"]:
                        raise ValueError(f"Unknown lip sync parameter: {name}")
                self.info["lip_sync_ids"] = lip_sync_ids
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
        """Add files the settings omit, then index durations, timed events and sounds."""
        m, counts, names = self.model, self.info["motions"], self.info["motion_labels"]
        self._timing: dict[tuple[str, int], tuple[float | None, list[tuple[float, str]]]] = {}
        self._sounds: dict[tuple[str, int], Path] = {}
        self._levels: dict[Path, list[float]] = {}
        for group, index, file, sound in motion_entries(settings):
            if index < counts.get(group, 0):
                if file:
                    self._timing[group, index] = motion_timing(src.parent / file)
                if sound and (src.parent / sound).is_file():
                    self._sounds[group, index] = (src.parent / sound).resolve()
        for group, files in extra_motions.items():
            for file in files:
                index, path = counts.get(group, 0), Path(file)
                if not path.is_file() or m.LoadExtraMotion(group, str(path)) != index:
                    raise ValueError(f"Cannot load the motion {path.name}")
                counts[group] = index + 1
                titles = names.setdefault(group, [])
                titles.extend([""] * (index - len(titles)))
                titles[index:] = [stem(path)]
                self._timing[group, index] = motion_timing(path)
        for name, file in extra_expressions.items():
            path = Path(file)
            if not path.is_file():
                raise FileNotFoundError(f"Missing Live2D expression: {path.name}")
            m.LoadExtraExpression(name, str(path))
            if name not in self.info["expressions"]:
                self.info["expressions"] = [*self.info["expressions"], name]
        self.info["motion_durations"] = {
            group: [self._timing.get((group, i), (None,))[0] for i in range(count)]
            for group, count in counts.items()
        }
        self.info["motion_sounds"] = [
            [group, index, str(path)] for (group, index), path in self._sounds.items()
        ]
        self.info["events"] = sorted(
            {value for _, rows in self._timing.values() for _, value in rows}
        )
        self.info["user_data"] = user_data(src, settings)
        self._physics_outputs = physics_outputs(src, settings)

    def _choose(self, group):
        """Pick a motion, avoiding an immediate repeat when there is an alternative."""
        counts = self.info["motions"]
        if group is not True and group not in counts:
            raise ValueError(f"Unknown motion group: {group!r}")
        groups = counts if group is True else [group]
        options = [(g, i) for g in groups for i in range(counts[g])]
        if not options:
            raise ValueError("The model has no motions to choose from")
        current = self.motion[:2] if self.motion else None
        return self._random.choice([o for o in options if o != current] or options)

    def _part(self, name):
        if name not in self.info["parts"]:
            raise ValueError(f"Unknown part: {name}")
        return self.info["parts"].index(name)

    def _paint(self):
        """Reapply every color in call order, because a Part also colors its children."""
        m = self.model
        for index in sorted(self._painted):
            m.SetPartMultiplyColor(index, *WHITE, 1.0)
        for kind, index in self._colors:
            # Cubism 3+ ignores ArtMesh colors until a parent Part enables them.
            if kind == "layer":
                parts = {part.id: part.index for part in self.structure.parts}
                owner = self.structure.layers[index].part
                parent = parts.get(owner) if owner else None
                for i in range(len(self.info["parts"])) if parent is None else (parent,):
                    if i not in self._painted:
                        self._painted.add(i)
                        m.SetPartMultiplyColor(i, *WHITE, 1.0)
        for (kind, index), color in self._colors.items():
            if kind == "part":
                self._painted.add(index)
                m.SetPartMultiplyColor(index, *color, 1.0)
        for (kind, index), color in self._colors.items():
            if kind == "layer":
                m.SetDrawableMultiplyColor(index, *color, 1.0)

    def _set_expression(self, value, duration=None):
        m, known = self.model, self.info["expressions"]
        names = [value] if isinstance(value, str) else list(value or ())
        for name in names:
            if name not in known:
                raise ValueError(f"Unknown expression: {name}")
        if duration is not None:
            if len(names) != 1 or not 0 < duration <= 3600:
                raise ValueError("Invalid temporary expression duration")
            m.SetExpression(names[0], duration * 1000)
            return
        if len(names) > 1 and m.Version() != 3:
            raise ValueError("Combined expressions require Cubism 3 or newer")
        previous = self.expression if isinstance(self.expression, list) else []
        stack = names if len(names) > 1 else []
        for name in previous:
            if name not in stack:
                m.RemoveExpression(name)
        if len(names) == 1:
            m.SetExpression(names[0], -1.0)
        else:
            m.ResetExpression()
            for name in stack:
                if name not in previous:
                    m.AddExpression(name)
        self.expression = stack or (names[0] if names else None)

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
        if self.model.Version() != 3 or not self.motion or duration is None:
            raise ValueError("The current motion has no seekable timeline")
        group, index, loop = self.motion
        seconds = math.fmod(seconds, duration) if loop else min(seconds, duration)
        m = self.model
        m.StopAllMotions()
        m.ResetPose()
        # Motions fade in over the saved pose. Start from the defaults so that
        # the same time always shows the same frame.
        m.ResetAllParameters()
        m.StartMotion(group, index, FORCE)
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
                if type(num) is not int or not 0 <= num < self.info["motions"].get(idle, 0):
                    raise ValueError(f"Unknown motion {idle!r}[{num}]")
            self.command("motion", group, index, False)
            if resume is not None:
                self.return_to = (idle, num)
                self.return_shuffle = shuffle
        elif name == "random":
            group, loop, *rest = args
            chosen = self._choose(group)
            self.command("motion", *chosen, loop, *rest)
            if loop and self.motion == (*chosen, loop):
                self.shuffle = group
        elif name == "motion":
            group, index, loop, *rest = args
            priority = rest[0] if rest else FORCE
            if type(index) is not int or not 0 <= index < self.info["motions"].get(group, 0):
                raise ValueError(f"Unknown motion {group!r}[{index}]")
            if priority < FORCE and self.playing and priority <= self.priority:
                return  # Like the Cubism samples, only a higher priority interrupts.
            self.iterations = 0
            self._end_motion("replaced")
            m.StartMotion(group, index, FORCE)
            duration, timed = self._timing.get((group, index), (None, []))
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
            m.StopAllMotions()
            m.ResetPose()
            self.elapsed = 0.0
            if self.motion:
                shuffle, priority = self.shuffle, self.priority
                self.command("motion", *self.motion)
                self.shuffle, self.priority = shuffle, priority or FORCE
        elif name == "seek":
            self._seek(*args)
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
            m.ResetAllParameters()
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
            if m.Version() != 3:
                raise ValueError("Switching physics requires Cubism 3 or newer")
            self.physics = bool(args[0])
        elif name == "tint":
            self.tint = None if args[0] is None and args[1] is None else tuple(args)
        elif name == "color":
            kind, identifier, color = args
            if kind == "layer":
                if identifier not in self._drawables:
                    raise ValueError(f"Unknown ArtMesh: {identifier}")
                key = kind, self._drawables[identifier]
            else:
                key = kind, self._part(identifier)
            previous = self._colors.pop(key, None)
            if color is not None:
                self._colors[key] = tuple(color)
            elif kind == "layer" and previous is not None:
                m.SetDrawableMultiplyColor(key[1], *WHITE, 1.0)
            self._paint()
        elif name == "stop_motion":
            self.iterations = 0
            self._end_motion("stopped")
            self.motion = None
            self.repeat = None
            self.return_to = None
            self.shuffle = self.return_shuffle = False
            m.StopAllMotions()
        elif name == "expression":
            self._set_expression(*args)
        elif name == "offset":
            param, value = args
            if param not in self.info["parameters"]:
                raise ValueError(f"Unknown parameter: {param}")
            if value is None:
                self.offsets.pop(param, None)
            else:
                self.offsets[param] = value
        elif name == "parameter":
            param, value = args
            if param not in self.info["parameters"]:
                raise ValueError(f"Unknown parameter: {param}")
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
                raise ValueError(f"Unknown ArtMesh: {identifier}")
            self.highlight = identifier
        elif name == "drag":
            m.Drag(self._column(args[0]), args[1])
        elif name == "hit":
            px, y = args
            x = self._column(px)
            return {
                "x": px,
                "y": y,
                "drawables": m.HitDrawable(x, y, False),
                "parts": m.HitPart(x, y, False),
                "areas": [area for area in self.info["hit_areas"] if m.IsAreaHit(area, x, y)],
            }
        elif name == "view":
            scale, x, y = args
            self._offset = x, y
            m.SetScale(scale)
            self._place()
        elif name == "mirror":
            self.mirrored = bool(args[0])
            self._place()
        elif name == "blink":
            m.SetAutoBlink(bool(args[0]))
            self.auto_blink = bool(args[0])
        elif name == "breath":
            m.SetAutoBreath(bool(args[0]))
            self.auto_breath = bool(args[0])
        else:
            raise ValueError(f"Unknown Live2D command: {name}")

    def _column(self, x):
        """Map a displayed column to the unmirrored picture the SDK draws."""
        return self.width - x if self.mirrored else x

    def _place(self):
        x, y = self._offset
        self.model.SetOffset(-x if self.mirrored else x, y)

    def get_parameters(self):
        """Values of the latest pose, including motion, physics and overrides."""
        return {
            name: self.model.GetParamValueByIndex(i)
            for i, name in enumerate(self.info["parameters"])
        }

    def _restore_part(self, index):
        default = self.structure.part(self.info["parts"][index]).opacity
        self.model.SetPartOpacity(
            index, self.opacities.get(index, 1.0 if default is None else default)
        )

    def _vertices(self, index, matrix):
        values = self.model.GetDrawableVertices(index)
        result = []
        # Cubism exposes the GL column-major model-view-projection matrix.
        for x, y in zip(values[::2], values[1::2], strict=True):
            w = matrix[3] * x + matrix[7] * y + matrix[15]
            if not w:
                raise ValueError("Invalid Cubism projection")
            u = (matrix[0] * x + matrix[4] * y + matrix[12]) / w
            v = (matrix[1] * x + matrix[5] * y + matrix[13]) / w
            if self.mirrored:
                u = -u
            result.append(((u + 1) * self.width / 2, (1 - v) * self.height / 2))
        return tuple(result)

    def get_mesh(self, identifier):
        if identifier not in self._drawables:
            raise ValueError(f"Unknown ArtMesh: {identifier}")
        index = self._drawables[identifier]
        vertices = self._vertices(index, self.model.GetMvp())
        indices = self.model.GetDrawableIndices(index)
        if any(i < 0 or i >= len(vertices) for i in indices):
            raise ValueError("Invalid ArtMesh triangle index")
        return LayerMesh(
            identifier,
            vertices,
            tuple(zip(indices[::3], indices[1::3], indices[2::3], strict=True)),
        )

    def get_pose(self):
        matrix = self.model.GetMvp()
        layers = []
        for identifier, index in self._drawables.items():
            points = self._vertices(index, matrix)
            # Vertices alone cannot establish opacity, clipping or draw order.
            layers.append(
                LayerPose(identifier, None, None, None, LayerMesh(identifier, points, ()).bounds)
            )
        return ModelPose(self.elapsed, self.width, self.height, tuple(layers))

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
        m, pose = self.model, self._pose()
        outputs = self._physics_outputs if self.physics else ()

        def offset(after):
            for param, value in self.offsets.items():
                if param not in pose and (param in outputs) is after:
                    m.AddParamById(param, value)

        if m.Version() != 3:
            # Cubism 2 tracks stopped motions inside its combined update.
            outputs = ()
            m.Update(delta)
            offset(False)
        else:
            # This is live2d-py's own Update order. The motion result is saved
            # before external values are applied, so they never accumulate.
            m.LoadParameters()
            moving = m.UpdateMotion(delta)
            m.SaveParameters()
            if self.auto_blink and not moving:
                m.UpdateBlink(delta)
            m.UpdateExpression(0.0 if seeking else delta)
            m.UpdateDrag(0.0 if seeking else delta)
            if self.auto_breath:
                m.UpdateBreath(delta)
            for param, value in pose.items():
                m.SetParamById(param, value, 1.0)
            offset(False)
            if self.physics:
                m.UpdatePhysics(delta)
                offset(True)
            m.UpdatePose(delta)
        # A held value also wins over physics.
        for param, value in pose.items():
            m.SetParamById(param, value, 1.0)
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
            target = self.repeat if shuffle is False else self._choose(shuffle)
            self.command("motion", *target, True, priority or FORCE)
            self.iterations, self.shuffle = count, shuffle
        self.elapsed += delta
        pose = self._advance(delta)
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
        for index, value in self.opacities.items():
            m.SetPartOpacity(index, value)
        for index in self._hidden:
            m.SetPartOpacity(index, 0.0)
        m.Draw()
        finished = m.IsMotionFinished()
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
        self.model = None
