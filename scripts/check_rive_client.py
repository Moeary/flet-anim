"""Render the local Orbit sample with exactly one of the two Python packages."""

import asyncio
import io
import sys
import traceback
from importlib.util import find_spec

import flet as ft
from PIL import Image, ImageChops

passed = False


async def main(page: ft.Page):
    global passed
    try:
        owner, src = sys.argv[1:]
        if owner == "official":
            assert find_spec("flet_anim") is None
            from flet_rive import Rive
        else:
            assert find_spec("flet_rive") is None
            from flet_anim import Rive
        page.window.visible = False
        page.window.skip_task_bar = True
        page.window.left = page.window.top = -11000
        page.window.opacity = 0
        page.update()
        control = Rive(src=src, width=320, height=240)
        image = ft.Screenshot(content=control)
        page.add(image)
        await asyncio.sleep(0.35)
        page.window.visible = True
        page.update()

        async def capture():
            raw = await image.capture(pixel_ratio=1)
            with Image.open(io.BytesIO(raw)) as shot:
                return shot.convert("RGB")

        await asyncio.sleep(1.2)
        async with asyncio.timeout(30):
            first = await capture()
            # Sample consecutive frames after the asset is loaded, so replacing
            # a loading placeholder once cannot satisfy the motion assertion.
            hits = 0
            while hits < 2:
                await asyncio.sleep(0.23)
                second = await capture()
                stats = ImageChops.difference(first, second).convert("L").histogram()
                hits = hits + 1 if sum(stats[16:]) >= 100 else 0
                first = second
        print(f"Independent {owner} Rive playback OK", flush=True)
        passed = True
    except Exception:
        traceback.print_exc()
    finally:
        await page.window.destroy()


if __name__ == "__main__":
    ft.run(main, view=ft.AppView.FLET_APP_HIDDEN)
    sys.exit(0 if passed else 1)
