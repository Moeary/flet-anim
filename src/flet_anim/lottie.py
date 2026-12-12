"""Lottie JSON, gzip stickers and dotLottie containers. No browser or Flet add-on."""

import base64
import gzip
import json
import math
import mimetypes
import zipfile
from pathlib import Path, PurePosixPath

from PIL import Image

from .core import AnimationView
from .core.raster import Timeline, rate

_LIMIT = 32 * 1024 * 1024


def _document(path, animation):
    suffix = path.suffix.lower()
    if suffix == ".lottie":
        with zipfile.ZipFile(path) as z:

            def fetch(key):
                if z.getinfo(key).file_size > _LIMIT:
                    raise ValueError("dotLottie member too large")
                return z.read(key)

            names = [
                x
                for x in z.namelist()
                if x.endswith(".json") and x.startswith(("a/", "animations/"))
            ]
            if not names:
                raise ValueError("No animation in dotLottie archive")
            active = animation
            if active is None and "manifest.json" in z.namelist():
                manifest = json.loads(fetch("manifest.json"))
                active = (manifest.get("initial") or {}).get("animation") or manifest.get(
                    "activeAnimationId"
                )
            key = (
                names[0]
                if not active
                else next((n for n in names if PurePosixPath(n).stem == active), None)
            )
            if key is None:
                raise ValueError(f"Missing dotLottie animation: {active}")
            data = json.loads(fetch(key))
            for asset in data.get("assets", []):
                if "p" not in asset or asset["p"].startswith("data:"):
                    continue
                name = PurePosixPath(asset["p"]).name
                candidate = next(
                    (s for s in ("i/" + name, "images/" + name) if s in z.namelist()), None
                )
                if not candidate:
                    raise ValueError(f"Missing dotLottie asset: {name}")
                encoded = base64.b64encode(fetch(candidate)).decode("ascii")
                mime = mimetypes.guess_type(name)[0] or "image/png"
                asset.update(p=f"data:{mime};base64,{encoded}", u="", e=1)
            return data
    if suffix == ".tgs":
        with gzip.open(path) as f:
            content = f.read(_LIMIT + 1)
    else:
        with path.open("rb") as f:
            content = f.read(_LIMIT + 1)
    if len(content) > _LIMIT:
        raise ValueError("Lottie JSON exceeds 32 MiB")
    return json.loads(content)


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
        self.size = max(1, round(w * ratio)), max(1, round(h * ratio))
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

    def seek(self, seconds):
        if not 0 <= seconds < float("inf"):
            raise ValueError("Invalid time")
        self._send("seek", seconds)

    def set_animation(self, name, *, loop=True):
        """Select a Lottie marker by name or None to play the whole file."""
        self._send("animation", name, loop)
