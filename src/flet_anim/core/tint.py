"""Colors, and color effects on a finished premultiplied RGBA frame."""

import re
from collections.abc import Sequence
from typing import TypeAlias

Color: TypeAlias = str | Sequence[float]


def parse_color(value: Color, channels: int = 4) -> list[float]:
    """Accept #RRGGBB, #RRGGBBAA or three to four floats in 0..1."""
    if isinstance(value, str):
        if not re.fullmatch(r"#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{8})", value):
            raise ValueError("Colors use #RRGGBB, #RRGGBBAA or a sequence of floats")
        result = [int(value[i : i + 2], 16) / 255 for i in range(1, len(value), 2)]
    else:
        result = [float(v) for v in value]
    if len(result) not in (3, 4) or not all(0 <= v <= 1 for v in result):
        raise ValueError("Colors need three or four channels in 0..1")
    return (result + [1.0])[:channels]


def mirror(buffer, width: int) -> None:
    """Flip columns in place. A negative GL scale would let back-face culling hide meshes."""
    import numpy as np

    rows = np.frombuffer(buffer, np.uint32).reshape(-1, width)
    rows[:] = rows[:, ::-1].copy()


def apply(buffer, multiply: Sequence[float] | None, screen: Sequence[float] | None) -> None:
    """Multiply, then screen. Working on the composed model keeps overlapping layers opaque."""
    import numpy as np

    pixels = np.frombuffer(buffer, np.uint8).reshape(-1, 4)

    def scale(values, factor):
        # Rounded division by 255 without leaving 16 bits.
        product = values.astype(np.uint16) * factor + np.uint16(128)
        return (product + (product >> 8)) >> 8

    if multiply is not None:
        r, g, b, a = multiply
        factor = np.array([round(v * 255) for v in (r * a, g * a, b * a, a)], np.uint16)
        pixels[:] = scale(pixels, factor)
    if screen is not None:
        light = np.array([round(v * 255) for v in screen], np.uint16)
        color, alpha = pixels[:, :3], pixels[:, 3:]
        pixels[:, :3] = color + scale(np.maximum(alpha, color) - color, light).astype(np.uint8)
