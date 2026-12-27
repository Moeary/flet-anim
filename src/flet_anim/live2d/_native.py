"""ctypes binding for the local bridge over the official Cubism Framework."""

import ctypes as c
import json
import math
import re
from collections.abc import Callable, Iterable, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import numpy as np

from ..structure import ModelStructure
from ._core import Core
from .runtime import ABI, repair_hint

P, S, Int, UInt, F = c.c_void_p, c.c_char_p, c.c_int, c.c_uint, c.c_float
_Resolver = c.CFUNCTYPE(P, S)

BLINK, BREATH, PHYSICS = 1, 2, 4
HOLD, ADD, ADD_AFTER_PHYSICS = 0, 1, 2

# Result and argument types of every bridge function. This mirrors bridge.cpp.
_FUNCTIONS: dict[str, tuple[Any, list[Any]]] = {
    "abi": (Int, []),
    "error": (S, []),
    "open": (Int, [_Resolver, _Resolver]),
    "close": (None, []),
    "new": (P, [S, UInt]),
    "free": (None, [P]),
    "model": (P, [P]),
    "groups": (None, [P, c.POINTER(S), Int, c.POINTER(S), Int]),
    "physics": (Int, [P, S, UInt]),
    "pose": (Int, [P, S, UInt]),
    "add_motion": (Int, [P, S, UInt, F, F]),
    "add_expression": (Int, [P, S, UInt]),
    "start_motion": (None, [P, Int]),
    "stop_motions": (None, [P]),
    "motion_finished": (Int, [P]),
    "show_expression": (None, [P, Int, Int]),
    "gaze": (None, [P, F, F]),
    "reset_parameters": (None, [P]),
    "reset_pose": (None, [P]),
    "advance": (Int, [P, F, F, Int, P, Int]),
    "start_renderer": (Int, [P, Int, Int]),
    "texture": (None, [P, Int, UInt]),
    "color": (None, [P, Int, Int, c.POINTER(F), c.POINTER(F)]),
    "deform": (None, [P]),
    "draw": (None, [P, c.POINTER(F)]),
}


class _Change(c.Structure):
    _fields_ = [("parameter", Int), ("kind", Int), ("value", F)]


_TOKENS = re.compile(r'"(?:[^"\\]|\\.)*"|-?\d+(?:\.\d+)?[eE][+-]?\d+|[}\]]')


def _plain(match: re.Match[str]) -> str:
    text = match[0]
    if text[0] == '"':
        return text
    return "\n" + text if text in "}]" else f"{float(text):.12f}"


def framework_json(data: bytes) -> bytes:
    """Adapt valid JSON to the Framework's parser.

    It reads a number only up to a comma or line break, so compact files fail,
    and it does not know exponents. Invalid files are reported by Python.
    """
    text = data.decode("utf-8-sig")
    if not isinstance(json.loads(text), dict):
        raise ValueError("Expected a JSON object")
    return _TOKENS.sub(_plain, text).encode()


def motion_json(data: bytes) -> bytes:
    """Adapt curves and declared sizes for the Framework without editing the file."""
    document = json.loads(data.decode("utf-8-sig"))
    meta, curves = document["Meta"], document["Curves"]
    if not isinstance(meta, dict) or not isinstance(curves, list):
        raise ValueError("Expected motion metadata and a list of curves")
    if any(not isinstance(curve, dict) for curve in curves):
        raise ValueError("Expected motion curves to be objects")
    # The Framework walks these three groups in succession. A parameter
    # appended after a part opacity curve would otherwise be silently ignored.
    order = {"Model": 0, "Parameter": 1, "PartOpacity": 2}
    grouped = sorted(curves, key=lambda curve: order.get(curve.get("Target"), 3))
    changed = curves != grouped
    document["Curves"] = grouped
    segments = points = 0
    for curve in curves:
        values = curve["Segments"]
        if not isinstance(values, list) or len(values) < 2:
            raise ValueError("A motion curve has no points")
        if not all(type(v) in (int, float) and math.isfinite(v) for v in values):
            raise ValueError("Motion curve points must be finite numbers")
        if len(values) == 2:
            # A one-key track is constant. The native evaluator needs at
            # least one *segment* per curve, even for a single held pose.
            duration = float(meta.get("Duration", 0))
            if not math.isfinite(duration):
                raise ValueError("Invalid motion duration")
            value = values[1]
            values[:] = [0, value, 0, max(duration, values[0], 0.001), value]
            changed = True
        points, i = points + 1, 2
        while i < len(values):
            # Type 1 is a Bezier segment with three points, the others have one.
            if values[i] not in (0, 1, 2, 3):
                raise ValueError(f"Unknown motion segment type: {values[i]}")
            size = 3 if values[i] == 1 else 1
            if i + 1 + size * 2 > len(values):
                raise ValueError("Incomplete motion segment")
            segments, points, i = segments + 1, points + size, i + 1 + size * 2
    sizes = {"CurveCount": len(curves), "TotalSegmentCount": segments, "TotalPointCount": points}
    if changed or any(meta.get(key) != value for key, value in sizes.items()):
        meta.update(sizes)
        data = json.dumps(document, ensure_ascii=False).encode()
    return framework_json(data)


def physics_json(data: bytes) -> bytes:
    """Give files from before Cubism 4.2, which have no frequency, a steady 60 Hz.

    The Framework otherwise steps them once per frame, which makes hair stiff
    at high frame rates.
    """
    document = json.loads(data.decode("utf-8-sig"))
    if not document["Meta"].get("Fps"):
        document["Meta"]["Fps"] = 60
        data = json.dumps(document, ensure_ascii=False).encode()
    return framework_json(data)


def _floats(values: Iterable[float] | None) -> Any:
    if values is None:
        return None
    items = tuple(values)
    return (F * len(items))(*items)


class Model:
    """One loaded MOC3 file with its motions, expressions and renderer."""

    def __init__(self, cubism: "Cubism", moc: bytes):
        self._fc, self._core = cubism.library, cubism.core
        self.can_reset_dynamics = hasattr(self._fc, "fc_reset_dynamics")
        if not moc.startswith(b"MOC3"):
            raise ValueError("Invalid Cubism MOC3 file")
        self._handle = self._fc.fc_new(moc, len(moc))
        if not self._handle:
            cubism.fail("Cubism Core could not load this MOC3 file")
        self._fail = cubism.fail
        self._model = self._fc.fc_model(self._handle)
        self._fc.fc_deform(self._handle)
        self.structure: ModelStructure = self._core.describe(
            self._model, self._core.moc_version(moc)
        )
        self.canvas = self._core.canvas(self._model)
        self._values = self._core.array(self._model, "ParameterValues", F)
        self._opacities = self._core.array(self._model, "PartOpacities", F)
        self._alpha = self._core.array(self._model, "DrawableOpacities", F)
        self._orders = self._core.array(self._model, "RenderOrders")
        self._points = self._core.array(self._model, "DrawableVertexPositions", P)
        self._indices = self._core.array(self._model, "DrawableIndices", P)

    def close(self) -> None:
        if self._handle:
            self._fc.fc_free(self._handle)
            self._handle = None

    def groups(self, blink: Sequence[str], lips: Sequence[str]) -> None:
        """Parameters driven by automatic blinking and by the curves named after them."""

        def names(ids):
            return (S * len(ids))(*(name.encode() for name in ids))

        self._fc.fc_groups(self._handle, names(blink), len(blink), names(lips), len(lips))

    def load_physics(self, data: bytes) -> None:
        data = physics_json(data)
        if not self._fc.fc_physics(self._handle, data, len(data)):
            self._fail("Invalid physics file")

    def load_pose(self, data: bytes) -> None:
        data = framework_json(data)
        if not self._fc.fc_pose(self._handle, data, len(data)):
            self._fail("Invalid pose file")

    def add_motion(self, data: bytes, fade_in: float = -1, fade_out: float = -1) -> int:
        """Negative times keep the fades of the file."""
        data = motion_json(data)
        index = self._fc.fc_add_motion(self._handle, data, len(data), fade_in, fade_out)
        if index < 0:
            self._fail("Invalid motion file")
        return index

    def add_expression(self, data: bytes) -> int:
        data = framework_json(data)
        index = self._fc.fc_add_expression(self._handle, data, len(data))
        if index < 0:
            self._fail("Invalid expression file")
        return index

    def start_motion(self, motion: int) -> None:
        self._fc.fc_start_motion(self._handle, motion)

    def stop_motions(self) -> None:
        self._fc.fc_stop_motions(self._handle)

    def motion_finished(self) -> bool:
        return bool(self._fc.fc_motion_finished(self._handle))

    def show_expression(self, channel: int, expression: int) -> None:
        """Cross-fade within a channel. Different channels add up."""
        self._fc.fc_show_expression(self._handle, channel, expression)

    def gaze(self, x: float, y: float) -> None:
        self._fc.fc_gaze(self._handle, x, y)

    def reset_parameters(self) -> None:
        self._fc.fc_reset_parameters(self._handle)

    def reset_pose(self) -> None:
        self._fc.fc_reset_pose(self._handle)

    def reset_dynamics(self) -> None:
        if not self.can_reset_dynamics:
            raise ValueError("To reset physics and breath, run build-live2d again")
        self._fc.fc_reset_dynamics(self._handle)

    def advance(
        self,
        delta: float,
        changes: Sequence[tuple[int, int, float]] = (),
        *,
        blink: bool = False,
        breath: bool = False,
        physics: bool = True,
        face: float | None = None,
    ) -> bool:
        """Update motion and effects. Changes are (parameter, kind, value) rows."""
        rows = (_Change * len(changes))(*(_Change(*c) for c in changes))
        flags = BLINK * blink | BREATH * breath | PHYSICS * physics
        return bool(
            self._fc.fc_advance(
                self._handle, delta, delta if face is None else face, flags, rows, len(rows)
            )
        )

    def start_renderer(self, width: int, height: int, textures: Sequence[int]) -> None:
        if not self._fc.fc_start_renderer(self._handle, width, height):
            self._fail("The Cubism renderer did not start")
        for index, texture in enumerate(textures):
            self._fc.fc_texture(self._handle, index, texture)

    def color(
        self,
        kind: str,
        index: int,
        multiply: Sequence[float] | None,
        screen: Sequence[float] | None,
    ) -> None:
        """Override the colors of a part, with its children, or of a layer."""
        self._fc.fc_color(self._handle, kind == "part", index, _floats(multiply), _floats(screen))

    def deform(self) -> None:
        self._fc.fc_deform(self._handle)

    def draw(self, matrix: Sequence[float]) -> None:
        self._fc.fc_draw(self._handle, _floats(matrix))

    @property
    def parameters(self) -> list[float]:
        return self._values[: len(self.structure.parameters)]

    @property
    def part_opacities(self) -> list[float]:
        return self._opacities[: len(self.structure.parts)]

    def set_part_opacity(self, index: int, value: float) -> None:
        self._opacities[index] = value

    @property
    def opacities(self) -> list[float]:
        """Current opacity of each ArtMesh, including its Parts."""
        return self._alpha[: len(self.structure.layers)]

    @property
    def orders(self) -> list[int]:
        """Current draw order of each ArtMesh, increasing from back to front."""
        return self._orders[: len(self.structure.layers)]

    def vertices(self, index: int) -> Any:
        """An (n, 2) copy of the deformed vertices in model units."""
        count = self.structure.layers[index].vertices or 0
        return (
            np.ctypeslib.as_array((F * (count * 2)).from_address(self._points[index]))
            .reshape(-1, 2)
            .copy()
            if count
            else np.empty((0, 2), np.float32)
        )

    def triangles(self, index: int) -> Any:
        """An (n, 3) array of vertex indices."""
        count = self.structure.layers[index].triangles or 0
        return (
            np.ctypeslib.as_array(
                (c.c_uint16 * (count * 3)).from_address(self._indices[index])
            ).reshape(-1, 3)
            if count
            else np.empty((0, 3), np.uint16)
        )


class Cubism:
    """The process-wide Framework, joined at run time to Core and the GL context."""

    def __init__(self, bridge: Path, core: Path, gl: Callable[[str], int | None] | None = None):
        self.core = Core(core)
        self.library = c.CDLL(str(bridge))
        for name, (result, arguments) in _FUNCTIONS.items():
            try:
                function = getattr(self.library, "fc_" + name)
            except AttributeError as exc:
                raise RuntimeError(_OUTDATED + repair_hint()) from exc
            function.restype, function.argtypes = result, arguments
        if reset := getattr(self.library, "fc_reset_dynamics", None):
            reset.restype, reset.argtypes = None, [P]
        if self.library.fc_abi() != ABI:
            raise RuntimeError(_OUTDATED + repair_hint())
        self._resolvers = (
            _Resolver(lambda name: self.core.address(name.decode())),
            _Resolver(lambda name: gl(name.decode())) if gl else _Resolver(),
        )
        if not self.library.fc_open(*self._resolvers):
            self.fail("The Cubism Framework did not start")

    @property
    def version(self) -> str:
        return self.core.version

    def fail(self, message: str) -> None:
        detail = (self.library.fc_error() or b"").decode("utf-8", "replace").strip()
        raise ValueError(f"{message}: {detail}" if detail else message)

    def model(self, moc: bytes) -> Model:
        return Model(self, moc)

    def close(self) -> None:
        self.library.fc_close()


_OUTDATED = "The Live2D bridge is from another FletAnim version. "


@contextmanager
def open_cubism(core: str | Path | None, gl: Callable[[str], int | None] | None = None):
    from .runtime import bridge_library, require_core

    bridge, library = bridge_library(), require_core(core)
    if not bridge.is_file():
        raise FileNotFoundError(f"Missing the Live2D bridge at {bridge}. {repair_hint()}")
    cubism = Cubism(bridge, library, gl)
    try:
        yield cubism
    finally:
        cubism.close()
