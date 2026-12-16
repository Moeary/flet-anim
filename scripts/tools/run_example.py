"""In a disposable consumer environment, mount the actual README main function."""

import asyncio
import runpy
import sys
import time
import traceback
from importlib.util import find_spec
from pathlib import Path
from types import SimpleNamespace

import flet as ft

import flet_anim as anim

passed = False


async def exercise_controls(page, kind):
    _, view, timeline, choices, editor, status, button, dock = page.controls
    motions, skins = choices.controls
    assert isinstance(dock, anim.PetController)
    assert isinstance(timeline, anim.AnimationTimeline)
    assert isinstance(motions, anim.MotionPlayer) and isinstance(skins, anim.SkinSelector)
    await show_window(page)
    async with asyncio.timeout(45):
        while button.disabled or view.frames_rendered < 2:
            if view.last_error:
                raise RuntimeError(status.value)
            await asyncio.sleep(0.05)
    assert (await view.capture()).getbbox()
    if kind == "companion-base":
        assert isinstance(view, anim.Aseprite) and view.renderer_pid is None
    elif kind == "companion-live":
        assert isinstance(view, anim.Live2D) and isinstance(editor, anim.ParameterEditor)
        assert editor.parameters and not timeline.visible
    else:
        assert isinstance(view, anim.Spine)
        assert "wave" in motions.choices and "peach" in skins.choices
        skins.select("peach")
        motions.select("idle")
        await view.flush()
        assert view.state["skin"] == "peach" and timeline.visible
        view.pause()
        timeline.seek(0.5)
        await view.flush()
        assert abs(view.progress - 0.5) < 0.001
        view.resume()
    try:
        await button.on_click(None)
        assert dock.current and dock.current.player is not view
        pet = dock.current
        assert pet.visible and pet.player.frames_rendered
        await dock.toggle_visibility()
        assert not pet.visible
        await button.on_click(None)
        assert pet.visible and dock.current is pet and len(dock.manager) == 1
        await dock.dismiss()
        assert not dock.visible and not dock.manager and pet.closed
    finally:
        await dock.manager.close()
    page.controls.clear()
    page.update()
    await view.wait_closed()
    print("Standalone controls OK", kind, flush=True)


async def show_window(page, *, settle=0.75, steady=0.5, timeout=10):
    """Show a window that started hidden and make sure that it stays shown.

    For every native event the client collects its window state in several steps and
    applies it to the control. If that overlaps with showing the window, the stale
    state hides it again, and macOS may then quit the client with status 0. Apply
    any new position first and let its events pass.
    """
    page.update()
    await asyncio.sleep(settle)
    async with asyncio.timeout(timeout):
        shown = None
        while shown is None or time.monotonic() - shown < steady:
            if shown is None or page.window.visible is not True:
                page.window.visible = True
                page.update()
                shown = time.monotonic()
            await asyncio.sleep(0.02)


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
        if kind.startswith("companion-"):
            demo["main"](page, Path(sys.argv[3]) if len(sys.argv) > 3 else None)
            await exercise_controls(page, kind)
            passed = True
            return
        if kind == "minimal":
            await demo["show"](page, anim.sample())
        else:
            demo["main"](page)
        if kind == "inspector":
            view, panel = page.controls[0].controls
        else:
            view, first, second = page.controls
        await show_window(page)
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
        if kind in ("pypi", "minimal"):
            assert view.actions.pairs() == ((0, "idle"), (1, "wave"))
            if kind == "pypi":
                assert isinstance(first, anim.MotionPlayer)
                first.select(1)
            else:
                assert isinstance(first, ft.Dropdown) and not first.disabled
                assert [o.key for o in first.options] == ["0", "1"]
                first.value = "1"
                first.on_select(SimpleNamespace(control=first))
            assert (await view.flush()).state["animation"] == "wave"
            print("Action selector OK", path.name, flush=True)
            passed = True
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
        if kind == "gif":
            first.on_click(None)
            await view.flush()
            assert isinstance(view, anim.Gif) and view.paused and view.renderer_pid is None
            assert not any(find_spec(m) for m in ("glfw", "numpy", "flet_rive", "OpenGL"))
            second.on_click(None)
            await view.flush()
            assert not view.paused
        else:
            assert isinstance(view, anim.Spine)
            assert isinstance(first, anim.MotionPlayer) and isinstance(second, anim.SkinSelector)
            first.select(1)
            assert (await view.flush()).state["animation"] == "wave"
            second.select(view.skins[1])
            assert (await view.flush()).state["skin"] == "peach"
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
    anim.run_desktop(main, view=ft.AppView.FLET_APP_HIDDEN)
    sys.exit(0 if passed else 1)
