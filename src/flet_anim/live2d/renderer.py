"""Native live2d-py backend. This module is only instantiated in the worker."""

import json
import math
from pathlib import Path

from ..actions import _live_labels
from ..structure import LayerMesh, LayerPose, ModelPose
from .inspection import core_path, from_sdk, labels, read_live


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
    ):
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
        self.motion = None
        self.expression = None
        self.elapsed = 0.0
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
            if motion is not None:
                self.command("motion", *motion, loop)
            if expression is not None:
                self.command("expression", expression)
        except BaseException:
            self.close()
            raise

    def command(self, name, *args):
        m = self.model
        if name == "one_shot":
            group, index, resume = args
            if resume is None:
                resume = self.return_to or self.repeat
            if resume is not None:
                idle, num = resume
                if type(num) is not int or not 0 <= num < self.info["motions"].get(idle, 0):
                    raise ValueError(f"Unknown motion {idle!r}[{num}]")
            self.command("motion", group, index, False)
            if resume is not None:
                self.return_to = (idle, num)
        elif name == "motion":
            group, index, loop = args
            if type(index) is not int or not 0 <= index < self.info["motions"].get(group, 0):
                raise ValueError(f"Unknown motion {group!r}[{index}]")
            self.iterations = 0
            self._end_motion("replaced")
            m.StartMotion(group, index, 3)
            self.events.append(["motion_start", {"group": group, "index": index}])
            self.playing = True
            self.motion = (group, index, loop)
            self.elapsed = 0.0
            self.return_to = None
            self.repeat = (group, index) if loop else None
        elif name == "restart":
            m.StopAllMotions()
            m.ResetPose()
            self.elapsed = 0.0
            if self.motion:
                self.command("motion", *self.motion)
        elif name == "reset_visibility":
            for index in self._hidden:
                self._restore_part(index)
            self._hidden.clear()
        elif name in ("part", "part_visible"):
            part, value = args
            if part not in self.info["parts"]:
                raise ValueError(f"Unknown part: {part}")
            index = self.info["parts"].index(part)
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
            self.lip_sync = None
            m.ResetAllParameters()
        elif name == "lip_sync":
            (level,) = args
            if level is not None and not 0 <= level <= 1:
                raise ValueError("Expected a lip sync level between 0 and 1")
            if level is not None and not self.info["lip_sync_ids"]:
                raise ValueError("No lip sync parameters in this model")
            self.lip_sync = level
        elif name == "stop_motion":
            self.iterations = 0
            self._end_motion("stopped")
            self.motion = None
            self.repeat = None
            self.return_to = None
            m.StopAllMotions()
        elif name == "expression":
            value, *duration = args
            if duration and (len(duration) != 1 or value is None or not 0 < duration[0] <= 3600):
                raise ValueError("Invalid temporary expression duration")
            if value is None:
                m.ResetExpression()
            elif value in self.info["expressions"]:
                m.SetExpression(value, duration[0] * 1000 if duration else -1.0)
            else:
                raise ValueError(f"Unknown expression: {value}")
            if not duration:
                self.expression = value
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
            m.Drag(*args)
        elif name == "hit":
            x, y = args
            return {
                "x": x,
                "y": y,
                "drawables": m.HitDrawable(x, y, False),
                "parts": m.HitPart(x, y, False),
                "areas": [area for area in self.info["hit_areas"] if m.IsAreaHit(area, x, y)],
            }
        elif name == "view":
            scale, x, y = args
            m.SetScale(scale)
            m.SetOffset(x, y)
        elif name == "blink":
            m.SetAutoBlink(bool(args[0]))
            self.auto_blink = bool(args[0])
        elif name == "breath":
            m.SetAutoBreath(bool(args[0]))
            self.auto_breath = bool(args[0])
        else:
            raise ValueError(f"Unknown Live2D command: {name}")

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

    def draw(self, delta):
        m = self.model
        if self.return_to and not self.playing:
            self.command("motion", *self.return_to, True)
        elif self.repeat and not self.playing:
            count = self.iterations
            self.command("motion", *self.repeat, True)
            self.iterations = count
        self.elapsed += delta
        m.Update(delta)
        # live2d-py saves motion parameters during Update and computes geometry
        # in Draw. Apply the external pose here without overwriting that baseline.
        pose = {}
        if self.lip_sync is not None:
            for param in self.info["lip_sync_ids"]:
                lo, hi, _ = self.info["parameters"][param]
                pose[param] = lo + self.lip_sync * (hi - lo)
        pose.update(self.parameters)
        for param, value in pose.items():
            m.SetParamById(param, value, 1.0)
        for index, value in self.opacities.items():
            m.SetPartOpacity(index, value)
        for index in self._hidden:
            m.SetPartOpacity(index, 0.0)
        m.Draw()
        finished = m.IsMotionFinished()
        crossed = int(bool(finished and self.playing and self.repeat))
        self.iterations += crossed
        if finished:
            self._end_motion("finished")
        events, self.events = self.events, []
        return {
            "time": self.elapsed,
            "motion_finished": finished,
            "auto_blink": self.auto_blink,
            "auto_breath": self.auto_breath,
            "return_to": self.return_to,
            "expression": self.expression,
            "iterations": self.iterations,
            "loops_crossed": crossed,
            "parameters": pose,
            "parameter_overrides": self.parameters.copy(),
            "lip_sync": self.lip_sync,
            "highlight": self.highlight,
            "hidden_parts": [self.info["parts"][i] for i in sorted(self._hidden)],
            "loop": self.repeat is not None,
            "motion": self.motion[:2] if self.motion else None,
            "_events": events,
        }

    def close(self):
        self.model = None
