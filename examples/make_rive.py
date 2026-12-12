"""Encode a small original Rive v7 fixture: a capsule and a pulsing orbit.

Field numbers follow rive-app/rive-runtime's generated property definitions.
The file contains no embedded external assets.
"""

import struct
from pathlib import Path


def _uint(x):
    return bytes([x]) if x < 128 else bytes([128 | (x & 127)]) + _uint(x >> 7)


def _object(kind, fields):
    out = bytearray(_uint(kind))
    for k, v in fields.items():
        out.extend(_uint(k))
        if isinstance(v, str):
            b = v.encode()
            out.extend(_uint(len(b)) + b)
        elif k == 37:
            out.extend(struct.pack("<I", v))
        elif isinstance(v, float):
            out.extend(struct.pack("<f", v))
        else:
            out.extend(_uint(v))
    return out + b"\x00"


def generate(path):
    buf = bytearray(b"RIVE\x07\x00\x00\x00")

    def put(k, fields):
        buf.extend(_object(k, fields))

    put(23, {})
    put(1, {4: "Orbit", 7: 320.0, 8: 240.0, 11: 0.0, 12: 0.0})
    # Four objects per shape. Child 1 is the moving satellite.
    for i, (x, y, w, h, color) in enumerate(
        [
            (65, 86, 48, 48, 0xFFF8CE70),
            (160, 120, 86, 86, 0xFF56E5C3),
            (160, 120, 120, 120, 0xFF2779AD),
            (160, 120, 170, 170, 0xFF153B56),
        ]
    ):
        index = 1 + i * 4
        put(3, {4: "orb" + str(i), 5: 0, 13: float(x), 14: float(y)})
        put(4, {5: index, 20: float(w), 21: float(h)})
        put(20, {5: index})
        put(18, {5: index + 2, 37: color})
    put(31, {55: "Drift", 56: 60, 57: 120, 58: 1.0, 59: 1})
    put(25, {51: 1})
    for k, points in ((13, [65, 160, 255, 160, 65]), (14, [120, 28, 120, 212, 120])):
        put(26, {53: k})
        for i, v in enumerate(points):
            put(30, {67: i * 30, 68: 1, 70: float(v)})
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(buf)
    return path


if __name__ == "__main__":
    generate(Path(__file__).parent / "samples" / "orbit.riv")
