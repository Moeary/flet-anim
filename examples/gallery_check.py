"""Run the actual studio and verify a moving image in every bundled example."""

import argparse
import asyncio
import io
import json
import os
import traceback
from pathlib import Path

import flet as ft
from PIL import Image, ImageChops
from studio import LIBRARY, Studio

import flet_anim as anim

success = False


async def _poll(studio, condition):
    async with asyncio.timeout(float(os.getenv("FLET_ANIM_TEST_TIMEOUT", "25"))):
        while not condition():
            if studio.error_box.visible:
                raise RuntimeError(studio.error.value)
            await asyncio.sleep(0.04)


async def _capture(view):
    image = Image.open(io.BytesIO(await view.capture(pixel_ratio=1))).convert("RGB")
    w, h = image.size
    # Exclude changing counters, timeline, status text and the controls.
    return image.crop((55, 160, w - 390, h - 140))


def _changed(first, second):
    return sum(ImageChops.difference(first, second).convert("L").histogram()[16:])


async def _settled_pose(view):
    """Establish a stable baseline after Flutter has composited a paused frame."""
    await asyncio.sleep(0.18)
    previous = await _capture(view)
    for delay in (0.15, 0.25, 0.45, 0.7):
        await asyncio.sleep(delay)
        current = await _capture(view)
        if _changed(previous, current) < 100:
            return current
        previous = current
    raise AssertionError("Paused Flutter scene did not settle")


async def _motion(view, first):
    # The RawImage ACK precedes Flutter's scene composition. In a software
    # renderer several vsyncs can pass before a screenshot contains the pose.
    for delay in (0.12, 0.25, 0.4, 0.7, 1.0):
        await asyncio.sleep(delay)
        changed = _changed(first, await _capture(view))
        if changed >= 100:
            return changed
    return changed


async def _check_inspector(app, control, path):
    """Run the same checks in Studio's embedded interpreter and source builds."""
    app.open_inspector(True)
    panel = app.inspector
    structure = control.structure
    if not panel.visible or not panel.rows:
        raise AssertionError("Missing structure panel")
    identifier = structure.layers[0].id
    panel.select_layer(identifier)
    marked = await control.flush()
    if marked.state.get("highlight") != identifier:
        raise AssertionError("Layer selection was not acknowledged")
    await panel.refresh_pose()
    if panel.selection is None or panel.selection.id != identifier:
        raise AssertionError("Lost the selected layer while reading the pose")
    app.open_inspector(False)
    cleared = await control.flush()
    if cleared.state.get("highlight") is not None:
        raise AssertionError("Highlight survived closing the panel")
    pid = control.renderer_pid
    await app.inspect_file(path)
    if (
        not panel.visible
        or not panel.rows
        or app.current is not control
        or pid != control.renderer_pid
    ):
        raise AssertionError("Detached file inspection failed or replaced the player")
    app.open_inspector(False)


async def main(page):
    global success
    report = {}
    app = None
    try:
        page.window.opacity = 0
        page.window.visible = False
        page.window.skip_task_bar = True
        page.window.top = page.window.left = -11500
        app = Studio(page)
        view = ft.Screenshot(content=app.root, expand=True)
        page.add(view)
        await asyncio.sleep(0.4)
        page.window.visible = True
        page.update()
        samples = LIBRARY.copy()
        if os.environ.get("LIVE2D_MODEL"):
            samples["Live2D"] = Path(os.environ["LIVE2D_MODEL"])
        if os.environ.get("SPINE_MODEL"):
            samples["Spine binary"] = Path(os.environ["SPINE_MODEL"])
        for name, path in samples.items():
            print(f"Testing {name}", flush=True)
            app.load(path, os.getenv("SPINE_ATLAS") if name == "Spine binary" else None)
            if app.error_box.visible:
                raise RuntimeError(app.error.value)
            control = app.current
            if isinstance(control, anim.Rive):
                await asyncio.sleep(1.1)
                first = await _capture(view)
                changed = await _motion(view, first)
                control.pause()
            else:
                await _poll(app, lambda c=control: c.frames_rendered >= 2 or c.last_error)
                if control.last_error:
                    raise RuntimeError(control.last_error)
                control.pause()
                if hasattr(control, "seek"):
                    control.seek(0.0)
                pose = await control.flush()
                first = await _settled_pose(view)
                if isinstance(control, anim.Live2D):
                    control.set_view(0.68, x=0.18)
                else:
                    control.seek(0.272)
                    if name == "Spine binary":
                        control.set_view(0.8, x=0.13)
                next_pose = await control.flush()
                if pose.pixels == next_pose.pixels:
                    raise AssertionError(f"Identical renderer output for {name}")
                changed = await _motion(view, first)
                if isinstance(control, anim.Aseprite):
                    # A timeline with held cels should reproduce both renderer pixels
                    # and the composited stage when seeking backward and forward.
                    b = await _settled_pose(view)
                    control.seek(0)
                    a_pose = await control.flush()
                    a = await _settled_pose(view)
                    control.seek(0.272)
                    b_pose = await control.flush()
                    again = await _settled_pose(view)
                    if (
                        a_pose.pixels != pose.pixels
                        or b_pose.pixels != next_pose.pixels
                        or _changed(b, again) >= 100
                    ):
                        raise AssertionError(f"Inconsistent cel after seeking in {name}")
                    changed = min(changed, _changed(b, a), _changed(a, again))
                    print(f"Cel round trip for {name}: {changed} pixels", flush=True)
                if control.last_error:
                    raise RuntimeError(control.last_error)
                if not control.snapshot().getbbox():
                    raise AssertionError(f"Empty buffer: {name}")
            if not (await control.capture()).getbbox():
                raise AssertionError(f"Control capture failed: {name}")
            if isinstance(control, anim.ModelView):
                await _check_inspector(app, control, path)
            report[name] = changed
            if changed < 100:
                raise AssertionError(f"No visible motion in {name}: {changed} pixels")
            if isinstance(control, anim.Rive):
                await asyncio.sleep(0.3)
                paused = await _capture(view)
                await asyncio.sleep(0.25)
                still = await _capture(view)
                if _changed(paused, still) > 100:
                    raise AssertionError("Rive did not pause")
                control.resume()
        success = True
        print("Gallery pixel changes", report, flush=True)
    except Exception:
        report["error"] = traceback.format_exc()
        traceback.print_exc()
    finally:
        if os.getenv("FLET_ANIM_GALLERY_CHECK"):
            Path(os.environ["FLET_ANIM_GALLERY_CHECK"]).write_text(
                json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8"
            )
        if app is not None:
            await app.pets.close_window()
        else:
            await page.window.destroy()


def check():
    """Also fail on late GTK or Flutter errors after the Python checks ran."""
    from unittest.mock import patch

    import flet_desktop

    clients = []
    launch = flet_desktop.open_flet_view_async

    async def tracked(*args, **kwargs):
        client, pid_file = await launch(*args, **kwargs)
        clients.append(client)
        return client, pid_file

    with patch.object(flet_desktop, "open_flet_view_async", tracked):
        anim.run_desktop(main, view=ft.AppView.FLET_APP_HIDDEN)
    codes = [client.returncode for client in clients]
    print("Gallery client exit codes", codes, flush=True)
    if not success or not clients or any(code != 0 for code in codes):
        raise SystemExit(1)
    print("GALLERY PASSED", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--without-rive",
        action="store_true",
        help="Check the remaining formats on a client without reliable Rive support",
    )
    if parser.parse_args().without_rive:
        LIBRARY = {k: v for k, v in LIBRARY.items() if v.suffix.lower() != ".riv"}
        print("Rive excluded by --without-rive", flush=True)
    check()
