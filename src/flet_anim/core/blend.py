"""Blend modes for software-rendered layers."""

from collections.abc import Callable
from typing import Any

from PIL import Image, ImageChops, ImageMath

Blend = Callable[[Image.Image, Image.Image], Image.Image]


def composite(canvas: Image.Image, layer: Image.Image, blend: Blend | None = None) -> None:
    """Draw a layer of the same size. The mode counts only where something is below it."""
    if blend:
        rgb = layer.convert("RGB")
        mixed = Image.composite(blend(canvas.convert("RGB"), rgb), rgb, canvas.getchannel("A"))
        mixed.putalpha(layer.getchannel("A"))
        layer = mixed
    canvas.alpha_composite(layer)


def _channels(formula: Callable[[Any, Any, Any], Any]) -> Blend:
    """A mode from a formula of (below, above) for one color channel, 0 to 255."""

    def blend(below: Image.Image, above: Image.Image) -> Image.Image:
        mixed = [
            ImageMath.lambda_eval(lambda m: m["convert"](formula(m, m["b"], m["s"]), "L"), b=b, s=s)
            for b, s in zip(below.split(), above.split(), strict=True)
        ]
        return Image.merge("RGB", mixed)

    return blend


def _ratio(m: Any, part: Any, whole: Any) -> Any:
    return m["min"]((part * 255 + whole / 2) / m["max"](whole, 1), 255)


def _soft_light(m: Any, below: Any, above: Any) -> Any:
    # ImageChops.soft_light has another formula than the W3C and the usual editors.
    b, s = m["float"](below) / 255, m["float"](above) / 255
    dark = b <= 0.25
    d = (((b * 16 - 12) * b + 4) * b) * dark + (b**0.5) * (1 - dark)
    low = s <= 0.5
    mixed = (b - (1 - s * 2) * b * (1 - b)) * low + (b + (s * 2 - 1) * (d - b)) * (1 - low)
    return m["int"](mixed * 255 + 0.5)


def _light(rgb: Any) -> Any:
    return rgb[0] * 0.3 + rgb[1] * 0.59 + rgb[2] * 0.11


def _range(m: Any, rgb: Any) -> tuple[Any, Any]:
    return m["min"](m["min"](rgb[0], rgb[1]), rgb[2]), m["max"](m["max"](rgb[0], rgb[1]), rgb[2])


def _with_light(m: Any, rgb: Any, light: Any) -> list[Any]:
    """Move a color to this lightness, then towards gray until it can be shown."""
    change = light - _light(rgb)
    rgb = [c + change for c in rgb]
    low, high = _range(m, rgb)
    under, over = low < 0, high > 255
    scale = light / m["max"](light - low, 0.001) * under + (1 - under)
    scale = scale * ((255 - light) / m["max"](high - light, 0.001) * over + (1 - over))
    return [light + (c - light) * scale for c in rgb]


def _with_saturation(m: Any, rgb: Any, like: Any) -> list[Any]:
    low, high = _range(m, rgb)
    wanted_low, wanted_high = _range(m, like)
    # A gray color stays gray, since all its channels equal the lowest.
    scale = (wanted_high - wanted_low) / m["max"](high - low, 0.001)
    return [(c - low) * scale for c in rgb]


def _colors(formula: Callable[[Any, Any, Any], list[Any]]) -> Blend:
    """A mode from a formula of (below, above) for the three channels together."""

    def blend(below: Image.Image, above: Image.Image) -> Image.Image:
        names = [f"{side}{i}" for side in "bs" for i in range(3)]
        bands = dict(zip(names, (*below.split(), *above.split()), strict=True))

        def channel(index: int) -> Image.Image:
            def mix(m: Any) -> Any:
                colors = [m["float"](m[name]) for name in names]
                # The small part makes up for rounding, so that equal colors stay equal.
                value = formula(m, colors[:3], colors[3:])[index] + 0.01
                return m["convert"](m["int"](m["max"](m["min"](value, 255), 0)), "L")

            return ImageMath.lambda_eval(mix, **bands)

        return Image.merge("RGB", [channel(i) for i in range(3)])

    return blend


MODES: dict[str, Blend] = {
    "multiply": ImageChops.multiply,
    "screen": ImageChops.screen,
    "overlay": ImageChops.overlay,
    "darken": ImageChops.darker,
    "lighten": ImageChops.lighter,
    "color_dodge": _channels(lambda m, b, s: _ratio(m, b, 255 - s) * (b > 0)),
    "color_burn": _channels(lambda m, b, s: 255 - _ratio(m, 255 - b, s) * (b < 255)),
    "hard_light": ImageChops.hard_light,
    "soft_light": _channels(_soft_light),
    "difference": ImageChops.difference,
    "exclusion": _channels(lambda m, b, s: b + s - (b * s + 127) / 255 * 2),
    "hue": _colors(lambda m, b, s: _with_light(m, _with_saturation(m, s, b), _light(b))),
    "saturation": _colors(lambda m, b, s: _with_light(m, _with_saturation(m, b, s), _light(b))),
    "color": _colors(lambda m, b, s: _with_light(m, s, _light(b))),
    "luminosity": _colors(lambda m, b, s: _with_light(m, b, _light(s))),
    "add": ImageChops.add,
    "subtract": ImageChops.subtract,
    "divide": _channels(_ratio),
}
