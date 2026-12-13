"""Small window contract shared by the native and Flet presenters."""

import math
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Literal, Protocol, TypeAlias, TypedDict

from ..core.session import Frame, frame_size


class PetMode(StrEnum):
    FLOATING = "floating"
    DESKTOP = "desktop"
    COMPATIBLE = "compatible"
    PANEL = "panel"


CORNER_MARGIN = 24
Backend: TypeAlias = Literal["auto", "win32", "flet"]
Point: TypeAlias = tuple[int, int]
Notify: TypeAlias = Callable[[str, int, int], None]


class Changes(TypedDict, total=False):
    mode: PetMode | str
    x: int | None
    y: int | None
    scale: float
    opacity: float
    topmost: bool | None
    draggable: bool
    click_through: bool
    mirror: bool
    visible: bool


@dataclass(frozen=True, slots=True)
class PetSettings:
    """Window settings. Coordinates describe its outer top-left corner."""

    mode: PetMode | str = PetMode.FLOATING
    x: int | None = None
    y: int | None = None
    scale: float = 1
    opacity: float = 1
    topmost: bool | None = None
    draggable: bool = True
    click_through: bool = False
    mirror: bool = False
    visible: bool = True

    def __post_init__(self):
        object.__setattr__(self, "mode", PetMode(self.mode))
        if (self.x is None) != (self.y is None) or any(
            v is not None and (type(v) is not int or abs(v) > 1_000_000) for v in (self.x, self.y)
        ):
            raise ValueError("Provide x and y together as integer screen coordinates")
        for name, value, limit in (("scale", self.scale, 8), ("opacity", self.opacity, 1)):
            if (
                type(value) not in (float, int)
                or not 0 < value <= limit
                or not math.isfinite(value)
            ):
                raise ValueError(f"{name} must be in (0, {limit}]")
        for name in ("topmost", "click_through", "draggable", "mirror", "visible"):
            value = getattr(self, name)
            if name == "topmost" and value is None:
                continue
            if type(value) is not bool:
                raise ValueError(f"{name} must be a boolean")

    @property
    def pinned(self) -> bool:
        """Whether the window should stay above ordinary windows."""
        return self.mode == PetMode.FLOATING if self.topmost is None else self.topmost

    def size(self, logical: Point) -> Point:
        return frame_size(round(logical[0] * self.scale), round(logical[1] * self.scale))


def model_point(frame: Frame, size: Point, x: int, y: int, mirror: bool) -> Point:
    """Map a local input pixel into an unmirrored renderer pixel."""
    w, h = size
    px = math.floor((x + 0.5) * frame.width / w)
    py = math.floor((y + 0.5) * frame.height / h)
    return (frame.width - 1 - px if mirror else px, py)


def position(work: tuple[int, int, int, int], size: Point, x: int | None, y: int | None) -> Point:
    """Default to a bottom corner, leaving a grab area on the nearest screen."""
    left, top, right, bottom = work
    w, h = size
    if x is None or y is None:
        x = max(left, right - w - CORNER_MARGIN)
        y = max(top, bottom - h - CORNER_MARGIN)
    gw, gh = min(w, 48), min(h, 48)
    return max(left + gw - w, min(right - gw, x)), max(top + gh - h, min(bottom - gh, y))


class Surface(Protocol):
    name: str

    async def open(self, settings: PetSettings) -> PetSettings: ...
    async def draw(self, frame: Frame) -> None: ...
    async def apply(self, settings: PetSettings) -> PetSettings: ...
    async def close(self) -> None: ...
