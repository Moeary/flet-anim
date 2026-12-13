"""Exercise actual Flet desktop frame acknowledgments, transport and remounts."""

import asyncio
import multiprocessing as mp
import os
import sys
import time
import traceback

import flet as ft

from flet_anim import Live2D, Spine, sample

success = False


async def wait_for(check, model, timeout=None):
    timeout = timeout or float(os.getenv("FLET_ANIM_TEST_TIMEOUT", "25"))
    start = time.monotonic()
    while not check():
        if model.last_error:
            raise RuntimeError(model.last_error)
        if time.monotonic() - start > timeout:
            raise TimeoutError(f"frames={model.frames_rendered} pid={model.renderer_pid}")
        await asyncio.sleep(0.02)


async def main(page: ft.Page):
    global success
    page.title = "Flet model verification"
    page.window.skip_task_bar = True
    page.window.width = 800
    page.window.height = 550
    page.window.left = -12000
    page.window.top = -12000
    page.window.visible = False
    page.window.opacity = 0
    page.update()
    await asyncio.sleep(0.3)
    page.window.visible = True
    page.update()
    try:
        ready = []
        errors = []
        model = Spine(
            sample("spine"),
            width=320,
            height=360,
            fit=0.74,
            on_ready=lambda e: ready.append(e.data),
            on_error=lambda e: errors.append(e.data),
        )
        models = [model]
        if os.getenv("LIVE2D_MODEL"):
            models.append(Live2D(os.environ["LIVE2D_MODEL"], width=320, height=360))
        page.add(ft.Row(models))
        for control in models:
            await wait_for(lambda c=control: c.frames_rendered >= 4, control)
        assert ready and "idle" in ready[0]["animations"]
        print(
            "Rendered:",
            [(type(m).__name__, m.renderer_pid, m.frames_rendered) for m in models],
            flush=True,
        )
        for item in models:
            item.pause()
        await asyncio.gather(*(item.flush() for item in models))
        count = model.frames_rendered
        await asyncio.sleep(0.15)
        assert count == model.frames_rendered
        model.set_animation("wave")
        model.set_skin("peach")
        model.seek(0.3)
        pose = await model.flush()
        assert pose.state["skin"] == "peach"
        assert model.state["animation"] == "wave" and abs(model.state["time"] - 0.3) < 0.001
        for item in models:
            item.resume()
        await wait_for(lambda: model.frames_rendered >= count + 5, model)
        old_pid = model.renderer_pid
        page.controls.clear()
        page.update()
        await wait_for(lambda: all(m.renderer_pid is None for m in models), model)
        await asyncio.gather(*(m.wait_closed() for m in models))
        assert all(m.renderer_pid is None and not m.mounted for m in models)
        page.add(model)
        await wait_for(lambda: model.frames_rendered >= 4, model)
        assert model.renderer_pid != old_pid and len(ready) == 2
        print("Remount:", model.renderer_pid, flush=True)
        # Exercise failure isolation and reload without removing the Flet control.
        model.reload(sample("spine").with_name("no-such-skeleton.json"))
        await wait_for(lambda: bool(errors), model)
        assert "no-such-skeleton" in errors[-1]
        model.reload(sample("spine"))
        await wait_for(lambda: model.frames_rendered >= 4, model)
        assert model.last_error is None and len(ready) == 3
        print("Reload recovered", flush=True)
        # Bursts of file selections while previous workers are still starting.
        peak = 0
        for _ in range(8):
            model.reload()
            await asyncio.sleep(0.06)
            active = [p for p in mp.active_children() if p.name == "FletAnim-spine"]
            peak = max(peak, len(active))
        await wait_for(lambda: model.frames_rendered >= 3, model)
        assert peak <= 1, f"Overlapping Spine processes for one view: {peak}"
        print("Rapid reload peak", peak, flush=True)
        model.pause()
        model.seek(0.45)
        await model.flush()
        model.visible = False
        page.update()
        await asyncio.sleep(0.25)
        position = model.current_time
        model.visible = True
        page.update()
        await asyncio.sleep(0.3)
        assert model.current_time == position
        model.resume()
        await wait_for(lambda: model.current_time != position, model)
        page.controls.clear()
        page.update()
        await model.wait_closed()
        assert not [p for p in mp.active_children() if p.name.startswith("FletAnim-")]
        success = True
    except Exception:
        traceback.print_exc()
    finally:
        await page.window.destroy()


if __name__ == "__main__":
    ft.run(main, view=ft.AppView.FLET_APP_HIDDEN)
    sys.exit(0 if success else 1)
