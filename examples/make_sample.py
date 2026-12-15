"""Build an original, small articulated jellyfish as a portable Spine fixture."""

import json
import math
from pathlib import Path

from PIL import Image, ImageDraw

S = 3


def sprite(kind, warm):
    w, h = {"bell": (256, 196), "fin": (68, 94), "link": (34, 80), "tip": (46, 58)}[kind]
    canvas = Image.new("RGBA", (w * S, h * S))
    pen = ImageDraw.Draw(canvas)
    deep, base, light, glow = (
        ("#A33E6A", "#FF7795", "#FFBC9A", "#FFF0B0")
        if warm
        else ("#116490", "#27BECE", "#73F5EB", "#D3FFF8")
    )

    def ellipse(x, y, a, b, fill):
        pen.ellipse((x * S, y * S, a * S, b * S), fill)

    def line(points, col, width):
        pen.line([(x * S, y * S) for x, y in points], col, width=width * S, joint="curve")

    def star(x, y, r):
        pen.polygon(
            [
                (
                    (x + math.sin(i * math.pi / 4) * (r if i % 2 == 0 else r * 0.38)) * S,
                    (y + math.cos(i * math.pi / 4) * (r if i % 2 == 0 else r * 0.38)) * S,
                )
                for i in range(8)
            ],
            "#FFF6BD",
        )

    if kind == "bell":
        ellipse(7, 24, 249, 188, deep)
        ellipse(6, 9, 250, 176, base)
        ellipse(12, 2, 244, 152, light)
        ellipse(18, 12, 238, 150, base)
        ellipse(21, 17, 232, 134, light)
        ellipse(26, 28, 224, 135, base)
        for i in range(5):
            x = 6 + i * 47
            ellipse(x, 108, x + 55, 178 - abs(2 - i) * 5, light)
        ellipse(14, 73, 241, 156, base)
        ellipse(42, 51, 214, 158, deep)
        ellipse(48, 56, 208, 151, "#0B294A")
        ellipse(60, 63, 197, 139, "#113856")
        for x in (93, 163):
            ellipse(x - 10, 80, x + 10, 116, glow)
            ellipse(x - 6, 78, x + 7, 92, "#FFFFFF")
            ellipse(x - 10, 121, x + 10, 127, "#FCA3AC")
        line([(119, 112), (123, 116), (128, 117), (133, 116), (137, 112)], glow, 3)
        ellipse(52, 23, 87, 38, glow)
        ellipse(91, 18, 104, 29, glow)
        star(181, 32, 14)
        star(201, 53, 6)
        for x in (25, 230):
            ellipse(x - 8, 109, x + 8, 125, glow)
    elif kind == "fin":
        ellipse(6, 2, 61, 90, deep)
        ellipse(4, 1, 58, 80, base)
        ellipse(6, 2, 54, 66, light)
        ellipse(12, 7, 46, 58, base)
        star(28, 32, 13)
    elif kind == "link":
        pen.rounded_rectangle((4 * S, 0, 30 * S, 79 * S), 13 * S, base)
        pen.rounded_rectangle((8 * S, 2 * S, 21 * S, 76 * S), 6 * S, light)
        ellipse(10, 12, 18, 25, glow)
    else:
        ellipse(5, 0, 41, 54, deep)
        ellipse(4, 0, 40, 45, base)
        star(22, 23, 15)
    return canvas.resize((w, h), Image.Resampling.LANCZOS)


def generate(folder: Path, family="4.2") -> Path:
    folder.mkdir(exist_ok=True, parents=True)
    sheet = Image.new("RGBA", (512, 416))
    atlas = [
        "lumi.png",
        "size: 512,416",
        "format: RGBA8888",
        "filter: Linear,Linear",
        "repeat: none",
    ]
    positions = {"bell": (4, 4), "fin": (268, 4), "link": (350, 4), "tip": (404, 4)}
    for idx, palette in enumerate(("aqua", "peach")):
        for name, (x, y) in positions.items():
            y += idx * 208
            image = sprite(name, idx)
            w, h = image.size
            sheet.paste(image, (x, y))
            atlas.extend(
                [
                    palette + "_" + name,
                    "  rotate: false",
                    f"  xy: {x},{y}",
                    f"  size: {w},{h}",
                    f"  orig: {w},{h}",
                    "  offset: 0,0",
                    "  index: -1",
                ]
            )
    sheet.save(folder / "lumi.png")
    (folder / "lumi.atlas").write_text("\n".join(atlas) + "\n", encoding="ascii")
    bones = [{"name": "root"}, {"name": "body", "parent": "root", "y": 65}]
    slots = []
    skins = [{"name": name, "attachments": {}} for name in ("default", "peach")]

    def attach(bone, shape, x=0, y=0, angle=0):
        slot = "slot-" + bone
        slots.append({"name": slot, "bone": bone, "attachment": shape})
        for i, skin in enumerate(skins):
            w, h = sprite_sizes[shape]
            skin["attachments"][slot] = {
                shape: {
                    "type": "region",
                    "path": ("peach_" if i else "aqua_") + shape,
                    "x": x,
                    "y": y,
                    "rotation": angle,
                    "width": w,
                    "height": h,
                }
            }

    sprite_sizes = {k: sprite(k, False).size for k in positions}
    for i in range(5):
        x = i - 2
        strand = f"arm{i}"
        bones.append({"name": strand, "parent": "body", "x": x * 39, "y": -46, "rotation": x * 7})
        attach(strand, "link", y=-31)
        bones.append({"name": strand + "b", "parent": strand, "y": -55})
        attach(strand + "b", "link", y=-29)
        bones.append({"name": strand + "c", "parent": strand + "b", "y": -58})
        attach(strand + "c", "tip", y=-10)
    for side in (-1, 1):
        name = f"fin{side}"
        bones.append(
            {"name": name, "parent": "body", "x": 105 * side, "y": -5, "rotation": side * 37}
        )
        attach(name, "fin", y=-31)
    attach("body", "bell")

    def animation(wave):
        duration = 1.6 if wave else 3.2

        def keys(fn):
            return [{"time": round(duration * i / 16, 4), **fn(math.pi * i / 8)} for i in range(17)]

        def rotation(fn):
            return keys(lambda t: {"angle" if family == "3.8" else "value": round(fn(t), 3)})

        tracks = {
            "body": {
                "translate": keys(
                    lambda t: {"x": round(7 * math.sin(t), 3), "y": round(-16 * math.cos(t), 3)}
                ),
                "rotate": rotation(lambda t: (9 if wave else 3) * math.sin(t)),
            }
        }
        for i in range(5):
            for joint, suffix in enumerate(("", "b", "c")):
                phase = i * 0.46 - joint * 0.85
                tracks[f"arm{i}" + suffix] = {
                    "rotate": rotation(lambda t, p=phase, j=joint: (8 + j * 5) * math.sin(t + p))
                }
        for side in (-1, 1):
            tracks[f"fin{side}"] = {
                "rotate": rotation(
                    lambda t, s=side: s * (45 if wave else 12) * math.cos((2 if wave else 1) * t)
                )
            }
        return {"bones": tracks}

    version = {
        "3.8": "3.8.75",
        "4.0": "4.0.64",
        "4.1": "4.1.24",
        "4.2": "4.2.43",
        "4.3": "4.3.02",
    }[family]
    model = {
        "skeleton": {"spine": version, "width": 360, "height": 360},
        "bones": bones,
        "slots": slots,
        "skins": skins,
        "animations": {"idle": animation(False), "wave": animation(True)},
    }
    path = folder / "lumi.json"
    path.write_text(json.dumps(model, separators=(",", ":")) + "\n", encoding="utf-8")
    return path


if __name__ == "__main__":
    generate(Path(__file__).parent / "lumi")
