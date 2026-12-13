"""In a disposable consumer environment, mount the actual README main function."""

import asyncio
import runpy
import sys
import traceback
from importlib.util import find_spec
from pathlib import Path

import flet as ft

import flet_anim as anim

passed = False


async def main(page: ft.Page):
    global passed
    path, kind = Path(sys.argv[1]), sys.argv[2]
    page.window.visible = False
    page.window.skip_task_bar = True
    page.window.opacity = 0
    page.window.left = page.window.top = -11000
    page.update()
    try:
        assert Path(anim.__file__).resolve().is_relative_to(Path(sys.prefix).resolve())
        demo = runpy.run_path(str(path))
        demo["main"](page)
        view, first, second = page.controls
        page.window.visible = True
        page.update()
        async with asyncio.timeout(45):
            while view.frames_rendered < 2:
                if view.last_error:
                    raise RuntimeError(view.last_error)
                await asyncio.sleep(0.03)
        assert (await view.capture()).getbbox()
        first.on_click(None)
        pose = await view.flush()
        if kind == "gif":
            assert isinstance(view, anim.Gif) and view.paused and view.renderer_pid is None
            assert not any(find_spec(m) for m in ("glfw", "live2d", "numpy", "flet_rive", "OpenGL"))
        else:
            assert isinstance(view, anim.Spine) and pose.state["animation"] == "wave"
        second.on_click(None)
        pose = await view.flush()
        if kind == "gif":
            assert not view.paused
        else:
            assert pose.state["skin"] == "peach"
        assert view.last_error is None
        passed = True
        print("README desktop OK", path.name, flush=True)
    except Exception:
        traceback.print_exc()
    finally:
        page.controls.clear()
        page.update()
        await asyncio.sleep(0.4)
        await page.window.destroy()


if __name__ == "__main__":
    ft.run(main, view=ft.AppView.FLET_APP_HIDDEN)
    sys.exit(0 if passed else 1)
