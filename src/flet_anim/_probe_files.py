"""Tiny procedurally generated format checks. No demo art, network or persistent cache."""

import gzip
import json
import struct
import zipfile
from pathlib import Path

from PIL import Image


def _save(path: Path, data: dict) -> Path:
    path.write_text(json.dumps(data), encoding="utf8")
    return path


def _aseprite(path: Path, frames: list[Image.Image]) -> Path:
    def chunk(tag, body):
        return struct.pack("<IH", 6 + len(body), tag) + body

    layer = chunk(0x2004, struct.pack("<HHH4xHB3xH", 3, 0, 0, 0, 255, 1) + b"T")
    payload = bytearray()
    for i, image in enumerate(frames):
        cel = chunk(
            0x2005, struct.pack("<HhhBHh5xHH", 0, 0, 0, 255, 0, 0, *image.size) + image.tobytes()
        )
        body = cel if i else layer + cel
        count = 1 if i else 2
        payload += struct.pack("<IHHH2xI", 16 + len(body), 0xF1FA, count, 150, count) + body
    header = struct.pack(
        "<I5HIH", 128 + len(payload), 0xA5E0, len(frames), *frames[0].size, 32, 1, 150
    )
    path.write_bytes(header.ljust(128, b"\0") + payload)
    return path


def _lottie(root: Path, kind: str) -> Path:
    layers = [
        {
            "ty": 1,
            "ind": i + 1,
            "sw": 8,
            "sh": 8,
            "sc": color,
            "st": 0,
            "ip": i * 3,
            "op": i * 3 + 3,
            "ks": {
                k: {"a": 0, "k": v}
                for k, v in {"p": [0, 0], "a": [0, 0], "r": 0, "s": [100, 100], "o": 100}.items()
            },
        }
        for i, color in enumerate(("#ff0000", "#00ffff"))
    ]
    doc = {"v": "5.7.4", "w": 8, "h": 8, "ip": 0, "op": 6, "fr": 20, "layers": layers}
    if kind == "lottie":
        return _save(root / "p.json", doc)
    data = json.dumps(doc).encode()
    if kind == "tgs":
        (root / "p.tgs").write_bytes(gzip.compress(data))
        return root / "p.tgs"
    with zipfile.ZipFile(root / "p.lottie", "w") as stream:
        stream.writestr("manifest.json", '{"version":"2","animations":[{"id":"p"}]}')
        stream.writestr("a/p.json", data)
    return root / "p.lottie"


def _rig(root: Path, kind: str, family: str) -> Path:
    sprite = {"name": "tile", "x": 0, "y": 0, "width": 8, "height": 8}
    if kind == "dragonbones":
        _save(root / "p_tex.json", {"imagePath": "p.png", "SubTexture": [sprite]})
        return _save(
            root / "p_ske.json",
            {
                "frameRate": 10,
                "armature": [
                    {
                        "name": "test",
                        "aabb": {"width": 20, "height": 16},
                        "bone": [{"name": "root"}],
                        "slot": [{"name": "s", "parent": "root"}],
                        "skin": [{"slot": [{"name": "s", "display": [{"name": "tile"}]}]}],
                        "animation": [
                            {
                                "name": "test",
                                "duration": 4,
                                "bone": [
                                    {
                                        "name": "root",
                                        "translateFrame": [
                                            {"duration": 2, "x": -3},
                                            {"duration": 2, "x": 3},
                                        ],
                                    }
                                ],
                            }
                        ],
                    }
                ],
            },
        )
    (root / "p.atlas").write_text(
        "p.png\nsize: 8,8\nformat: RGBA8888\nfilter: Linear,Linear\nrepeat: none\n"
        "tile\n  rotate: false\n  xy: 0,0\n  size: 8,8\n  orig: 8,8\n  offset: 0,0\n  index: -1\n",
        encoding="utf8",
    )
    return _save(
        root / "p.json",
        {
            "skeleton": {"spine": family + ".0"},
            "bones": [{"name": "root"}],
            "slots": [{"name": "s", "bone": "root", "attachment": "tile"}],
            "skins": [{"name": "default", "attachments": {"s": {"tile": sprite}}}],
            "animations": {
                "test": {
                    "bones": {
                        "root": {
                            "translate": [
                                {"time": 0, "x": 0, "y": 0},
                                {"time": 0.4, "x": 3, "y": 0},
                            ]
                        }
                    }
                }
            },
        },
    )


def probe_file(root: Path, kind: str, family: str) -> Path:
    """Create only the two-color or translated-tile input needed for one backend."""
    if kind in ("lottie", "tgs", "dotlottie"):
        return _lottie(root, kind)
    frames = [Image.new("RGBA", (8, 8), color) for color in ("red", "cyan")]
    if kind == "aseprite":
        return _aseprite(root / "p.aseprite", frames)
    if kind in ("spine", "dragonbones"):
        frames[0].save(root / "p.png")
        return _rig(root, kind, family)
    if kind == "sequence":
        for i, frame in enumerate(frames):
            frame.save(root / f"{i}.png")
        return root
    if kind == "sheet":
        sheet = Image.new("RGBA", (16, 8))
        for i, frame in enumerate(frames):
            sheet.paste(frame, (8 * i, 0))
        sheet.save(root / "p.png")
        return _save(
            root / "p.json",
            {
                "meta": {"image": "p.png"},
                "frames": [
                    {"frame": {"x": 8 * i, "y": 0, "w": 8, "h": 8}, "duration": 150}
                    for i in range(2)
                ],
            },
        )
    ext = "gif" if kind == "image" else kind
    path = root / f"p.{ext}"
    frames[0].save(
        path,
        format="PNG" if ext == "apng" else ext.upper(),
        save_all=True,
        append_images=frames[1:],
        duration=150,
        loop=0,
    )
    return path
