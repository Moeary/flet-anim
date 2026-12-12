"""Run the bundled example in Flet desktop and check the actual output pixels."""

import asyncio
import io
import os
import sys
import time
import traceback
from pathlib import Path

import flet as ft
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from examples.studio import SAMPLE, Studio  # noqa: E402

success = False


async def wait_for(studio, check):
    async with asyncio.timeout(20):
        while not check():
            if studio.error_box.visible:
                raise RuntimeError(studio.error.value)
            await asyncio.sleep(0.03)


async def main(page):
    global success
    page.window.skip_task_bar = True
    page.window.opacity = 0
    page.window.visible = False
    page.window.left = -11000
    page.window.top = -11000
    try:
        studio = Studio(page)
        screenshot = ft.Screenshot(content=studio.root, expand=True)
        page.add(screenshot)
        await asyncio.sleep(0.3)
        page.window.visible = True
        page.update()
        studio.load(SAMPLE)
        model = studio.current
        await wait_for(studio, lambda: model.frames_rendered >= 12)
        initial = model.frames_rendered
        start = time.monotonic()
        await asyncio.sleep(2.5)
        fps = (model.frames_rendered - initial) / (time.monotonic() - start)
        print(f"Client acknowledged {fps:.1f} FPS at 518x518", flush=True)
        if fps <= 0:
            raise RuntimeError("Playback stalled")
        await asyncio.sleep(0.2)
        studio.toggle(None)
        page.update()
        model.seek(0.5)
        await wait_for(studio, lambda: 0.49 < model.state["time"] < 0.51)
        await asyncio.sleep(0.35)
        first = await screenshot.capture(pixel_ratio=1)
        frame = Image.open(io.BytesIO(first)).convert("RGB")
        print("Captured", frame.size, flush=True)
        if os.environ.get("STUDIO_SHOT"):
            Path(os.environ["STUDIO_SHOT"]).write_bytes(first)
        studio.appearance.value = "peach"
        model.set_skin("peach")
        await wait_for(studio, lambda: model.state["skin"] == "peach")
        await asyncio.sleep(0.25)
        second = Image.open(io.BytesIO(await screenshot.capture(pixel_ratio=1))).convert("RGB")
        import numpy as np

        diff = np.abs(np.asarray(second, dtype=np.int16) - np.asarray(frame, dtype=np.int16))
        assert (diff.max(axis=2) > 60).sum() > 5000
        if os.environ.get("LIVE2D_MODEL"):
            studio.load(Path(os.environ["LIVE2D_MODEL"]))
            await wait_for(studio, lambda: studio.current.frames_rendered >= 6)
            studio.load(SAMPLE)
            await wait_for(studio, lambda: studio.current.frames_rendered >= 6)
        # Exercise restoring the example while another Spine instance is mounted.
        old = studio.current
        studio.load(SAMPLE)
        await wait_for(studio, lambda: studio.current.frames_rendered >= 5)
        assert old.renderer_pid is None
        page.controls.clear()
        page.update()
        await asyncio.sleep(0.5)
        success = True
    except Exception:
        traceback.print_exc()
    finally:
        await page.window.destroy()


if __name__ == "__main__":
    ft.run(main, view=ft.AppView.FLET_APP_HIDDEN)
    sys.exit(0 if success else 1)
