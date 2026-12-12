"""Reproducible, original animation samples, generated without external art."""

import gzip
import io
import json
import math
import struct
import zipfile
import zlib
from pathlib import Path

from PIL import Image, ImageDraw

SAMPLES = Path(__file__).resolve().parent / "samples"


def _write(path, data):
    path.write_text(json.dumps(data, separators=(",", ":")) + "\n", encoding="utf-8")


def _star(draw, x, y, size, fill):
    draw.polygon(
        [
            (
                x + math.sin(i * math.pi / 4) * size * (0.38 if i % 2 else 1),
                y + math.cos(i * math.pi / 4) * size * (0.38 if i % 2 else 1),
            )
            for i in range(8)
        ],
        fill,
    )


def orbit(t, *, icon=False):
    image = Image.new("RGBA", (288, 288))
    d = ImageDraw.Draw(image)
    d.ellipse((55, 55, 233, 233), "#186084")
    d.ellipse((61, 61, 227, 227), "#31C9CD")
    d.ellipse((77, 70, 213, 211), "#B6F7D6")
    for i in range(6):
        x = 144 + 58 * math.sin(i * math.pi / 3 + 2 * math.pi * t)
        y = 144 + 58 * math.cos(i * math.pi / 3 + 2 * math.pi * t)
        d.ellipse((x - 18, y - 18, x + 18, y + 18), "#1DA8B8")
    _star(d, 144, 144, 36, "#176A8E")
    for i in range(8):
        x = 144 + 116 * math.cos(2 * math.pi * t - i * 0.16)
        y = 144 + 116 * math.sin(2 * math.pi * t - i * 0.16)
        r = 18 - 2 * i
        d.ellipse((x - r, y - r, x + r, y + r), (255, 185 + 6 * i, 87, 255 - 24 * i))
    _star(
        d,
        144 + 116 * math.cos(2 * math.pi * t),
        144 + 116 * math.sin(2 * math.pi * t),
        24,
        "#FFF3B7",
    )
    return image if icon else image.resize((144, 144), Image.Resampling.LANCZOS)


def sequences(folder):
    frames = [orbit(i / 24) for i in range(24)]
    seq = folder / "sequence"
    seq.mkdir(parents=True, exist_ok=True)
    sheet = Image.new("RGBA", (144 * 6, 144 * 4))
    cells = []
    for i, f in enumerate(frames):
        f.save(seq / f"orbit{i}.png")
        x, y = i % 6 * 144, i // 6 * 144
        sheet.paste(f, (x, y))
        cells.append(
            {"filename": f"orbit{i}", "frame": {"x": x, "y": y, "w": 144, "h": 144}, "duration": 60}
        )
    sheet.save(folder / "sheet.png")
    _write(
        folder / "sprites.json",
        {
            "frames": cells,
            "meta": {
                "image": "sheet.png",
                "frameTags": [
                    {"name": "Orbit", "from": 0, "to": 23, "direction": "forward"},
                    {"name": "Bounce", "from": 0, "to": 12, "direction": "pingpong"},
                ],
            },
        },
    )
    for name, fmt in [("orbit.apng", "PNG"), ("orbit.webp", "WEBP"), ("orbit.gif", "GIF")]:
        frames[0].save(
            folder / name,
            format=fmt,
            save_all=True,
            append_images=frames[1:],
            disposal=2 if fmt == "GIF" else 0,
            duration=60,
            lossless=True,
            loop=0,
        )


def _chunk(tag, data):
    return struct.pack("<IH", len(data) + 6, tag) + data


def _str(s):
    data = s.encode()
    return struct.pack("<H", len(data)) + data


def aseprite(folder):
    # A pixel-art companion with two moving antennae and a blinking visor.
    frames = []
    for i in range(12):
        im = Image.new("RGBA", (48, 48))
        d = ImageDraw.Draw(im)
        t = i / 12 * 2 * math.pi
        y = round(3 * math.sin(t))
        d.rectangle((23, 9, 24, 16), "#78C4EC")
        d.rectangle((21, 5, 26, 9), "#FFB548")
        d.rectangle((22, 5, 24, 7), "#FFFCC5")
        for x in (4, 39):
            z = round(4 * math.cos(t))
            d.rectangle((x, 20 - z, x + 5, 31 - z), "#32609D")
            d.rectangle((x, 20 - z, x + 5, 24 - z), "#87EFFD")
        d.rectangle((10, 13, 37, 37), "#1781B1")
        d.rectangle((8, 16, 39, 34), "#53D4E0")
        d.rectangle((12, 13, 35, 16), "#BCFFEB")
        d.rectangle((12, 18, 35, 31), "#162C50")
        for x in (16, 28):
            d.rectangle((x, 21 if i != 6 else 25, x + 3, 26), "#83FFE1")
            d.rectangle((x - 1, 28, x + 4, 28), "#FFAB93")
        d.rectangle((14, 38, 19, 40), "#F9CF63")
        d.rectangle((28, 38, 33, 40), "#F9CF63")
        chunks = []
        if not i:
            chunks.append(
                _chunk(0x2004, struct.pack("<HHH4xHB3x", 3, 0, 0, 0, 255) + _str("Scout"))
            )
            tags = struct.pack("<H8x", 2)
            for a, b, name in [(0, 11, "Hover"), (4, 8, "Wink")]:
                tags += struct.pack("<HHB12x", a, b, 0) + _str(name)
            chunks.append(_chunk(0x2018, tags))
        kind = 1 if i == 11 else 2 if i else 0
        payload = (
            struct.pack("<H", 0)
            if kind == 1
            else struct.pack("<HH", 48, 48)
            + (zlib.compress(im.tobytes()) if kind else im.tobytes())
        )
        chunks.append(_chunk(0x2005, struct.pack("<HhhBHh5x", 0, 0, y, 255, kind, 0) + payload))
        raw = b"".join(chunks)
        frames.append(
            struct.pack("<IHHH2xI", 16 + len(raw), 0xF1FA, len(chunks), 90, len(chunks)) + raw
        )
    payload = b"".join(frames)
    header = struct.pack("<I5HIH", 128 + len(payload), 0xA5E0, len(frames), 48, 48, 32, 1, 90)
    (folder / "scout.aseprite").write_bytes(header.ljust(128, b"\0") + payload)


def lottie(folder):
    layers = []
    for i, color in enumerate([[1, 0.75, 0.28, 1], [0.36, 0.92, 0.83, 1], [0.41, 0.66, 0.99, 1]]):
        positions = []
        for n in range(9):
            angle = n * math.pi / 4 + i * 2 * math.pi / 3
            positions.append([160 + 80 * math.sin(angle), 160 + 80 * math.cos(angle), 0])
        keys = [
            {
                "t": n * 8,
                "s": v,
                "e": positions[n + 1],
                "o": {"x": 0.33, "y": 0.33},
                "i": {"x": 0.67, "y": 0.67},
            }
            for n, v in enumerate(positions[:-1])
        ]
        keys.append({"t": 64, "s": positions[-1]})
        layers.append(
            {
                "ty": 4,
                "ip": 0,
                "op": 64,
                "st": 0,
                "ind": i + 1,
                "nm": f"Orb{i}",
                "ks": {
                    "o": {"a": 0, "k": 100},
                    "p": {"a": 1, "k": keys},
                    "a": {"a": 0, "k": [0, 0, 0]},
                    "s": {"a": 0, "k": [100, 100, 100]},
                    "r": {"a": 0, "k": 0},
                },
                "shapes": [
                    {
                        "ty": "el",
                        "p": {"a": 0, "k": [0, 0]},
                        "s": {"a": 0, "k": [52 + i * 12, 52 + i * 12]},
                    },
                    {"ty": "fl", "c": {"a": 0, "k": color}, "o": {"a": 0, "k": 100}},
                ],
            }
        )
    obj = {
        "v": "5.7.4",
        "fr": 32,
        "ip": 0,
        "op": 64,
        "w": 320,
        "h": 320,
        "nm": "Satellites",
        "ddd": 0,
        "assets": [],
        "layers": layers,
        "markers": [{"tm": 0, "dr": 32, "cm": "Half"}],
    }
    _write(folder / "orbs.json", obj)
    data = (folder / "orbs.json").read_bytes()
    (folder / "orbs.tgs").write_bytes(gzip.compress(data, mtime=0))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, content in (
            ("manifest.json", b'{"version":"2","animations":[{"id":"orbs"}]}'),
            ("a/orbs.json", data),
        ):
            z.writestr(zipfile.ZipInfo(name), content, compress_type=zipfile.ZIP_DEFLATED)
    (folder / "orbs.lottie").write_bytes(out.getvalue())


def dragon(folder):
    sheet = Image.new("RGBA", (512, 192))
    parts = {"hull": (0, 0, 240, 96), "tail": (248, 0, 104, 96), "fin": (358, 0, 88, 96)}
    regions = []
    for idx, (body, light, shade) in enumerate(
        [("#E39B32", "#FFF4AD", "#CA5B43"), ("#8B7FFF", "#A9FBF8", "#524EAB")]
    ):
        for part, (x, y, w, h) in parts.items():
            y += idx * 96
            regions.append({"name": f"{idx}_{part}", "x": x, "y": y, "width": w, "height": h})
            sprite = Image.new("RGBA", (w, h))
            d = ImageDraw.Draw(sprite)
            if part == "hull":
                d.ellipse((1, 8, 237, 87), shade)
                d.ellipse((0, 3, 236, 80), body)
                d.ellipse((90, 1, 236, 82), light)
                d.ellipse((123, 10, 230, 76), "#143B55")
                for a in (151, 193):
                    d.ellipse((a, 24, a + 11, 48), "#91FFE8")
                    d.ellipse((a, 22, a + 8, 30), "#FFFFFF")
                    d.ellipse((a, 53, a + 12, 58), "#F6989F")
                d.arc((169, 42, 188, 58), 10, 170, "#FFFFFF", 3)
                _star(d, 95, 31, 14, "#FFFFFF")
            elif part == "tail":
                d.polygon([(103, 48), (5, 3), (23, 48), (5, 92)], shade)
                d.polygon([(97, 48), (10, 5), (44, 48), (10, 90)], body)
                _star(d, 57, 48, 12, light)
            else:
                d.polygon([(86, 7), (54, 78), (3, 89), (18, 32)], shade)
                d.polygon([(82, 5), (52, 65), (3, 81), (13, 20)], light)
                d.polygon([(81, 10), (30, 54), (17, 62), (34, 13)], body)
            sheet.paste(sprite, (x, y))
    sheet.save(folder / "ray_tex.png")
    _write(
        folder / "ray_tex.json",
        {"imagePath": "ray_tex.png", "SubTexture": regions, "width": 512, "height": 192},
    )
    names = ("tail", "hull", "fin")
    bones = [
        {"name": "root"},
        {"name": "hull", "parent": "root"},
        {"name": "tail", "parent": "hull", "transform": {"x": -94}},
        {"name": "fin", "parent": "hull", "transform": {"x": -10, "y": 10}},
    ]
    slots = [{"name": p, "parent": p} for p in names]
    skins = []
    for i, name in enumerate(("gold", "indigo")):
        skins.append(
            {
                "name": name,
                "slot": [
                    {
                        "name": p,
                        "display": [
                            {
                                "name": f"{i}_{p}",
                                "type": "image",
                                "pivot": {
                                    "x": {"tail": 0.95, "hull": 0.5, "fin": 0.89}[p],
                                    "y": 0.12 if p == "fin" else 0.5,
                                },
                            }
                        ],
                    }
                    for p in names
                ],
            }
        )

    def keys(k, v):
        return [{k: value, "duration": 12, "tweenEasing": 0} for value in v]

    animations = [
        {
            "name": name,
            "duration": 48,
            "playTimes": 0,
            "bone": [
                {
                    "name": "hull",
                    "translateFrame": keys("y", [-14, 0, 14, 0]),
                    "rotateFrame": keys("rotate", [0, 8, 0, -8]),
                },
                {"name": "tail", "rotateFrame": keys("rotate", [-amp, 0, amp, 0])},
                {"name": "fin", "rotateFrame": keys("rotate", [0, -amp, 0, amp])},
            ],
        }
        for name, amp in (("Glide", 16), ("Flick", 40))
    ]
    _write(
        folder / "ray_ske.json",
        {
            "version": "5.5",
            "name": "Ray",
            "frameRate": 24,
            "armature": [
                {
                    "name": "Ray",
                    "aabb": {"x": -240, "y": -160, "width": 410, "height": 320},
                    "bone": bones,
                    "slot": slots,
                    "skin": skins,
                    "animation": animations,
                }
            ],
        },
    )


def main():
    SAMPLES.mkdir(parents=True, exist_ok=True)
    orbit(0.83, icon=True).save(SAMPLES.parent / "icon.png")
    for func in sequences, aseprite, lottie, dragon:
        func(SAMPLES)


if __name__ == "__main__":
    main()
