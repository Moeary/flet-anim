"""Blend modes for software-rendered layers."""

from collections.abc import Callable

from PIL import Image

Blend = Callable[[Image.Image, Image.Image], Image.Image]


def composite(canvas: Image.Image, layer: Image.Image, blend: Blend | None = None) -> None:
    """Draw a layer of the same size. The mode counts only where something is below it."""
    if blend:
        rgb = layer.convert("RGB")
        mixed = Image.composite(blend(canvas.convert("RGB"), rgb), rgb, canvas.getchannel("A"))
        mixed.putalpha(layer.getchannel("A"))
        layer = mixed
    canvas.alpha_composite(layer)
