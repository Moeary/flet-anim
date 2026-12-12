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


class Renderer:
    def __init__(
        self, width, height, *, src, sdk, auto_blink=True, auto_breath=True, motion=None, loop=False
    ):
        self.model = sdk.Model()
        self.parameters = {}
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
            m.ResetAllParameters()
        elif name == "stop_motion":
            self._end_motion("stopped")
            self.motion = None
            self.repeat = None
            m.StopAllMotions()
        elif name == "expression":
            (value,) = args
            if value is None:
                m.ResetExpression()
            elif value in self.info["expressions"]:
                m.SetExpression(value)
            else:
                raise ValueError(f"Unknown expression: {value}")
        elif name == "parameter":
            param, value = args
            if param not in self.info["parameters"]:
                raise ValueError(f"Unknown parameter: {param}")
            if value is None:
                if param in self.parameters:
                    _, previous = self.parameters.pop(param)
                    m.SetSaveParamById(param, previous, 1.0)
            else:
                lo, hi, _ = self.info["parameters"][param]
                if not math.isfinite(value):
                    raise ValueError("Parameter must be finite")
                previous = (
                    self.parameters[param][1]
                    if param in self.parameters
                    else m.GetParamValueById(param)
                )
                self.parameters[param] = (max(lo, min(hi, value)), previous)
        elif name == "drag":
            m.Drag(*args)
        elif name == "hit":
            x, y = args
            return {
                "x": x,
                "y": y,
                "drawables": m.HitDrawable(x, y, False),
                "parts": m.HitPart(x, y, False),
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
        self.elapsed += delta
        m = self.model
        if self.repeat and not self.playing:
            self.command("motion", *self.repeat, True)
        for param, (value, _) in self.parameters.items():
            m.SetSaveParamById(param, value, 1.0)
        m.Update(delta)
        for index, value in self.opacities.items():
            m.SetPartOpacity(index, value)
        m.Draw()
        finished = m.IsMotionFinished()
        if finished:
            self._end_motion("finished")
        events, self.events = self.events, []
        return {
            "time": self.elapsed,
            "motion_finished": finished,
            "loop": self.repeat is not None,
            "motion": self.motion[:2] if self.motion else None,
            "_events": events,
        }

    def close(self):
        self.model = None
