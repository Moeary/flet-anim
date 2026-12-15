"""Lottie JSON, gzip stickers and dotLottie containers. No browser or Flet add-on."""

import base64
import gzip
import io
import json
import math
import mimetypes
import posixpath
import zipfile
from pathlib import Path, PurePosixPath

from PIL import Image, ImageOps

from .core import AnimationView
from .core._names import unknown
from .core.raster import Timeline, rate

_LIMIT = 32 * 1024 * 1024
_PIXELS = 16_777_216


def _asset_path(asset, names):
    image = asset.get("p")
    if not isinstance(image, str) or not image:
        raise ValueError("Invalid dotLottie asset name")
    folder = asset.get("u") or ""
    if not isinstance(folder, str):
        raise ValueError("Invalid dotLottie asset directory")
    folder = folder.lstrip("/")  # The official tool writes "/images/".
    for name in (posixpath.join(folder, image), image):
        if name.startswith("/") or "\\" in name or ":" in name:
            raise ValueError("dotLottie image references must be local archive paths")
        # Both v1 (images/) and v2 (i/) may use paths relative to an
        # animation or to the archive root. Keep subdirectories intact.
        name = posixpath.normpath(name.removeprefix("../"))
        if name == ".." or name.startswith("../"):
            raise ValueError("Invalid relative dotLottie image path")
        for candidate in (name, "i/" + name, "images/" + name):
            if candidate.startswith(("i/", "images/")) and candidate in names:
                return candidate
    raise ValueError(f"Missing dotLottie asset: {image}")


def _archive(z, animation):
    names = z.namelist()
    members = set(names)
    if len(names) != len(members):
        raise ValueError("Duplicate path in dotLottie archive")
    remaining = _LIMIT

    def fetch(name):
        nonlocal remaining
        size = z.getinfo(name).file_size
        if size > remaining:
            raise ValueError("dotLottie selected files exceed 32 MiB")
        remaining -= size
        return z.read(name)

    ids = {}
    for name in names:
        if name.endswith(".json") and name.startswith(("a/", "animations/")):
            key = PurePosixPath(name).stem
            if key in ids:
                raise ValueError(f"Duplicate dotLottie animation ID: {key}")
            ids[key] = name
    if not ids:
        raise ValueError("No animation in dotLottie archive")
    active = animation
    if active is None and "manifest.json" in members:
        manifest = json.loads(fetch("manifest.json"))
        if not isinstance(manifest, dict):
            raise ValueError("Invalid dotLottie manifest")
        initial = manifest.get("initial") or {}
        if not isinstance(initial, dict):
            raise ValueError("Invalid dotLottie initial selection")
        active = initial.get("animation") or manifest.get("activeAnimationId")
        if not active and (entries := manifest.get("animations")):
            if not isinstance(entries, list) or not isinstance(entries[0], dict):
                raise ValueError("Invalid dotLottie animation list")
            active = entries[0].get("id")
    if active is None:
        active = next(iter(ids))
    if not isinstance(active, str) or active not in ids:
        raise unknown("dotLottie animation", active, ids)
    data = json.loads(fetch(ids[active]))
    if not isinstance(data, dict):
        raise ValueError("Invalid dotLottie animation")
    for asset in data.get("assets", []):
        if not isinstance(asset, dict):
            raise ValueError("Invalid dotLottie asset")
        if "p" not in asset or str(asset["p"]).startswith("data:"):
            continue
        candidate = _asset_path(asset, members)
        _embed(asset, fetch(candidate), candidate)
    return data


def _embed(asset, content, name):
    mime = mimetypes.guess_type(name)[0] or "image/png"
    encoded = base64.b64encode(content).decode("ascii")
    asset.update(p=f"data:{mime};base64,{encoded}", u="", e=1)


def _objects(value):
    """Every object of a document, without the depth limit of a recursive search."""
    waiting = [value]
    while waiting:
        item = waiting.pop()
        if isinstance(item, dict):
            yield item
            waiting.extend(item.values())
        elif isinstance(item, list):
            waiting.extend(item)


def _items(value):
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def _layers(doc):
    for owner in (doc, *_items(doc.get("assets"))):
        yield from _items(owner.get("layers"))


def _images(doc):
    """Image assets that a layer shows."""
    used = {str(layer.get("refId")) for layer in _layers(doc) if layer.get("ty") == 2}
    for asset in _items(doc.get("assets")):
        if isinstance(asset.get("p"), str) and str(asset.get("id")) in used:
            yield asset


def _load_images(doc, base):
    """rlottie reads no image files, so put them into the document."""
    remaining = _LIMIT
    for asset in _images(doc):
        name = asset["p"]
        if name.startswith("data:"):
            continue
        folder = asset.get("u") if isinstance(asset.get("u"), str) else ""
        whole = folder + name
        if "://" in whole or whole.startswith("//"):
            raise ValueError(f"Lottie images cannot come from the web, save them first: {whole}")
        places = [text.replace("\\", "/").lstrip("/") for text in (whole, name)]
        path = next((base / p for p in places if ":" not in p and (base / p).is_file()), None)
        if path is None:
            raise ValueError(f"Missing Lottie image: {places[0]}")
        remaining -= path.stat().st_size
        if remaining < 0:
            raise ValueError("Lottie images exceed 32 MiB")
        _embed(asset, path.read_bytes(), path.name)


def _convert_images(doc):
    """rlottie draws only PNG and JPEG, and those only in their own size."""
    skipped = False
    for asset in _images(doc):
        try:
            content = base64.b64decode(asset["p"].partition(",")[2])
            with Image.open(io.BytesIO(content)) as image:
                size = image.size
                if all(_number(asset.get(key)) and asset[key] > 0 for key in "wh"):
                    size = max(1, round(asset["w"])), max(1, round(asset["h"]))
                if max(math.prod(image.size), math.prod(size)) > _PIXELS:
                    raise ValueError("Lottie image is too large")
                image.load()
                if image.format in ("PNG", "JPEG") and image.size == size:
                    continue
                output = io.BytesIO()
                ImageOps.fit(image.convert("RGBA"), size).save(output, "PNG")
        except OSError:
            skipped = True
            continue
        _embed(asset, output.getvalue(), "image.png")
    return skipped


def _number(value):
    return type(value) in (int, float) and math.isfinite(value)


def _shown(value):
    """Whether a property is animated or other than zero."""
    return isinstance(value, dict) and (value.get("a") == 1 or value.get("k") not in (0, [0], None))


_SHAPES = {"pb": "pucker and bloat", "zz": "zig zag", "op": "offset paths", "tw": "twist"}


def _unsupported(doc):
    """What the document contains and rlottie leaves out without an error."""
    found = set()
    for layer in _layers(doc):
        if layer.get("hd"):
            continue
        if layer.get("ty") == 5:
            found.add("text")
        if layer.get("bm"):
            found.add("blend modes")
        if any(style.get("hd") is not True for style in _items(layer.get("sy"))):
            found.add("layer styles")
        # Lower numbers are controls, which only expressions read.
        effects = (e for e in _items(layer.get("ef")) if e.get("en", 1))
        if any(_number(e.get("ty")) and e["ty"] >= 20 for e in effects):
            found.add("effects")
    for item in _objects(doc):
        if isinstance(item.get("x"), str) and "k" in item:
            found.add("expressions")
        if _shown(item.get("sk")):
            found.add("skew")
        kind = item.get("ty")
        if item.get("hd") or not isinstance(kind, str):
            continue
        if kind in _SHAPES:
            found.add(_SHAPES[kind])
        elif kind == "mm" and item.get("mm", 1) != 1:
            found.add("merge paths")
    return found


# rlottie decides by these fields how it reads the ones after them.
_FIRST = ("ty", "ddd", "s")


def _sort(doc):
    """JSON objects have no order, but rlottie draws something else or crashes without one."""
    for layer in _layers(doc):
        layer.setdefault("ddd", 0)
    for item in _objects(doc):
        first = [(key, item.pop(key)) for key in _FIRST if key in item]
        if first:
            rest = list(item.items())
            item.clear()
            item.update(first)
            item.update(rest)


def _document(path, animation):
    suffix = path.suffix.lower()
    if suffix == ".lottie":
        with zipfile.ZipFile(path) as z:
            return _archive(z, animation)
    if suffix == ".tgs":
        with gzip.open(path) as f:
            content = f.read(_LIMIT + 1)
    else:
        with path.open("rb") as f:
            content = f.read(_LIMIT + 1)
    if len(content) > _LIMIT:
        raise ValueError("Lottie JSON exceeds 32 MiB")
    try:
        return json.loads(content)
    except ValueError:
        raise ValueError("The file does not contain Lottie JSON") from None


class LottieSource(Timeline):
    def __init__(self, src, animation, render_size):
        from rlottie_python import LottieAnimation

        path = Path(src)
        doc = _document(path, animation)
        if not isinstance(doc, dict) or not _items(doc.get("layers")):
            raise ValueError("Expected a Lottie timeline with visible layers")
        begin, end = doc.get("ip", 0), doc.get("op", 0)
        if not _number(begin) or not _number(end) or not 0 < end - begin <= 100000:
            raise ValueError("Expected a Lottie timeline with visible layers")
        if path.suffix.lower() != ".lottie":
            _load_images(doc, path.parent)
        unsupported = _unsupported(doc)
        if _convert_images(doc):
            unsupported.add("some images")
        markers = _items(doc.pop("markers", None))  # rlottie rejects the file over a broken one.
        _sort(doc)
        self.movie = LottieAnimation.from_data(
            json.dumps(doc, ensure_ascii=False), resource_path=str(path.parent)
        )
        if not self.movie.animation_p:
            raise ValueError("rlottie could not decode the document")
        w, h = self.movie.lottie_animation_get_size()
        if min(w, h) <= 0:
            raise ValueError("Invalid Lottie size")
        ratio = min(render_size[0] / w, render_size[1] / h)
        self.size: tuple[int, int] = max(1, round(w * ratio)), max(1, round(h * ratio))
        # Bodymovin's out-point is exclusive. rlottie may include a final sample.
        count = min(self.movie.lottie_animation_get_totalframe(), math.ceil(end - begin))
        if not 1 <= count <= 100000:
            raise ValueError("Invalid Lottie frame count")
        fps = rate(self.movie.lottie_animation_get_framerate())
        tags = {}
        for marker in markers:
            name, at, length = marker.get("cm"), marker.get("tm", 0), marker.get("dr", 0)
            if not isinstance(name, str) or not name or not _number(at) or not _number(length):
                continue
            start = max(0, int(at - begin))
            stop = min(count, start + int(length))
            if stop > start:
                tags[name] = range(start, stop)
        super().__init__([1 / fps] * count, tags)
        self.info.update(
            format="Lottie", frame_rate=fps, size=(w, h), unsupported=sorted(unsupported)
        )

    def image(self, index):
        w, h = self.size
        data = self.movie.lottie_animation_render(frame_num=index, width=w, height=h)
        return Image.frombytes("RGBa", self.size, data, "raw", "BGRa")

    def close(self):
        self.movie.lottie_animation_destroy()


class Lottie(AnimationView):
    """Lottie vector control. Use animation= for the ID inside a .lottie archive."""

    def __init__(self, src, *, animation=None, loop=True, **kwargs):
        super().__init__(
            "flet_anim.lottie",
            src,
            options={"animation": animation, "loop": loop, "filtering": "linear"},
            **kwargs,
        )

    def seek(self, seconds: float) -> None:
        if not 0 <= seconds < float("inf"):
            raise ValueError("Invalid time")
        self._send("seek", seconds)

    def set_animation(self, name: str | None, *, loop: bool = True) -> None:
        """Select a Lottie marker by name or None to play the whole file."""
        self._send("animation", name, loop)
