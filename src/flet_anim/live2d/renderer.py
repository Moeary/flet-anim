"""Native live2d-py backend. This module is only instantiated in the worker."""

import json
import math
from pathlib import Path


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
        auto_blink=True,
        auto_breath=True,
        lip_sync_ids=None,
        motion=None,
        loop=False,
    ):
        self.model = sdk.Model()
        self.parameters = {}
        self.lip_sync = None
        self.iterations = 0
        self.opacities = {}
        self.events = []
        self.playing = False
        self.repeat = None
        self.motion = None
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
            self.info.update(_interaction_info(settings, self.info["parameters"]))
            if lip_sync_ids:
                for name in lip_sync_ids:
                    if name not in self.info["parameters"]:
                        raise ValueError(f"Unknown lip sync parameter: {name}")
                self.info["lip_sync_ids"] = lip_sync_ids
            if motion is not None:
                self.command("motion", *motion, loop)
        except BaseException:
            self.close()
            raise

    def command(self, name, *args):
        m = self.model
        if name == "motion":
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
            self.repeat = (group, index) if loop else None
        elif name == "restart":
            m.StopAllMotions()
            m.ResetPose()
            self.elapsed = 0.0
            if self.motion:
                self.command("motion", *self.motion)
        elif name == "part":
            part, value = args
            if part not in self.info["parts"]:
                raise ValueError(f"Unknown part: {part}")
            index = self.info["parts"].index(part)
            if value is None:
                self.opacities.pop(index, None)
                m.SetPartOpacity(index, 1.0)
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
        elif name == "breath":
            m.SetAutoBreath(bool(args[0]))
        else:
            raise ValueError(f"Unknown Live2D command: {name}")

    def _end_motion(self, reason):
        if self.playing and self.motion:
            group, index, _ = self.motion
            self.events.append(["motion_end", {"group": group, "index": index, "reason": reason}])
        self.playing = False

    def draw(self, delta):
        m = self.model
        if self.repeat and not self.playing:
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
            "iterations": self.iterations,
            "loops_crossed": crossed,
            "parameters": pose,
            "lip_sync": self.lip_sync,
            "loop": self.repeat is not None,
            "motion": self.motion[:2] if self.motion else None,
            "_events": events,
        }

    def close(self):
        self.model = None
