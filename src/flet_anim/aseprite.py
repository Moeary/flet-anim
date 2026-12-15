"""Read transparent Aseprite pixel cels, tags and palettes directly in Python."""

import struct
import zlib
from pathlib import Path
from typing import Any

from PIL import Image

from .core.blend import MODES, composite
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


def _inflate(raw, size):
    """Read exactly this many bytes, so that a small file cannot fill the memory."""
    stream = zlib.decompressobj()
    try:
        data = stream.decompress(raw, size + 1)
    except zlib.error as exc:
        raise ValueError(f"Invalid compressed Aseprite data: {exc}") from exc
    if not stream.eof or len(data) != size:
        raise ValueError("Invalid compressed Aseprite data")
    return data


def _bitmap(depth, size, raw):
    return Image.frombytes({32: "RGBA", 16: "LA", 8: "P"}[depth], size, bytes(raw))


class Tileset:
    def __init__(self, reader, depth, transparent):
        self.id, flags, self.count, w, h = reader.unpack("IIIHH16x")
        self.name = reader.string()
        if not w or not h or w * h * self.count > 16_777_216:
            raise ValueError("Unsupported Aseprite tileset dimensions")
        self.size = w, h
        self.pixels = w * h * self.count
        self.blank = transparent if depth == 8 else 0
        self.empty = 0 if flags & 4 else 0xFFFFFFFF
        self.image: Any = None
        if flags & 1:
            reader.unpack("II")
        if flags & 2 and self.count:
            raw = reader.take(reader.unpack("I")[0])
            size = self.pixels * (depth // 8)
            self.image = _bitmap(depth, (w, h * self.count), _inflate(raw, size))

    def tile(self, index, flip_x, flip_y, diagonal):
        w, h = self.size
        tile = self.image.crop((0, index * h, w, (index + 1) * h))
        if diagonal:
            # Only the square part of a tile can swap its axes.
            side = min(w, h)
            turned = tile.crop((0, 0, side, side)).transpose(Image.Transpose.TRANSPOSE)
            tile = self.canvas(1, 1)
            tile.paste(turned, (0, 0))
        if flip_x:
            tile = tile.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        if flip_y:
            tile = tile.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
        return tile

    def canvas(self, columns, rows):
        size = columns * self.size[0], rows * self.size[1]
        mode = self.image.mode
        return Image.new(mode, size, self.blank if mode == "P" else (0,) * len(mode))


def _tilemap(reader, tileset):
    columns, rows, bits, number, *flips = reader.unpack("HHHIIII10x")
    if bits != 32 or not number:
        raise ValueError("Unsupported Aseprite tile format")
    if tileset is None or tileset.image is None:
        raise ValueError("The Aseprite file does not contain the tileset of a tilemap")
    w, h = tileset.size
    count = columns * rows
    if not count or count > 1_048_576 or count * w * h > 16_777_216:
        raise ValueError("Unsupported Aseprite tilemap dimensions")
    shift = (number & -number).bit_length() - 1
    tiles = {}
    canvas = tileset.canvas(columns, rows)
    for place, (value,) in enumerate(struct.iter_unpack("<I", _inflate(reader.tail(), count * 4))):
        index = (value & number) >> shift
        # The editor shows nothing for a tile that its tileset does not have.
        if value == tileset.empty or (not tileset.empty and not index) or index >= tileset.count:
            continue
        if value not in tiles:
            tiles[value] = tileset.tile(index, *(mask and value & mask == mask for mask in flips))
        canvas.paste(tiles[value], (place % columns * w, place // columns * h))
    return canvas


def _cel(reader, depth, previous, tilesets):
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
            raw = _inflate(raw, size)
        if len(raw) != size:
            raise ValueError("Invalid Aseprite pixel count")
        bitmap = _bitmap(depth, (w, h), raw)
    elif kind == 3:
        bitmap = _tilemap(reader, tilesets(layer))
    else:
        raise ValueError(f"Unsupported Aseprite cel type {kind}")
    return layer, (x, y, opacity, z, bitmap)


# The numbers of the file format.
_BLENDS = dict(
    enumerate(
        (
            "multiply",
            "screen",
            "overlay",
            "darken",
            "lighten",
            "color_dodge",
            "color_burn",
            "hard_light",
            "soft_light",
            "difference",
            "exclusion",
            "hue",
            "saturation",
            "color",
            "luminosity",
            "add",
            "subtract",
            "divide",
        ),
        1,
    )
)


def _merge(canvas, layer, mode, opacity):
    if opacity < 255:
        layer.putalpha(layer.getchannel("A").point(lambda p: round(p * opacity / 255)))
    if mode and mode not in _BLENDS:
        raise ValueError(f"Unsupported Aseprite blend mode {mode}")
    composite(canvas, layer, MODES[_BLENDS[mode]] if mode else None)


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
        tilesets: dict[int, Tileset] = {}
        tilemaps: dict[int, int] = {}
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
            waiting = []  # A tilemap needs its tileset, wherever that is in the frame.
            for _ in range(n or old):
                length, kind = frame.unpack("IH")
                r = Reader(frame.take(length - 6))
                if kind == 0x2004:
                    bits, category, depth, blend, opacity = r.unpack("HHH4xHB3x")
                    name = r.string()
                    if depth >= len(parents) or category not in (0, 1, 2):
                        raise ValueError("Unsupported Aseprite layer hierarchy")
                    if not flags & 1 or (category == 1 and not flags & 2):
                        opacity = 255
                    if category == 1 and not flags & 2:
                        blend = 0
                    number = len(self.layers)
                    if category == 2:
                        (tilemaps[number],) = r.unpack("I")
                    self.layers.append((bits, category, blend, opacity, name))
                    self.children.setdefault(parents[depth], []).append(number)
                    parents = parents[: depth + 1]
                    if category == 1:
                        parents.append(number)
                elif kind == 0x2005:
                    waiting.append(r)
                elif kind == 0x2023:
                    tileset = Tileset(r, self.depth, self.transparent)
                    tilesets[tileset.id] = tileset
                    pixels += tileset.pixels
                    if pixels > 134217728:
                        raise ValueError("Aseprite cel memory limit exceeded")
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
            for r in waiting:
                number, cel = _cel(
                    r, self.depth, self.frames, lambda i: tilesets.get(tilemaps.get(i, -1))
                )
                if number >= len(self.layers):
                    raise ValueError("Aseprite cel references an unknown layer")
                pixels += cel[-1].width * cel[-1].height
                if pixels > 134217728:
                    raise ValueError("Aseprite cel memory limit exceeded")
                cels[number] = cel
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
                if category == 1:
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
