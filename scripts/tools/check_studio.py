"""Run the Studio example in Flet desktop and check the actual output pixels."""

import asyncio
import io
import os
import sys
import tempfile
import time
import traceback
from pathlib import Path
from unittest.mock import AsyncMock, patch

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


async def check_export(studio):
    """Use the actual dialog callbacks, replacing just the OS file chooser."""
    model, page = studio.current, studio.page
    assert model.paused
    await model.flush()
    at, expected = model.current_time, model.snapshot()
    with tempfile.TemporaryDirectory() as folder:
        with patch.object(page, "show_dialog", wraps=page.show_dialog) as dialogs:
            await studio.export_dialog()
            dialog = dialogs.call_args.args[0]
        assert isinstance(dialog, ft.AlertDialog)
        target = Path(folder, "frame.png")
        with patch.object(ft.FilePicker, "save_file", AsyncMock(return_value=str(target))):
            await dialog.actions[-1].on_click(None)
        with Image.open(target) as output:
            assert output.mode == "RGBA" and output.tobytes() == expected.tobytes()
        page.pop_dialog()
        with patch.object(page, "show_dialog", wraps=page.show_dialog) as dialogs:
            await studio.export_dialog()
            dialog = dialogs.call_args.args[0]
        _, trim, timing, picture, summary = dialog.content.controls
        assert picture.visible and not dialog.actions[1].visible

        def image_bytes():
            assert isinstance(picture.content, ft.InteractiveViewer)
            return io.BytesIO(picture.content.content.content.content.src)

        with Image.open(image_bytes()) as full:
            assert full.size == expected.size and full.tobytes() == expected.tobytes()
        assert trim.visible and not timing.visible and not trim.disabled
        trim.value = True
        trim.on_change(None)
        crop = expected.crop(expected.getchannel("A").getbbox())
        assert f"{crop.width} × {crop.height}" in summary.value
        with Image.open(image_bytes()) as preview:
            assert preview.size == crop.size and preview.tobytes() == crop.tobytes()
        if path := os.environ.get("STUDIO_CROP_SHOT"):
            dialog.update()
            await asyncio.sleep(0.4)
            Path(path).write_bytes(await page.take_screenshot(pixel_ratio=1))
        dialog.update()
        await asyncio.sleep(0.15)
        smaller, larger, fit = dialog.title.controls[-1].controls
        await larger.on_click(None)
        await larger.on_click(None)
        viewer = picture.content
        transform = await viewer.get_transform()
        assert abs(transform.scale - 2.25) < 1e-4
        assert abs(transform.translation_x + viewer.width * 0.625) < 1
        assert abs(transform.translation_y + viewer.height * 0.625) < 1
        await viewer.pan(0, 18)
        assert (await viewer.get_transform()).translation_y > transform.translation_y
        if path := os.environ.get("STUDIO_ZOOM_SHOT"):
            await asyncio.sleep(0.25)
            Path(path).write_bytes(await page.take_screenshot(pixel_ratio=1))
        await smaller.on_click(None)
        await fit.on_click(None)
        assert (await viewer.get_transform()).scale == 1
        assert model.current_time == at and model.paused
        target = Path(folder, "cutout.png")
        with patch.object(ft.FilePicker, "save_file", AsyncMock(return_value=str(target))):
            await dialog.actions[-1].on_click(None)
        with Image.open(target) as output:
            assert output.size == crop.size and output.tobytes() == crop.tobytes()
        page.pop_dialog()
        if model.duration and 0 < at < model.duration - 0.2:
            with patch.object(page, "show_dialog", wraps=page.show_dialog) as dialogs:
                await studio.export_dialog()
                dialog = dialogs.call_args.args[0]
            fmt, trim, timing, picture, summary = dialog.content.controls
            fmt.selected = ["webp"]
            fmt.on_change(None)
            assert timing.visible and not trim.visible
            size, fields, shortcuts = timing.controls
            start, end, fps = fields.controls
            here, until, reset = shortcuts.controls
            until.on_click(None)
            assert float(start.value) == 0 and float(end.value) == at
            reset.on_click(None)
            assert float(start.value) == 0 and float(end.value) == model.duration
            here.on_click(None)
            assert float(start.value) == at and float(end.value) == model.duration
            fps.value = "nan"
            fps.on_change(None)
            assert dialog.actions[-1].disabled
            size.value = "4096"
            fps.value = "50"
            size.on_select(None)
            assert dialog.actions[-1].disabled and "MiB" in summary.value
            size.value = "1024"
            size.on_select(None)
            end.value, fps.value = str(at + 0.2), "10"
            fps.on_change(None)
            assert not dialog.actions[-1].disabled and "2 帧" in summary.value
            if path := os.environ.get("STUDIO_EXPORT_SHOT"):
                dialog.update()
                await asyncio.sleep(0.4)
                Path(path).write_bytes(await page.take_screenshot(pixel_ratio=1))
            _cancel, first_frame, trial, back, save = dialog.actions
            assert first_frame.visible and trial.visible and not trial.disabled
            await first_frame.on_click(None)
            assert picture.visible and not timing.visible and trial.visible and not save.disabled
            with Image.open(image_bytes()) as preview:
                assert preview.size == (1024, 1024) and preview.format == "PNG"
                first = preview.convert("RGBA")
            if path := os.environ.get("STUDIO_FIRST_SHOT"):
                dialog.update()
                await asyncio.sleep(0.4)
                Path(path).write_bytes(await page.take_screenshot(pixel_ratio=1))
            await trial.on_click(None)
            assert picture.visible and first_frame.visible and not save.disabled, summary.value
            with Image.open(image_bytes()) as sample:
                assert sample.format == "WEBP" and sample.size == (640, 640)
                assert 1 <= sample.n_frames <= 2
            if path := os.environ.get("STUDIO_TRIAL_SHOT"):
                dialog.update()
                await asyncio.sleep(0.4)
                Path(path).write_bytes(await page.take_screenshot(pixel_ratio=1))
            back.on_click(None)
            assert not picture.visible and picture.content is None and timing.visible
            assert size.value == "1024" and float(start.value) == at
            assert studio.preview_task is None
            print("Studio loop preview and original export dimensions OK")

            # Stop a second request after its temporary folder exists, before
            # an encoder can complete. Returning to the form must be immediate.
            started = asyncio.Event()
            pending = []

            async def slow_export(_model, path, **kwargs):
                path.write_bytes(b"incomplete")
                pending.append(path)
                started.set()
                await asyncio.Event().wait()

            with patch.object(type(model), "export", slow_export):
                request = asyncio.create_task(trial.on_click(None))
                await asyncio.wait_for(started.wait(), 5)
                assert picture.visible and save.disabled and not timing.visible
                back.on_click(None)
                await asyncio.wait_for(request, 5)
            assert not pending[0].parent.exists() and studio.preview_task is None
            assert picture.content is None and timing.visible and not save.disabled
            assert size.value == "1024" and float(start.value) == at
            print("Studio cancelled a pending preview and released temporary files")
            target = Path(folder, "clip.webp")
            with patch.object(ft.FilePicker, "save_file", AsyncMock(return_value=str(target))):
                await dialog.actions[-1].on_click(None)
            with Image.open(target) as output:
                assert output.format == "WEBP" and output.size == (1024, 1024)
                assert model.render_size == expected.size
                assert 1 <= output.n_frames <= 2
                white = Image.new("RGBA", first.size, "white")
                assert (
                    Image.alpha_composite(white, first).tobytes()
                    == Image.alpha_composite(white, output.convert("RGBA")).tobytes()
                )
            print("Studio preview matched both trimmed PNG and exported animation first frame")
            page.pop_dialog()
    assert model.current_time == at and model.paused and not studio.export_button.disabled
    print("Studio frame and clip export preserved playback", flush=True)


async def main(page):
    global success
    studio = None
    page.window.skip_task_bar = True
    page.window.opacity = 0
    page.window.visible = False
    page.window.left = -11000
    page.window.top = -11000
    if os.environ.get("STUDIO_EXPORT_SHOT"):
        page.enable_screenshots = True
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
        await check_export(studio)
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
                if not studio.current.paused:
                    studio.toggle(None)
                if studio.current.duration:
                    studio.timeline.seek(0.25)
                    await studio.current.flush()
                    at = studio.current.current_time
                    rate = studio.current.motion_fps or 30
                    if at + 1 / rate < studio.current.duration:
                        studio.step_frame(1)
                        await studio.current.flush()
                        assert at < studio.current.current_time <= at + 1 / rate + 1e-6, (
                            at,
                            rate,
                            studio.current.current_time,
                        )
                        assert studio.current.paused
                        studio.step_frame(-1)
                        await studio.current.flush()
                        assert studio.current.current_time <= at + 1e-6
                        studio.timeline.seek(0.25)
                        print(f"Live2D frame stepping at {rate:g} FPS OK", flush=True)
                studio.flip(None)
                assert studio.current.mirrored
                studio.parameters.set_value((hi + default) / 2)
                await studio.current.flush()
                await studio.parameters.refresh_pose()
                if path := os.environ.get("STUDIO_LIVE_SHOT"):
                    page.update()
                    await asyncio.sleep(0.45)
                    Path(path).write_bytes(await screenshot.capture(pixel_ratio=1))
                await check_export(studio)
                studio.parameters.release_all()
                assert not (await studio.current.flush()).state["parameter_overrides"]
                studio.flip(None)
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
