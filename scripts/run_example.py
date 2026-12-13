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
        if kind == "inspector":
            view, panel = page.controls[0].controls
        else:
            view, first, second = page.controls
        page.window.visible = True
        page.update()
        async with asyncio.timeout(45):
            while view.frames_rendered < 2:
                if view.last_error:
                    raise RuntimeError(view.last_error)
                await asyncio.sleep(0.03)
        assert (await view.capture()).getbbox()
        if kind == "inspector":
            assert len(panel.rows) == 37
            panel.select_bone("arm0")
            assert (await view.flush()).state["selected_bone"] == "arm0"
            panel.search("arm0c")
            assert any(row.id == "slot-arm0c" for row in panel.rows)
            panel.select_layer("slot-body")
            assert (await view.flush()).state["highlight"] == "slot-body"
            await panel.refresh_pose()
            assert panel.selection.id == "slot-body"
            # Use a hit from the live model to move selection back to the body.
            panel.select_layer("slot-arm0")
            view._send("hit", 180, 125)
            await view.flush()
            async with asyncio.timeout(4):
                while not panel.selection or panel.selection.id != "slot-body":
                    await asyncio.sleep(0.02)
            assert view.last_error is None
            passed = True
            print("ModelInspector example OK", path.name, flush=True)
            return
        if kind == "pet":
            from flet_anim.pet import _active

            assert isinstance(view, anim.Spine)
            await first.on_click(None)
            try:
                assert len(_active) == 1
                pet = next(iter(_active))
                assert pet.player is not view and pet.player.renderer_pid != view.renderer_pid
                assert pet.visible and pet.player.frames_rendered >= 1
                await first.on_click(None)
                assert len(_active) == 1
            finally:
                await second.on_click(None)
            assert view.mounted and not _active and pet.closed
            passed = True
            print("Desktop pet example OK", path.name, flush=True)
            return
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
