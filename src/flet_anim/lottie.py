"""Lottie JSON, gzip stickers and dotLottie containers. No browser or Flet add-on."""

import base64
import gzip
import json
import math
import mimetypes
import posixpath
import zipfile
from pathlib import Path, PurePosixPath

from PIL import Image

from .core import AnimationView
from .core._names import unknown
from .core.raster import Timeline, rate

_LIMIT = 32 * 1024 * 1024


def _asset_path(asset, names):
    image = asset.get("p")
    if not isinstance(image, str) or not image:
        raise ValueError("Invalid dotLottie asset name")
    folder = asset.get("u") or ""
    if not isinstance(folder, str):
        raise ValueError("Invalid dotLottie asset directory")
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
        encoded = base64.b64encode(fetch(candidate)).decode("ascii")
        mime = mimetypes.guess_type(candidate)[0] or "image/png"
        asset.update(p=f"data:{mime};base64,{encoded}", u="", e=1)
    return data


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
        if (
            not isinstance(doc, dict)
            or not doc.get("layers")
            or not (0 < doc.get("op", 0) - doc.get("ip", 0) <= 100000)
        ):
            raise ValueError("Expected a Lottie timeline with visible layers")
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
        count = min(
            self.movie.lottie_animation_get_totalframe(), math.ceil(doc["op"] - doc.get("ip", 0))
        )
        if not 1 <= count <= 100000:
            raise ValueError("Invalid Lottie frame count")
        fps = rate(self.movie.lottie_animation_get_framerate())
        tags = {}
        for marker in doc.get("markers", []):
            start = max(0, int(marker.get("tm", 0) - doc.get("ip", 0)))
            stop = min(count, start + int(marker.get("dr", 0)))
            if stop > start and marker.get("cm"):
                tags[marker["cm"]] = range(start, stop)
        super().__init__([1 / fps] * count, tags)
        self.info.update(format="Lottie", frame_rate=fps, size=(w, h))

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
