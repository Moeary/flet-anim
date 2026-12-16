"""Run the Studio example in Flet desktop and check the actual output pixels."""

import asyncio
import io
import os
import sys
import time
import traceback
from pathlib import Path

import flet as ft
from PIL import Image

from flet_anim import run_desktop

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from examples.studio import SAMPLE, Studio  # noqa: E402

# Isolated runs (python -I) leave this directory out of the path.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_example import show_window  # noqa: E402

success = False


async def wait_for(studio, check):
    async with asyncio.timeout(float(os.getenv("FLET_ANIM_TEST_TIMEOUT", "20"))):
        while not check():
            if studio.error_box.visible:
                raise RuntimeError(studio.error.value)
            await asyncio.sleep(0.03)


async def main(page):
    global success
    studio = None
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
        await show_window(page)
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
        assert "wave" in studio.animation.choices and "peach" in studio.appearance.choices
        studio.timeline.seek(0.5 / model.duration)
        await wait_for(studio, lambda: 0.49 < model.state["time"] < 0.51)
        await asyncio.sleep(0.35)
        first = await screenshot.capture(pixel_ratio=1)
        frame = Image.open(io.BytesIO(first)).convert("RGB")
        print("Captured", frame.size, flush=True)
        if os.environ.get("STUDIO_SHOT"):
            Path(os.environ["STUDIO_SHOT"]).write_bytes(first)
        report = await studio.check_assets()
        assert report.ok and {r.role for r in report.resources} == {"entry", "atlas", "texture"}
        assert (await studio.samples.validate_selected()).valid
        page.pop_dialog()
        await asyncio.sleep(0.3)
        assert model.paused and model.current_time == 0.5
        print("Static asset checks leave playback intact", flush=True)
        studio.open_inspector(True)
        panel = studio.inspector
        assert model.list_layers() == model.structure.layers
        assert len(model.list_bones()) == 19 and len(panel.rows) == 37
        panel.select_bone("arm1b")
        joints = await model.flush()
        assert joints.state["bones_visible"] and joints.state["selected_bone"] == "arm1b"
        await panel.refresh_pose()
        assert panel.selection.id == "arm1b"
        if os.environ.get("STUDIO_STRUCTURE_SHOT"):
            await asyncio.sleep(0.65)
            Path(os.environ["STUDIO_STRUCTURE_SHOT"]).write_bytes(
                await screenshot.capture(pixel_ratio=1)
            )
        await panel._toggle_visibility(None)
        assert set(model.state["hidden_slots"]) == {"slot-arm1b", "slot-arm1c"}
        await panel._restore(None)
        panel.set_mode("groups")
        assert len(panel.rows) == 19
        panel.set_mode("layers")
        panel.search("arm0")
        assert len(panel.rows) == 3
        panel.select_layer("slot-body")
        assert (await model.flush()).state["highlight"] == "slot-body"
        assert len((await model.get_mesh("slot-body")).triangles) == 2
        studio.open_inspector(False)
        clean = await model.flush()
        assert not clean.state["bones_visible"] and clean.state["highlight"] is None
        print("Studio model inspection and visibility controls OK", flush=True)
        await studio.inspect_file(SAMPLE)
        assert "只读" in studio.panel_title.value
        panel.select_bone("arm0")
        assert len(panel.rows) == 37 and studio.current is model
        assert not (await model.flush()).state["bones_visible"]
        studio.open_inspector(False)
        print("Detached file browsing leaves playback intact", flush=True)
        studio.appearance.select("peach")
        await wait_for(studio, lambda: model.state["skin"] == "peach")
        await asyncio.sleep(0.25)
        second = Image.open(io.BytesIO(await screenshot.capture(pixel_ratio=1))).convert("RGB")
        import numpy as np

        diff = np.abs(np.asarray(second, dtype=np.int16) - np.asarray(frame, dtype=np.int16))
        assert (diff.max(axis=2) > 60).sum() > 5000
        if os.environ.get("LIVE2D_MODEL"):
            studio.load(Path(os.environ["LIVE2D_MODEL"]))
            await wait_for(studio, lambda: studio.current.frames_rendered >= 6)
            assert studio.parameters.parameters
            name = studio.parameters.selected
            low, hi, default = studio.current.info["parameters"][name]
            studio.parameters.set_value(hi)
            held = await studio.current.flush()
            assert abs(held.state["parameter_overrides"][name] - hi) < 0.001
            studio.parameters.set_value(None)
            assert name not in (await studio.current.flush()).state["parameter_overrides"]
            if studio.animation.choices:
                studio.animation.select(studio.animation.choices[0])
                await studio.current.flush()
                studio.animation.select(None)
                await studio.current.flush()
            print("Live2D parameter override and release OK", flush=True)
            studio.open_inspector(True)
            mesh = studio.current.structure.layers[-1]
            panel.select_layer(mesh.id)
            assert (await studio.current.flush()).state["highlight"] == mesh.id
            assert len((await studio.current.get_mesh(mesh.id)).vertices) == mesh.vertices
            print("Live2D ArtMesh inspection OK", flush=True)
            await studio.inspect_file(Path(os.environ["LIVE2D_MODEL"]))
            assert "只读" in studio.panel_title.value and panel.rows
            studio.load(SAMPLE)
            assert not panel.visible and not panel.rows
            await wait_for(studio, lambda: studio.current.frames_rendered >= 6)
        # Exercise restoring the example while another Spine instance is mounted.
        old = studio.current
        studio.load(SAMPLE)
        await wait_for(studio, lambda: studio.current.frames_rendered >= 5)
        assert old.renderer_pid is None
        await studio.pets.shutdown()
        success = True
    except Exception:
        traceback.print_exc()
    finally:
        if studio is not None:
            await studio.pets.close_window()
        else:
            await page.window.destroy()


if __name__ == "__main__":
    run_desktop(main, view=ft.AppView.FLET_APP_HIDDEN)
    sys.exit(0 if success else 1)
