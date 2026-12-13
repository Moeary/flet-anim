"""Read transparent Aseprite pixel cels, tags and palettes directly in Python."""

import struct
import zlib
from pathlib import Path

from PIL import Image, ImageChops

from .core.raster import RasterView, Timeline, tag_frames


class Reader:
    def __init__(self, data):
        self.data = memoryview(data)
        self.pos = 0

    def take(self, size):
        if size < 0 or size > len(self.data) - self.pos:
            raise ValueError("Truncated Aseprite file")
        start = self.pos
        self.pos += size
        return self.data[start : self.pos]

    def unpack(self, fmt):
        return struct.unpack("<" + fmt, self.take(struct.calcsize("<" + fmt)))

    def string(self):
        return bytes(self.take(self.unpack("H")[0])).decode("utf8")

    def tail(self):
        return self.take(len(self.data) - self.pos)


def _cel(reader, depth, previous):
    layer, x, y, opacity, kind, z = reader.unpack("HhhBHh5x")
    if kind == 1:
        (index,) = reader.unpack("H")
        if index >= len(previous) or layer not in previous[index][0]:
            raise ValueError("Broken Aseprite linked cel")
        bitmap = previous[index][0][layer][-1]
    elif kind in (0, 2):
        w, h = reader.unpack("HH")
        size = w * h * (depth // 8)
        if not w or not h or w * h > 16_777_216:
            raise ValueError("Unsupported Aseprite cel dimensions")
        raw = reader.tail()
        if kind == 2:
            stream = zlib.decompressobj()
            raw = stream.decompress(raw, size + 1)
            if not stream.eof:
                raise ValueError("Invalid compressed Aseprite cel")
        if len(raw) != size:
            raise ValueError("Invalid Aseprite pixel count")
        bitmap = Image.frombytes({32: "RGBA", 16: "LA", 8: "P"}[depth], (w, h), bytes(raw))
    else:
        raise ValueError("Tilemap cels must be rasterized before export")
    return layer, (x, y, opacity, z, bitmap)


def _merge(canvas, layer, mode, opacity):
    if opacity < 255:
        layer.putalpha(layer.getchannel("A").point(lambda p: round(p * opacity / 255)))
    if mode:
        op = {
            1: ImageChops.multiply,
            2: ImageChops.screen,
            3: ImageChops.overlay,
            4: ImageChops.darker,
            5: ImageChops.lighter,
            8: ImageChops.hard_light,
            9: ImageChops.soft_light,
            10: ImageChops.difference,
            16: ImageChops.add,
            17: ImageChops.subtract,
        }.get(mode)
        if op is None:
            raise ValueError(f"Unsupported Aseprite blend mode {mode}")
        rgb = layer.convert("RGB")
        blend = op(canvas.convert("RGB"), rgb)
        mixed = Image.composite(blend, rgb, canvas.getchannel("A"))
        mixed.putalpha(layer.getchannel("A"))
        layer = mixed
    canvas.alpha_composite(layer)


class AsepriteSource(Timeline):
    def __init__(self, src, tag):
        f = Reader(Path(src).read_bytes())
        length, magic, count, w, h, self.depth, flags, speed = Reader(f.take(128)).unpack("I5HIH")
        if magic != 0xA5E0 or self.depth not in (8, 16, 32) or not count or length > len(f.data):
            raise ValueError("Invalid Aseprite header")
        if not w or not h or w * h > 16_777_216:
            raise ValueError("Invalid Aseprite canvas size")
        self.size = w, h
        self.transparent = f.data[28]
        self.layers: list[tuple[int, int, int, int, str]] = []
        self.children: dict[int, list[int]] = {-1: []}
        self.frames: list[tuple[dict, list]] = []
        parents = [-1]
        tags = {}
        holds = []
        palette = [(0, 0, 0, 255)] * 256
        modern_palette = False
        pixels = 0
        for _ in range(count):
            (size,) = f.unpack("I")
            frame = Reader(f.take(size - 4))
            mark, old, ms, n = frame.unpack("HHH2xI")
            if mark != 0xF1FA:
                raise ValueError("Invalid Aseprite frame")
            holds.append((ms or speed or 100) / 1000)
            cels = {}
            for _ in range(n or old):
                length, kind = frame.unpack("IH")
                r = Reader(frame.take(length - 6))
                if kind == 0x2004:
                    bits, category, depth, blend, opacity = r.unpack("HHH4xHB3x")
                    name = r.string()
                    if depth >= len(parents) or category not in (0, 1):
                        raise ValueError("Unsupported Aseprite layer hierarchy or tilemap")
                    if not flags & 1 or (category == 1 and not flags & 2):
                        opacity = 255
                    if category == 1 and not flags & 2:
                        blend = 0
                    number = len(self.layers)
                    self.layers.append((bits, category, blend, opacity, name))
                    self.children.setdefault(parents[depth], []).append(number)
                    parents = parents[: depth + 1]
                    if category == 1:
                        parents.append(number)
                elif kind == 0x2005:
                    number, cel = _cel(r, self.depth, self.frames)
                    if number >= len(self.layers):
                        raise ValueError("Aseprite cel references an unknown layer")
                    pixels += cel[-1].width * cel[-1].height
                    if pixels > 134217728:
                        raise ValueError("Aseprite cel memory limit exceeded")
                    cels[number] = cel
                elif kind == 0x2018:
                    for _ in range(r.unpack("H8x")[0]):
                        begin, end, direction = r.unpack("HHB12x")
                        if end >= count or direction > 3:
                            raise ValueError("Invalid Aseprite frame tag")
                        tags[r.string()] = tag_frames(
                            begin,
                            end,
                            ("forward", "reverse", "pingpong", "pingpong_reverse")[direction],
                        )
                elif kind == 0x2019:
                    modern_palette = True
                    _, begin, end = r.unpack("III8x")
                    for index in range(begin, end + 1):
                        attr, *rgba = r.unpack("HBBBB")
                        if index < 256:
                            palette[index] = tuple(rgba)
                        if attr & 1:
                            r.string()
                elif kind in (4, 17) and not modern_palette:
                    index = 0
                    for _ in range(r.unpack("H")[0]):
                        skip, number = r.unpack("BB")
                        index += skip
                        for _ in range(number or 256):
                            rgb = r.unpack("BBB")
                            if kind == 17:
                                rgb = tuple(round(c * 255 / 63) for c in rgb)
                            if index < 256:
                                palette[index] = (*rgb, 255)
                            index += 1
            self.frames.append((cels, palette.copy()))
        super().__init__(holds, tags, tag)
        self.info.update(
            layers=[layer[4] for layer in self.layers], size=self.size, format="Aseprite"
        )

    def image(self, index):
        cels, palette = self.frames[index]

        def order(i):
            z = cels[i][3] if i in cels else 0
            return i + z, z

        def compose(parent):
            canvas = Image.new("RGBA", self.size)
            for i in sorted(self.children.get(parent, ()), key=order):
                bits, category, blend, opacity, _ = self.layers[i]
                if not bits & 1 or bits & 64:
                    continue
                if category:
                    layer = compose(i)
                elif i in cels:
                    x, y, a, _, bitmap = cels[i]
                    if self.depth == 8:
                        colors = palette.copy()
                        if not bits & 8:
                            colors[self.transparent] = (0, 0, 0, 0)
                        bitmap = bitmap.copy()
                        bitmap.putpalette(bytes(c for entry in colors for c in entry), "RGBA")
                    layer = Image.new("RGBA", self.size)
                    layer.paste(bitmap.convert("RGBA"), (x, y))
                    opacity = round(opacity * a / 255)
                else:
                    continue
                _merge(canvas, layer, blend, opacity)
            return canvas

        return compose(-1)


class Aseprite(RasterView):
    """Aseprite binary pixel animation. JSON exports use SpriteSheet."""

    def __init__(self, src, *, tag=None, filtering="nearest", **kwargs):
        super().__init__(src, AsepriteSource, options={"tag": tag}, filtering=filtering, **kwargs)
