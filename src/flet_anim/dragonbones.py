"""DragonBones JSON player with a Pillow-based 2-D skeletal renderer."""

import json
import math
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw

from .core.raster import RasterView, rate
from .core.session import Command
from .core.view import Held, hold

# Affines use the DragonBones (a,b,c,d,tx,ty) representation.
IDENTITY = (1, 0, 0, 1, 0, 0)


def _point(m, x, y):
    a, b, c, d, tx, ty = m
    return a * x + c * y + tx, b * x + d * y + ty


def _product(m, n):
    a, b, c, d, _, _ = m
    e, f, g, h, x, y = n
    return a * e + c * f, b * e + d * f, a * g + c * h, b * g + d * h, *_point(m, x, y)


def _inverse(m):
    a, b, c, d, x, y = m
    det = a * d - b * c
    if abs(det) < 1e-9:
        return None
    return d / det, -b / det, -c / det, a / det, (c * y - d * x) / det, (b * x - a * y) / det


def _transform(t):
    x, y = t.get("x", 0), t.get("y", 0)
    sx, sy = t.get("scX", 1), t.get("scY", 1)
    rotation = t.get("rotate", t.get("skY", 0))
    rx = math.radians(t.get("skX", rotation + t.get("skew", 0)))
    ry = math.radians(rotation)
    return math.cos(ry) * sx, math.sin(ry) * sx, -math.sin(rx) * sy, math.cos(rx) * sy, x, y


def _tween(frame, t):
    curve = frame.get("curve")
    if curve and len(curve) == 4:
        x1, y1, x2, y2 = curve

        def bez(a, b, x):
            return 3 * (1 - x) ** 2 * x * a + 3 * (1 - x) * x * x * b + x**3

        lo, hi = 0.0, 1.0
        for _ in range(14):
            mid = (lo + hi) / 2
            if bez(x1, x2, mid) < t:
                lo = mid
            else:
                hi = mid
        return bez(y1, y2, (lo + hi) * 0.5)
    e = frame.get("tweenEasing")
    if e is None or abs(e) > 2:
        return 0.0
    if e > 1:
        return t + (0.5 - 0.5 * math.cos(t * math.pi) - t) * (e - 1)
    if e < -1:
        return t + (math.acos(1 - 2 * t) / math.pi - t) * (-e - 1)
    return t + e * t * (1 - t)


def _sample(frames, t, defaults, sub=None, wrap=True):
    if not frames:
        return dict(defaults)
    for index, current in enumerate(frames):
        duration = max(1, current.get("duration", 1))
        if t < duration or index == len(frames) - 1:
            break
        t -= duration
    following = frames[(index + 1) % len(frames)] if wrap or index < len(frames) - 1 else current
    weight = _tween(current, max(0.0, min(1.0, t / duration)))
    first = current.get(sub, current) if sub else current
    second = following.get(sub, following) if sub else following
    result = {}
    for key, base in defaults.items():
        a = first.get(key, base)
        delta = second.get(key, base) - a
        if key in ("rotate", "skX", "skY"):
            turns = current.get("clockwise", current.get("tweenRotate", 0))
            if turns == 0:
                delta = (delta + 180) % 360 - 180
            else:
                delta += 360 * (
                    turns
                    - (1 if turns > 0 and delta >= 0 else -1 if turns < 0 and delta <= 0 else 0)
                )
        result[key] = a + delta * weight
    return result


def _bone_transform(base, track, t, wrap):
    original = base.get("transform", {})
    if not track:
        return _transform(original)
    if "frame" in track:
        delta = _sample(
            track["frame"],
            t,
            {"x": 0, "y": 0, "skX": 0, "skY": 0, "scX": 1, "scY": 1},
            "transform",
            wrap,
        )
    else:
        delta = _sample(track.get("translateFrame"), t, {"x": 0, "y": 0}, wrap=wrap)
        rot = _sample(track.get("rotateFrame"), t, {"rotate": 0, "skew": 0}, wrap=wrap)
        scale = _sample(track.get("scaleFrame"), t, {"x": 1, "y": 1}, wrap=wrap)
        delta.update(
            skX=rot["rotate"] + rot["skew"], skY=rot["rotate"], scX=scale["x"], scY=scale["y"]
        )
    angle = original.get("rotate", original.get("skY", 0))
    delta["x"] += original.get("x", 0)
    delta["y"] += original.get("y", 0)
    delta["skY"] += angle
    delta["skX"] += original.get("skX", angle + original.get("skew", 0))
    for k in ("scX", "scY"):
        delta[k] *= original.get(k, 1)
    return _transform(delta)


def _blit(target, image, transform, triangle=None):
    inv = _inverse(transform)
    if inv is None:
        return
    if not triangle:
        w, h = image.size
        points = [_point(transform, x, y) for x, y in ((0, 0), (0, h), (w, 0), (w, h))]
    else:
        points = triangle
    x = max(0, math.floor(min(a for a, _ in points)))
    y = max(0, math.floor(min(b for _, b in points)))
    w = min(target.width, math.ceil(max(a for a, _ in points))) - x
    h = min(target.height, math.ceil(max(b for _, b in points))) - y
    if w <= 0 or h <= 0:
        return
    a, b, c, d, _, _ = inv
    px, py = _point(inv, x, y)
    region = image.transform(
        (w, h), Image.Transform.AFFINE, (a, c, px, b, d, py), resample=Image.Resampling.BILINEAR
    )
    if triangle:
        mask = Image.new("L", (w, h))
        ImageDraw.Draw(mask).polygon([(a - x, b - y) for a, b in triangle], 255)
        target.paste(region, (x, y), mask)
    else:
        target.alpha_composite(region, (x, y))


def _tint(channel, multiplier, offset):
    return channel.point(lambda value: value * multiplier / 100 + offset)


def _basis(points):
    (x, y), (u, v), (s, t) = points
    return u - x, v - y, s - x, t - y, x, y


def _mesh(target, part, display, bones, bone_names, matrix, projection):
    vertices = display["vertices"]
    uv = display["uvs"]
    uv = list(zip(uv[::2], uv[1::2], strict=True))
    points = []
    weights = iter(display.get("weights", []))
    pose = display.get("bonePose", [])
    inverse = {pose[i]: _inverse(pose[i + 1 : i + 7]) for i in range(0, len(pose), 7)}
    for x, y in zip(vertices[::2], vertices[1::2], strict=True):
        if inverse:
            sx, sy = _point(display.get("slotPose", IDENTITY), x, y)
            px = py = 0.0
            for _ in range(int(next(weights))):
                idx = int(next(weights))
                factor = next(weights)
                lx, ly = _point(inverse[idx], sx, sy)
                wx, wy = _point(bones[bone_names[idx]], lx, ly)
                px += wx * factor
                py += wy * factor
        else:
            px, py = _point(matrix, x, y)
        points.append(_point(projection, px, py))
    layer = Image.new("RGBA", target.size)
    triangles = display["triangles"]
    for i in range(0, len(triangles), 3):
        indices = triangles[i : i + 3]
        tri = [points[k] for k in indices]
        src = _inverse(_basis([(uv[k][0] * part.width, uv[k][1] * part.height) for k in indices]))
        if src:
            _blit(layer, part, _product(_basis(tri), src), tri)
    target.alpha_composite(layer)


def _atlas(path, atlas):
    if atlas:
        return Path(atlas)
    stem = path.stem.removesuffix("_ske").removesuffix(".ske")
    for candidate in (stem + "_tex.json", stem + ".tex.json", "texture.json"):
        if (path.parent / candidate).is_file():
            return path.parent / candidate
    raise ValueError("Pass atlas=... pointing to the DragonBones texture JSON")


def _ordered(slots, keys, time):
    """DragonBones z-order keys contain (original index, displacement) pairs."""
    values = []
    for key in keys:
        values = key.get("zOrder", [])
        time -= max(1, key.get("duration", 1))
        if time < 0:
            break
    if not values:
        return slots
    result = [None] * len(slots)
    moved = set()
    for i, delta in zip(values[::2], values[1::2], strict=True):
        dest = i + delta
        if not 0 <= i < len(slots) or not 0 <= dest < len(slots) or result[dest] is not None:
            raise ValueError("Invalid DragonBones z-order key")
        result[dest] = slots[i]
        moved.add(i)
    others = iter(slot for i, slot in enumerate(slots) if i not in moved)
    return [slot if slot is not None else next(others) for slot in result]


def _deform(display, track, time, wrap):
    if not track:
        return display
    frames = track.get("frame", [])
    if not frames:
        return display
    for index, key in enumerate(frames):
        duration = max(1, key.get("duration", 1))
        if time < duration or index == len(frames) - 1:
            break
        time -= duration
    next_key = frames[(index + 1) % len(frames)] if wrap or index < len(frames) - 1 else key
    ratio = _tween(key, min(1, time / duration))
    points = list(display["vertices"])
    for current, weight in ((key, 1 - ratio), (next_key, ratio)):
        for k, offset in enumerate(current.get("vertices", []), current.get("offset", 0)):
            if 0 <= k < len(points):
                points[k] += offset * weight
    return dict(display, vertices=points)


def _ik(bones, definitions, constraints):
    """Solve one- and two-link planar chains in world coordinates."""

    def rotate(name, angle, weight):
        x, y = bones[name][4:]
        delta = math.remainder(angle, math.tau) * weight
        c, s = math.cos(delta), math.sin(delta)
        transform = (c, s, -s, c, x - c * x + s * y, y - s * x - c * y)
        for key, pose in bones.items():
            ancestor = key
            while ancestor:
                if ancestor == name:
                    bones[key] = _product(transform, pose)
                    break
                ancestor = definitions[ancestor].get("parent")

    for constraint in constraints:
        end = constraint["bone"]
        target = bones[constraint["target"]][4:]
        weight = max(0, min(1, constraint.get("weight", 1)))
        parent = definitions[end].get("parent")
        if parent and constraint.get("chain") == 1:
            x, y = bones[parent][4:]
            dx, dy = bones[end][4] - x, bones[end][5] - y
            a = math.hypot(dx, dy)
            b = definitions[end].get("length", 0) * math.hypot(*bones[end][:2])
            length = math.dist((x, y), target)
            if a * length > 1e-7:
                offset = math.acos(
                    max(-1.0, min(1.0, (length * length + a * a - b * b) / (2 * length * a)))
                )
                heading = math.atan2(target[1] - y, target[0] - x)
                aim = heading + (-offset if constraint.get("bendPositive", True) else offset)
                rotate(parent, aim - math.atan2(dy, dx), weight)
        x, y = bones[end][4:]
        rotate(
            end,
            math.atan2(target[1] - y, target[0] - x) - math.atan2(bones[end][1], bones[end][0]),
            weight,
        )


class DragonSource:
    def __init__(self, src, atlas, armature, animation, skin, canvas_size):
        path = Path(src)
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        arms = {a["name"]: a for a in data.get("armature", [])}
        if not arms or (armature and armature not in arms):
            raise ValueError(f"Missing DragonBones armature: {armature!r}")
        self.arm = arms[armature] if armature else next(iter(arms.values()))
        self.fps = rate(self.arm.get("frameRate", data.get("frameRate", 24)))
        self.tracks = {a["name"]: a for a in self.arm.get("animation", [])}
        self.skins = {
            skin.get("name", "default") or "default": {
                slot["name"]: slot.get("display", []) for slot in skin.get("slot", [])
            }
            for skin in self.arm["skin"]
        }
        self.skin = skin or next(iter(self.skins))
        if self.skin not in self.skins:
            raise ValueError(f"Unknown skin: {self.skin}")
        self.bones = {bone["name"]: bone for bone in self.arm["bone"]}
        self.hidden = set()
        spec = _atlas(path, atlas)
        meta = json.loads(spec.read_text(encoding="utf-8-sig"))
        self.regions = {r["name"]: r for r in meta["SubTexture"]}
        with Image.open(spec.parent / meta["imagePath"]) as im:
            self.sheet = im.convert("RGBA")
        bounds = self.arm.get("aabb", {})
        w, h = canvas_size or (
            bounds.get("width") or self.sheet.width,
            bounds.get("height") or self.sheet.height,
        )
        self.size = math.ceil(w), math.ceil(h)
        if not all(1 <= n <= 8192 for n in self.size):
            raise ValueError("Unsupported DragonBones canvas")
        self.projection = (*IDENTITY[:4], -bounds.get("x", -w / 2), -bounds.get("y", -h / 2))
        self.info = {
            "format": "DragonBones",
            "armature": self.arm["name"],
            "armatures": list(arms),
            "animations": {
                a: a_data.get("duration", 1) / self.fps for a, a_data in self.tracks.items()
            },
            "skins": list(self.skins),
            "slots": [s["name"] for s in self.arm["slot"]],
        }
        self.select(animation)
        self.region = lru_cache(maxsize=128)(self._crop)

    def _crop(self, name):
        spec = self.regions[name]
        x, y, w, h = [spec[k] for k in ("x", "y", "width", "height")]
        pixels = self.sheet.crop((x, y, x + w, y + h))
        if spec.get("rotated"):
            pixels = pixels.transpose(Image.Transpose.ROTATE_90)
        if "frameWidth" in spec:
            if not 0 < spec["frameWidth"] * spec["frameHeight"] <= 16777216:
                raise ValueError("Invalid DragonBones frame size")
            canvas = Image.new("RGBA", (spec["frameWidth"], spec["frameHeight"]))
            canvas.paste(pixels, (-spec.get("frameX", 0), -spec.get("frameY", 0)))
            return canvas
        return pixels

    def select(self, name):
        if name is None:
            name = next(iter(self.tracks), None)
        if name is not None and name not in self.tracks:
            raise ValueError(f"Unknown animation: {name}")
        self.name = name
        self.track = self.tracks.get(name, {})
        self.duration = max(1, self.track.get("duration", 1)) / self.fps
        self.info["duration"] = self.duration
        self.bone_tracks = {x["name"]: x for x in self.track.get("bone", [])}
        self.slot_tracks = {x["name"]: x for x in self.track.get("slot", [])}
        self.deforms = {
            (d.get("skin") or "default", d["slot"], d["name"]): d for d in self.track.get("ffd", [])
        }

    def command(self, name, *args):
        if name == "skin":
            if args[0] not in self.skins:
                raise ValueError(f"Unknown skin: {args[0]}")
            self.skin = args[0]
        elif name == "slot":
            key, visible = args
            if key not in self.info["slots"]:
                raise ValueError(f"Unknown slot: {key}")
            if visible:
                self.hidden.discard(key)
            else:
                self.hidden.add(key)
        else:
            raise ValueError(f"Unknown command {name}")

    def pose(self, seconds):
        frame = seconds * self.fps
        wrap = seconds < self.duration and getattr(self, "loop", True)
        bones: dict[str, tuple[float, ...]] = {}
        active = set()

        def world(name):
            if name in bones:
                return bones[name]
            if name in active:
                raise ValueError("Circular DragonBones bone parent")
            active.add(name)
            item = self.bones[name]
            parent = world(item["parent"]) if item.get("parent") else IDENTITY
            local = _bone_transform(item, self.bone_tracks.get(name), frame, wrap)
            bones[name] = _product(parent, local)
            active.remove(name)
            return bones[name]

        for name in self.bones:
            world(name)
        target = Image.new("RGBA", self.size)
        _ik(bones, self.bones, self.arm.get("ik", []))
        keys = self.track.get("zOrder", {}).get("frame", [])
        for slot in _ordered(self.arm["slot"], keys, frame):
            name = slot["name"]
            if name in self.hidden:
                continue
            track = self.slot_tracks.get(name, {})
            index = slot.get("displayIndex", 0)
            cursor = 0
            for key in track.get("displayFrame", track.get("frame", [])):
                if frame < cursor:
                    break
                index = key.get("value", key.get("displayIndex", index))
                cursor += key.get("duration", 1)
            displays = self.skins[self.skin].get(name, [])
            if not 0 <= index < len(displays):
                continue
            display = displays[index]
            if not display or display.get("type") in ("boundingBox", "path", 3, 4):
                continue
            part = self.region(display.get("path") or display["name"])
            color = slot.get("color", {})
            if track.get("colorFrame"):
                frames = track["colorFrame"]
                color = _sample(
                    frames,
                    frame,
                    dict.fromkeys(("rM", "gM", "bM", "aM"), 100),
                    "value" if "value" in frames[0] else "color",
                    wrap,
                )
            if color:
                part = Image.merge(
                    "RGBA",
                    [
                        _tint(channel, color.get(k + "M", 100), color.get(k + "O", 0))
                        for k, channel in zip("rgba", part.split(), strict=True)
                    ],
                )
            transform = _product(bones[slot["parent"]], _transform(display.get("transform", {})))
            if "triangles" in display:
                track = self.deforms.get((self.skin, name, display["name"]))
                display = _deform(display, track, frame, wrap)
                _mesh(target, part, display, bones, list(self.bones), transform, self.projection)
            else:
                pivot = display.get("pivot", {})
                offset = (
                    *IDENTITY[:4],
                    -pivot.get("x", 0.5) * part.width,
                    -pivot.get("y", 0.5) * part.height,
                )
                _blit(target, part, _product(self.projection, _product(transform, offset)))
        return target, {"animation": self.name, "skin": self.skin, "frame": int(frame)}

    def close(self):
        self.region.cache_clear()
        self.sheet.close()


class DragonBones(RasterView):
    """DragonBones JSON armature and one texture atlas."""

    def __init__(
        self,
        src,
        *,
        atlas=None,
        armature=None,
        animation=None,
        skin=None,
        canvas_size=None,
        **kwargs,
    ):
        super().__init__(
            src,
            DragonSource,
            options={
                "atlas": str(Path(atlas).resolve()) if atlas else None,
                "armature": armature,
                "animation": animation,
                "skin": skin,
                "canvas_size": canvas_size,
            },
            **kwargs,
        )

    _LOOK = frozenset(("slot",))
    _NAMES = {"animation": ((0, True),), "slot": ((0, False),)}

    def _remember(self, held: Held, command: Command) -> None:
        super()._remember(held, command)
        if command[0] in ("skin", "slot"):
            hold(held, command[:-1], command)

    def set_skin(self, name: str) -> None:
        self._send("skin", name)

    def set_slot_visible(self, name: str, visible: bool) -> None:
        self._send("slot", name, visible, key=("slot", name))
