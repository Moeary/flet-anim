"""Colors, and color effects on a finished premultiplied RGBA frame."""

import re
from collections.abc import Sequence
from enum import Enum
from typing import TypeAlias

from ._colors import COLORS
from ._names import unknown

Color: TypeAlias = str | Sequence[float]
# flet.Colors also has names without a value of their own, such as primary.
_THEME = re.compile(
    r"(?:on)?(?:primary|secondary|tertiary|error|surface|inverse|outline|shadow|scrim)[a-z]*"
)


def parse_color(value: Color, channels: int = 4) -> list[float]:
    """Accept #RGB, #RRGGBB, #RRGGBBAA, a name from flet.Colors or three to four floats in 0..1.

    Text may end in an opacity, such as "red,0.5" from flet.Colors.with_opacity().
    """
    if isinstance(value, str):
        result = _parse_text(value.value if isinstance(value, Enum) else value)
    else:
        result = [float(v) for v in value]
    if len(result) not in (3, 4) or not all(0 <= v <= 1 for v in result):
        raise ValueError("Colors need three or four channels in 0..1")
    return (result + [1.0])[:channels]


def _parse_text(value: str) -> list[float]:
    text, comma, opacity = value.partition(",")
    text = text.strip().lower()
    digits = text.removeprefix("#") if text.startswith("#") else COLORS.get(text, "")
    if re.fullmatch(r"[0-9a-f]{3}", digits):
        digits = "".join(digit * 2 for digit in digits)
    if not re.fullmatch(r"[0-9a-f]{6}|[0-9a-f]{8}", digits):
        if text.startswith("#") or not text.isalnum() or re.fullmatch(r"[0-9a-f]{3,8}", text):
            raise ValueError(
                "Colors use #RGB, #RRGGBB, #RRGGBBAA, a name such as red "
                f"or a sequence of floats, not {value!r}"
            )
        if _THEME.fullmatch(text):
            raise ValueError(f"{text} depends on the theme of the page. Use a fixed color")
        raise unknown("color", text, COLORS)
    result = [int(digits[i : i + 2], 16) / 255 for i in range(0, len(digits), 2)]
    if comma:
        try:
            alpha = float(opacity)
        except ValueError:
            alpha = -1
        if not 0 <= alpha <= 1:
            raise ValueError(f"The opacity after a color is a number in 0..1, not {opacity!r}")
        result = [*result[:3], alpha]
    return result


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
