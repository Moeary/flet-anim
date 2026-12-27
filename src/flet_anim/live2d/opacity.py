"""Opacity channels not drawn by the Cubism motion player itself."""

import json
import math
from bisect import bisect_right
from dataclasses import dataclass


def pose_ids(data: bytes) -> set[str]:
    """A pose3 file owns both its named parts and their linked parts."""
    try:
        groups = json.loads(data).get("Groups") or ()
        return {
            name
            for group in groups
            for item in group
            for name in (item.get("Id"), *(item.get("Link") or ()))
            if isinstance(name, str)
        }
    except (ValueError, TypeError, AttributeError):
        return set()


def _cubic(a: float, b: float, c: float, d: float, t: float) -> float:
    s = 1 - t
    return a * s**3 + 3 * b * t * s**2 + 3 * c * s * t**2 + d * t**3


@dataclass(frozen=True)
class Curve:
    """An indexed motion3 curve, evaluated in motion time at both play and seek."""

    times: tuple[float, ...]
    segments: tuple[tuple[float, ...], ...]
    restricted: bool

    @classmethod
    def read(cls, points: list, restricted: bool) -> "Curve":
        if (
            not isinstance(points, list)
            or len(points) < 2
            or not all(type(v) in (float, int) and math.isfinite(v) for v in points)
        ):
            raise ValueError("Expected finite opacity curve points")
        segments = []
        i = 0
        while i + 2 < len(points):
            kind = points[i + 2]
            end = i + (7 if kind == 1 else 3)
            if kind not in (0, 1, 2, 3) or end + 1 >= len(points) or points[end] <= points[i]:
                raise ValueError("Invalid opacity curve segment")
            segments.append(tuple(points[i : end + 2]))
            i = end
        segments.append(tuple(points[i:]))
        return cls(tuple(row[0] for row in segments), tuple(segments), restricted)

    def at(self, seconds: float) -> float:
        i = max(0, bisect_right(self.times, seconds) - 1)
        row = self.segments[i]
        a, y = row[:2]
        if len(row) == 2 or row[2] == 2:
            value = y
        elif row[2] == 3:
            value = row[-1]
        else:
            b, z = row[-2:]
            t = max(0.0, (seconds - a) / (b - a))
            if row[2] == 0:
                value = y + (z - y) * t
            else:
                if not self.restricted:
                    low, high = 0.0, 1.0
                    for _ in range(26):
                        t = (low + high) / 2
                        if _cubic(a, row[3], row[5], b, t) < seconds:
                            low = t
                        else:
                            high = t
                value = _cubic(y, row[4], row[6], z, t)
        return max(0.0, min(1.0, value))


def channels(
    data: bytes, parts: dict[str, int], posed: set[str]
) -> tuple[Curve | None, dict[int, Curve]]:
    """Compile only the affected curves, once when the SDK loads the motion."""
    if b"Opacity" not in data and b"\\u" not in data:
        return None, {}
    motion = json.loads(data)
    restricted = bool(motion.get("Meta", {}).get("AreBeziersRestricted"))
    model = None
    direct = {}
    for row in motion.get("Curves", ()):
        target, name = row.get("Target"), row.get("Id")
        if target == "Model" and name == "Opacity":
            model = Curve.read(row["Segments"], restricted)
        elif target == "PartOpacity" and name in parts and name not in posed:
            direct[parts[name]] = Curve.read(row["Segments"], restricted)
    return model, direct
