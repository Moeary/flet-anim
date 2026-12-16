"""DragonBones JSON player with a Pillow-based 2-D skeletal renderer."""

import copy
import json
import math
from functools import lru_cache
from pathlib import Path
from typing import Any

from PIL import Image, ImageChops, ImageDraw

from .core._names import unknown
from .core._paths import local_path
from .core.blend import composite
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


def _number(data, key, default: Any = 0) -> Any:
    """Exporters omit default values, and some write null or "NaN" in their place."""
    value = data.get(key)
    return default if value is None or value == "NaN" else value


def _parts(t):
    """Position, rotation, skew (in degrees) and scale of a transform."""
    if "rotate" in t or "skew" in t:
        rotation, skew = _number(t, "rotate"), _number(t, "skew")
    else:
        rotation = _number(t, "skY")
        skew = _number(t, "skX") - rotation
    return {
        "x": _number(t, "x"),
        "y": _number(t, "y"),
        "rotate": rotation,
        "skew": skew,
        "scX": _number(t, "scX", 1),
        "scY": _number(t, "scY", 1),
    }


def _matrix(parts):
    ry = math.radians(parts["rotate"])
    rx = math.radians(parts["rotate"] + parts["skew"])
    sx, sy = parts["scX"], parts["scY"]
    return (
        math.cos(ry) * sx,
        math.sin(ry) * sx,
        -math.sin(rx) * sy,
        math.cos(rx) * sy,
        parts["x"],
        parts["y"],
    )


def _transform(t):
    return _matrix(_parts(t))


def _bezier(points, t):
    """The height of a chain of cubic curves at a horizontal position."""
    if len(points) % 3 == 1:  # The first and the last point are implied.
        points = [0, 0, *points, 1, 1]
    start = 0
    while start + 13 < len(points) and points[start + 6] < t:
        start += 6
    x0, y0, x1, y1, x2, y2, x3, y3 = points[start : start + 8]

    def at(a, b, c, d, x):
        u = 1 - x
        return a * u**3 + 3 * b * u * u * x + 3 * c * u * x * x + d * x**3

    lo, hi = 0.0, 1.0
    for _ in range(14):
        mid = (lo + hi) / 2
        if at(x0, x1, x2, x3, mid) < t:
            lo = mid
        else:
            hi = mid
    return at(y0, y1, y2, y3, (lo + hi) / 2)


def _tween(frame, t):
    curve = frame.get("curve")
    if curve and len(curve) >= 4:
        return _bezier(curve, t)
    e = _number(frame, "tweenEasing", None)
    if e is None or abs(e) > 2:
        return 0.0
    if e > 1:
        return t + (0.5 - 0.5 * math.cos(t * math.pi) - t) * (e - 1)
    if e < -1:
        return t + (math.acos(1 - 2 * t) / math.pi - t) * (-e - 1)
    return t + e * t * (1 - t)


def _segment(frames, t, end, wrap):
    """The current key, the next one and the progress between them.

    The last key lasts until the end of the animation, whatever its own duration says.
    """
    for index, current in enumerate(frames):
        duration = max(1, _number(current, "duration", 1))
        if index == len(frames) - 1:
            duration = max(1, end)
        elif t >= duration:
            t -= duration
            end -= duration
            continue
        break
    following = frames[(index + 1) % len(frames)] if wrap or index < len(frames) - 1 else current
    return current, following, _tween(current, max(0.0, min(1.0, t / duration)))


def _sample(frames, t, defaults, end, wrap=True, values=lambda frame: frame):
    if not frames:
        return dict(defaults)
    current, following, weight = _segment(frames, t, end, wrap)
    first, second = values(current), values(following)
    result = {}
    for key, base in defaults.items():
        a = _number(first, key, base)
        delta = _number(second, key, base) - a
        if key == "rotate":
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


def _animate(base, track, t, end, wrap):
    """The local transform of a bone as parts."""
    parts = _parts(base.get("transform", {}))
    if not track:
        return parts
    if track.get("frame"):
        delta = _sample(
            track["frame"],
            t,
            {"x": 0, "y": 0, "rotate": 0, "skew": 0, "scX": 1, "scY": 1},
            end,
            wrap,
            lambda frame: _parts(frame.get("transform", {})),
        )
    else:
        delta = _sample(track.get("translateFrame"), t, {"x": 0, "y": 0}, end, wrap)
        delta |= _sample(track.get("rotateFrame"), t, {"rotate": 0, "skew": 0}, end, wrap)
        scale = _sample(track.get("scaleFrame"), t, {"x": 1, "y": 1}, end, wrap)
        delta |= {"scX": scale["x"], "scY": scale["y"]}
    for key, value in delta.items():
        parts[key] = parts[key] * value if key in ("scX", "scY") else parts[key] + value
    return parts


def _attach(parent, flipped, parts, bone):
    """Place a bone in its parent, which may pass on only a part of its transform.

    flipped tells that the parent itself has a negative horizontal scale.
    """
    scale, turn = bone.get("inheritScale", True), bone.get("inheritRotation", True)
    parts = dict(parts)
    x, y = parts["x"], parts["y"]
    heading = math.degrees(math.atan2(parent[1], parent[0]))
    if scale:
        if not turn:
            parts["rotate"] -= heading - (180 if flipped else 0)
        result = _product(parent, _matrix(parts))
    else:
        if turn and parent[0] * parent[3] - parent[1] * parent[2] < 0:
            parts["rotate"] = heading - parts["rotate"]
            if bone.get("inheritReflection", True):
                parts["skew"] += 180
        elif turn:
            parts["rotate"] += heading
        result = _matrix(parts)
    origin = _point(parent, x, y) if bone.get("inheritTranslation", True) else (x, y)
    return *result[:4], *origin


def _covered(points, size):
    """The pixel rectangle around some points, inside an image of a size. None if empty."""
    xs, ys = [x for x, _ in points], [y for _, y in points]
    left, top = max(0, math.floor(min(xs))), max(0, math.floor(min(ys)))
    right, bottom = min(size[0], math.ceil(max(xs))), min(size[1], math.ceil(max(ys)))
    return (left, top, right, bottom) if left < right and top < bottom else None


def _cut(image, inverse, box):
    """The part of a transformed image that covers a rectangle of the target."""
    a, b, c, d, _, _ = inverse
    x, y = _point(inverse, box[0], box[1])
    return image.transform(
        (box[2] - box[0], box[3] - box[1]),
        Image.Transform.AFFINE,
        (a, c, x, b, d, y),
        resample=Image.Resampling.BILINEAR,
    )


def _blit(target, image, transform):
    w, h = image.size
    corners = [_point(transform, x, y) for x, y in ((0, 0), (0, h), (w, 0), (w, h))]
    inverse, box = _inverse(transform), _covered(corners, target.size)
    if inverse and box:
        target.alpha_composite(_cut(image, inverse, box), box[:2])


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
            for _ in range(int(next(weights, 0))):
                idx, factor = int(next(weights, -1)), next(weights, None)
                if factor is None:
                    raise ValueError(f"Incomplete weights of mesh {display['name']!r}")
                lx, ly = _point(inverse[idx], sx, sy)
                wx, wy = _point(bones[bone_names[idx]], lx, ly)
                px += wx * factor
                py += wy * factor
        else:
            px, py = _point(matrix, x, y)
        points.append(_point(projection, px, py))
    bounds = _covered(points, target.size) if points else None
    if not bounds:
        return
    # Triangles in a row that share one transform, such as an undeformed mesh, are one cut.
    groups: list[tuple[tuple[float, ...], list]] = []
    triangles = display["triangles"]
    for i in range(0, len(triangles), 3):
        corners = triangles[i : i + 3]
        area = [points[k] for k in corners]
        texture = [(uv[k][0] * part.width, uv[k][1] * part.height) for k in corners]
        if groups and all(
            math.dist(_point(groups[-1][0], *at), source) < 0.01
            for at, source in zip(area, texture, strict=True)
        ):
            groups[-1][1].append(area)
        elif (screen := _inverse(_basis(area))) is not None:
            groups.append((_product(_basis(texture), screen), [area]))
    part = part.convert("RGBa")
    left, top = bounds[:2]
    layer = Image.new("RGBa", (bounds[2] - left, bounds[3] - top))
    for to_texture, areas in groups:
        box = _covered([point for area in areas for point in area], target.size)
        if not box:
            continue
        mask = Image.new("L", (box[2] - box[0], box[3] - box[1]))
        draw = ImageDraw.Draw(mask)
        for area in areas:
            draw.polygon([(x - box[0], y - box[1]) for x, y in area], 255)
        layer.paste(_cut(part, to_texture, box), (box[0] - left, box[1] - top), mask)
    target.alpha_composite(layer.convert("RGBA"), (left, top))


def _atlases(path, atlas):
    """The texture files, in their order. Exporters split large ones and number them."""
    if atlas:
        return [Path(p) for p in ([atlas] if isinstance(atlas, str) else atlas)]
    stem = path.stem.removesuffix("_ske").removesuffix(".ske")
    for name in (stem + "_tex", stem + ".tex", "texture"):
        if (path.parent / f"{name}.json").is_file():
            return [path.parent / f"{name}.json"]
        pages: list[Path] = []
        while (page := path.parent / f"{name}_{len(pages)}.json").is_file():
            pages.append(page)
        if pages:
            return pages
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


def _deform(display, track, time, end, wrap):
    frames = (track or {}).get("frame")
    if not frames:
        return display
    key, next_key, ratio = _segment(frames, time, end, wrap)
    points = list(display["vertices"])
    for current, weight in ((key, 1 - ratio), (next_key, ratio)):
        for k, offset in enumerate(current.get("vertices") or [], current.get("offset", 0)):
            if 0 <= k < len(points):
                points[k] += offset * weight
    return dict(display, vertices=points)


def _ik(bones, definitions, constraints):
    """Solve one- and two-link planar chains in world coordinates."""

    def turn(name, angle):
        """Rotate a bone about its origin. What is attached to it follows."""
        c, s = math.cos(angle), math.sin(angle)

        def move(key, x, y):
            """Put a bone, rotated, at a new origin."""
            pose = bones[key]
            bones[key] = *_product((c, s, -s, c, 0, 0), pose)[:4], x, y
            for child in children(key):
                place = old = bones[child][4:]
                if definitions[child].get("inheritTranslation", True):
                    dx, dy = old[0] - pose[4], old[1] - pose[5]
                    place = x + c * dx - s * dy, y + s * dx + c * dy
                if definitions[child].get("inheritRotation", True):
                    move(child, *place)
                else:
                    shift(child, place[0] - old[0], place[1] - old[1])

        move(name, *bones[name][4:])

    def shift(name, dx, dy):
        pose = bones[name]
        bones[name] = *pose[:4], pose[4] + dx, pose[5] + dy
        for child in children(name):
            if definitions[child].get("inheritTranslation", True):
                shift(child, dx, dy)

    def children(name):
        return [child for child, data in definitions.items() if data.get("parent") == name]

    for constraint in constraints:
        end = constraint.get("bone")
        if end not in bones or constraint.get("target") not in bones:
            continue
        target = bones[constraint["target"]][4:]
        weight = max(0, min(1, _number(constraint, "weight", 1)))
        parent = definitions[end].get("parent")
        if parent and _number(constraint, "chain") > 0:
            x, y = bones[parent][4:]
            dx, dy = bones[end][4] - x, bones[end][5] - y
            a = math.hypot(dx, dy)
            b = definitions[end].get("length", 0) * math.hypot(*bones[end][:2])
            length = math.dist((x, y), target)
            if a * length > 1e-7:
                offset = math.acos(
                    max(-1.0, min(1.0, (length * length + a * a - b * b) / (2 * length * a)))
                )
                # A mirrored armature bends the other way.
                outer = bones.get(definitions[parent].get("parent"), IDENTITY)
                mirrored = outer[0] * outer[3] - outer[1] * outer[2] < 0
                if constraint.get("bendPositive", True) != mirrored:
                    offset = -offset
                heading = math.atan2(target[1] - y, target[0] - x)
                turn(
                    parent,
                    math.remainder(heading + offset - math.atan2(dy, dx), math.tau) * weight,
                )
        x, y = bones[end][4:]
        angle = math.atan2(target[1] - y, target[0] - x) - math.atan2(bones[end][1], bones[end][0])
        turn(end, math.remainder(angle, math.tau) * weight)


_BLENDS = {
    "add": ImageChops.add,
    "darken": ImageChops.darker,
    "difference": ImageChops.difference,
    "hardlight": ImageChops.hard_light,
    "lighten": ImageChops.lighter,
    "multiply": ImageChops.multiply,
    "overlay": ImageChops.overlay,
    "screen": ImageChops.screen,
}
_BLEND_NUMBERS = {
    1: "add",
    3: "darken",
    4: "difference",
    6: "hardlight",
    9: "lighten",
    10: "multiply",
    11: "overlay",
    12: "screen",
}
_DISPLAYS = ("image", "armature", "mesh", "boundingbox", "path")
_COLORS = {"rM": 100, "gM": 100, "bM": 100, "aM": 100, "rO": 0, "gO": 0, "bO": 0, "aO": 0}


def _action(entry):
    """The animation that an armature or a display starts, if it names one."""
    for action in entry if isinstance(entry, list) else []:
        if isinstance(action, dict) and action.get("gotoAndPlay"):
            return action["gotoAndPlay"]
    return None


def _share_meshes(skins):
    """Give the meshes that refer to another mesh the geometry of that mesh."""
    for slots in skins.values():
        for slot, displays in slots.items():
            for index, display in enumerate(displays):
                if not display or not display.get("share"):
                    continue
                name, skin = display["share"], display.get("skin") or "default"
                sources = skins.get(skin, {})
                for owner in dict.fromkeys((display.get("slot") or slot, *sources)):
                    found = (d for d in sources.get(owner, []) if d and d.get("name") == name)
                    if source := next((d for d in found if "triangles" in d), None):
                        break
                else:
                    raise ValueError(f"DragonBones mesh {name!r} is missing from skin {skin!r}")
                keys = ("vertices", "uvs", "triangles", "weights", "slotPose", "bonePose")
                shape = {key: source[key] for key in keys if key in source}
                if display.get("inheritDeform", True):
                    shape["deform"] = skin, owner, name
                displays[index] = {**display, **shape}


class DragonSource:
    parents: tuple[str, ...] = ()

    def __init__(self, src, atlas, armature, animation, skin, canvas_size):
        path = Path(src)
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        arms = {a["name"]: a for a in data.get("armature", [])}
        if not arms:
            raise ValueError("The file contains no DragonBones armature")
        if armature and armature not in arms:
            raise unknown("DragonBones armature", armature, arms)
        self.arms = arms
        self.default_rate = data.get("frameRate", 24)
        self._load(armature or next(iter(arms)))
        self.skin: str = skin or self.default_skin
        if self.skin not in self.skins:
            raise unknown("skin", self.skin, self.skins)
        self.sheets: list[Image.Image] = []
        self.regions: dict[str, tuple[Image.Image, float, dict]] = {}
        for spec in _atlases(path, atlas):
            meta = json.loads(spec.read_text(encoding="utf-8-sig"))
            with Image.open(spec.parent / meta["imagePath"]) as im:
                sheet = im.convert("RGBA")
            self.sheets.append(sheet)
            scale = 1 / (_number(meta, "scale", 1) or 1)
            for region in meta["SubTexture"]:
                self.regions.setdefault(region["name"], (sheet, scale, region))
        bounds = self.arm.get("aabb", {})
        w, h = canvas_size or (
            bounds.get("width") or self.sheets[0].width,
            bounds.get("height") or self.sheets[0].height,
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
            "slots": [s["name"] for s in self.arm.get("slot", [])],
        }
        self.select(animation)
        self.region = lru_cache(maxsize=128)(self._crop)

    def _load(self, name):
        arm = self.arm = self.arms[name]
        self.fps = rate(_number(arm, "frameRate", 0) or self.default_rate)
        self.tracks = {a["name"]: a for a in arm.get("animation", [])}
        self.skins = {
            skin.get("name", "default") or "default": {
                slot["name"]: list(slot.get("display", [])) for slot in skin.get("slot", [])
            }
            for skin in arm.get("skin", [])
        } or {"default": {}}
        _share_meshes(self.skins)
        self.default_skin: str = "default" if "default" in self.skins else next(iter(self.skins))
        self.skin = self.default_skin
        self.bones = {bone["name"]: bone for bone in arm.get("bone", [])}
        self.hidden = set()
        self.children = {}

    def _child(self, display):
        """The armature that a display shows in place of an image."""
        name = display.get("path") or display["name"]
        key = name, _action(display.get("actions"))
        if key not in self.children:
            if name not in self.arms:
                raise ValueError(f"Missing DragonBones armature: {name!r}")
            child = copy.copy(self)
            child.parents = (*self.parents, self.arm["name"])
            if name in child.parents:
                raise ValueError(f"DragonBones armature {name!r} contains itself")
            child.info = {}
            child._load(name)
            child.select(key[1] if key[1] in child.tracks else None)
            self.children[key] = child
        return self.children[key]

    def _crop(self, name):
        """The picture of a region and the factor to its original size."""
        if name not in self.regions:
            raise ValueError(f"The DragonBones texture has no region {name!r}")
        sheet, scale, spec = self.regions[name]
        x, y, w, h = (_number(spec, key) for key in ("x", "y", "width", "height"))
        if min(x, y) < 0 or min(w, h) <= 0 or x + w > sheet.width or y + h > sheet.height:
            raise ValueError(f"DragonBones region {name!r} is outside its texture")
        pixels = sheet.crop((x, y, x + w, y + h))
        if spec.get("rotated"):
            pixels = pixels.transpose(Image.Transpose.ROTATE_90)
        if "frameWidth" in spec:
            if not 0 < spec["frameWidth"] * spec["frameHeight"] <= 16777216:
                raise ValueError("Invalid DragonBones frame size")
            canvas = Image.new("RGBA", (spec["frameWidth"], spec["frameHeight"]))
            canvas.paste(pixels, (-spec.get("frameX", 0), -spec.get("frameY", 0)))
            return canvas, scale
        return pixels, scale

    def select(self, name):
        if name is None:
            name = _action(self.arm.get("defaultActions"))
            if name not in self.tracks:
                name = next(iter(self.tracks), None)
        if name is not None and name not in self.tracks:
            raise unknown("animation", name, self.tracks)
        self.name = name
        self.track = self.tracks.get(name, {})
        self.duration = max(1, self.track.get("duration", 1)) / self.fps
        self.info["duration"] = self.duration
        self.bone_tracks = {x["name"]: x for x in self.track.get("bone", [])}
        self.slot_tracks = {x["name"]: x for x in self.track.get("slot", [])}
        self.deforms = {
            (d.get("skin") or "default", d["slot"], d["name"]): d for d in self.track.get("ffd", [])
        }
        self.ik_tracks = {k["name"]: k for k in self.track.get("ik", [])}

    def command(self, name, *args):
        if name == "skin":
            if args[0] not in self.skins:
                raise unknown("skin", args[0], self.skins)
            self.skin = args[0]
        elif name == "slot":
            key, visible = args
            if key not in self.info["slots"]:
                raise unknown("slot", key, self.info["slots"])
            if visible:
                self.hidden.discard(key)
            else:
                self.hidden.add(key)
        else:
            raise ValueError(f"Unknown command {name}")

    def pose(self, seconds):
        target = Image.new("RGBA", self.size)
        wrap = seconds < self.duration and getattr(self, "loop", True)
        self._draw(target, self.projection, seconds, wrap)
        frame = int(seconds * self.fps)
        return target, {"animation": self.name, "skin": self.skin, "frame": frame}

    def _skeleton(self, frame, end, wrap):
        """World transforms and opacities of the bones."""
        bones: dict[str, tuple[float, ...]] = {}
        alphas = {}
        flipped = {}
        active = set()

        def world(name):
            if name in bones:
                return
            if name in active:
                raise ValueError("Circular DragonBones bone parent")
            active.add(name)
            item = self.bones[name]
            parts = _animate(item, self.bone_tracks.get(name), frame, end, wrap)
            flipped[name] = parts["scX"] < 0
            alphas[name] = _number(item, "alpha", 1)
            if parent := item.get("parent"):
                world(parent)
                bones[name] = _attach(bones[parent], flipped[parent], parts, item)
                alphas[name] *= alphas[parent]
            else:
                bones[name] = _matrix(parts)
            active.remove(name)

        for name in self.bones:
            world(name)
        constraints = []
        for constraint in self.arm.get("ik", []):
            if frames := self.ik_tracks.get(constraint.get("name"), {}).get("frame"):
                weight = _sample(frames, frame, {"weight": 1}, end, wrap)
                current = _segment(frames, frame, end, wrap)[0]
                bend = current.get("bendPositive", True)
                constraint = {**constraint, **weight, "bendPositive": bend}
            constraints.append(constraint)
        _ik(bones, self.bones, constraints)
        return bones, alphas

    def _display(self, slot, track, frame):
        """The display that a slot shows, and the skin that it comes from."""
        index, cursor = _number(slot, "displayIndex"), 0
        for key in track.get("displayFrame", track.get("frame", [])):
            if frame < cursor:
                break
            index = _number(key, "value" if "value" in key else "displayIndex")
            cursor += max(1, _number(key, "duration", 1))
        # A skin may leave out what it has in common with the default one.
        skin = self.skin if slot["name"] in self.skins[self.skin] else self.default_skin
        displays = self.skins[skin].get(slot["name"], [])
        return (displays[index] if 0 <= index < len(displays) else None), skin

    def _draw(self, target, projection, seconds, wrap):
        frame = seconds * self.fps
        end = max(1, _number(self.track, "duration", 1))
        bones, alphas = self._skeleton(frame, end, wrap)
        keys = (self.track.get("zOrder") or {}).get("frame", [])
        for slot in _ordered(self.arm.get("slot", []), keys, frame):
            name = slot["name"]
            if name in self.hidden:
                continue
            track = self.slot_tracks.get(name, {})
            display, skin = self._display(slot, track, frame)
            kind = (display or {}).get("type") or 0
            kind = kind.lower() if isinstance(kind, str) else _DISPLAYS[kind]
            if not display or kind in ("boundingbox", "path"):
                continue
            transform = _product(bones[slot["parent"]], _transform(display.get("transform", {})))
            if kind == "armature":
                child = self._child(display)
                # A child repeats on its own unless its animation has a number of plays.
                endless = _number(child.track, "playTimes", 1) == 0
                time = seconds % child.duration if endless else min(seconds, child.duration)
                child._draw(target, _product(projection, transform), time, endless)
                continue
            part, scale = self.region(display.get("path") or display["name"])
            color = slot.get("color") or {}
            frames = track.get("colorFrame", track.get("frame"))
            if frames:
                color = _sample(
                    frames,
                    frame,
                    _COLORS,
                    end,
                    wrap,
                    lambda key: key.get("value" if "value" in key else "color") or {},
                )
            color = {key: _number(color, key, base) for key, base in _COLORS.items()}
            color["aM"] *= _number(slot, "alpha", 1) * alphas[slot["parent"]]
            if color != _COLORS:
                part = Image.merge(
                    "RGBA",
                    [
                        _tint(channel, color[k + "M"], color[k + "O"])
                        for k, channel in zip("rgba", part.split(), strict=True)
                    ],
                )
            mode = slot.get("blendMode")
            blend = _BLENDS.get(mode if isinstance(mode, str) else _BLEND_NUMBERS.get(mode, ""))
            layer = Image.new("RGBA", target.size) if blend else target
            if "triangles" in display:
                deform = self.deforms.get((skin, name, display["name"]))
                if not deform and display.get("deform"):
                    deform = self.deforms.get(display["deform"])
                display = _deform(display, deform, frame, end, wrap)
                _mesh(layer, part, display, bones, list(self.bones), transform, projection)
            else:
                # Without a pivot it is the center. Coordinates left out of one are zero.
                pivot = display.get("pivot", {"x": 0.5, "y": 0.5})
                offset = (
                    scale,
                    0,
                    0,
                    scale,
                    -_number(pivot, "x") * part.width * scale,
                    -_number(pivot, "y") * part.height * scale,
                )
                _blit(layer, part, _product(projection, _product(transform, offset)))
            if blend:
                composite(target, layer, blend)

    def close(self):
        self.region.cache_clear()
        for sheet in self.sheets:
            sheet.close()


class DragonBones(RasterView):
    """DragonBones JSON armature. atlas accepts one texture JSON or a list of them."""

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
                "atlas": [str(local_path(p).resolve()) for p in atlas]
                if isinstance(atlas, (list, tuple))
                else str(local_path(atlas).resolve())
                if atlas
                else None,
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
