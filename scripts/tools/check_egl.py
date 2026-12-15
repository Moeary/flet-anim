"""Exercise Linux service-side rendering without X11 or a Wayland connection."""

import asyncio
import multiprocessing as mp
import os
import sys
import tempfile
from pathlib import Path

from PIL import Image

import flet_anim as anim


async def main() -> None:
    timeout = float(os.environ.get("FLET_ANIM_TEST_TIMEOUT", 45))
    kinds = ["spine", *(["live2d"] if anim.available("live2d") else [])]
    report = await anim.probe(*kinds, timeout=timeout)
    for kind in kinds:
        status = report[kind]
        if status.get("context") != "egl" or status.get("status") not in {
            "rendered",
            "initialized",
        }:
            raise RuntimeError(f"{kind} offscreen probe failed: {status}")
        print(kind, status["context"], status["opengl"], flush=True)
    for key in ("LIVE2D_MODEL", "SPINE_MODEL"):
        if path := os.environ.get(key):
            atlas = os.getenv("SPINE_ATLAS") if key == "SPINE_MODEL" else None
            result = await anim.probe_model(path, atlas=atlas, timeout=timeout)
            assert result.ok and result.render and result.render.status == "rendered"
            print(key, "rendered", result.render.bounds, flush=True)
    with tempfile.TemporaryDirectory() as work:
        model = anim.Model.load(anim.sample())
        path = Path(work) / "preview.webp"
        await model.player(width=160, height=160).export(path, duration=0.7, fps=10)
        with Image.open(path) as image:
            assert image.n_frames >= 2 and image.getbbox()
            initial = image.convert("RGBA").tobytes()
            image.seek(image.n_frames - 1)
            assert initial != image.convert("RGBA").tobytes()
            print("Headless WebP export", image.n_frames, "frames", flush=True)
    assert not [child for child in mp.active_children() if child.name.startswith("FletAnim-")]


if __name__ == "__main__":
    if sys.platform != "linux":
        raise SystemExit("Run the EGL check on Linux")
    for name in (
        "DISPLAY",
        "WAYLAND_DISPLAY",
        "GDK_BACKEND",
        "EGL_PLATFORM",
        "PYGLFW_LIBRARY_VARIANT",
        "PYOPENGL_PLATFORM",
    ):
        os.environ.pop(name, None)
    asyncio.run(main())
