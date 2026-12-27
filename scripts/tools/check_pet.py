"""Exercise the Studio pet controls against actual independent desktop windows."""

import asyncio
import multiprocessing as mp
import os
import sys
import traceback
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import flet as ft

import flet_anim as anim

ROOT = Path(__file__).resolve().parents[2]
if (ROOT / "examples" / "studio.py").is_file():
    sys.path.insert(0, str(ROOT / "examples"))
from run_example import show_window  # noqa: E402
from studio import SAMPLE, Studio  # noqa: E402

success = False
TIMEOUT = float(os.environ.get("FLET_ANIM_TEST_TIMEOUT", "35"))


async def wait_for(check, studio, *, pet=None):
    try:
        async with asyncio.timeout(TIMEOUT):
            while not check():
                if studio.error_box.visible:
                    raise RuntimeError(studio.error.value)
                if pet is not None and (pet.closed or pet.last_error):
                    raise RuntimeError(pet.last_error or "Companion closed during playback")
                await asyncio.sleep(0.05)
    except TimeoutError as exc:
        if pet is None:
            raise
        player = pet.player
        page = getattr(pet._surface, "_page", None)
        window = page.window if page else None
        raise TimeoutError(
            f"{pet.backend} companion stalled at frame {player.frames_rendered}, "
            f"paused={player.paused}, visible={pet.visible}, "
            f"app_visible={getattr(page, 'app_visible', None)}, "
            f"window_visible={getattr(window, 'visible', None)}, "
            f"minimized={getattr(window, 'minimized', None)}, "
            f"error={pet.last_error!r}"
        ) from exc


async def verify_mac_frame(pet, phase):
    """Check the actual window, including after Studio replaces its layout."""
    if sys.platform != "darwin":
        return
    info = await pet._surface._read_mac_window(pet.settings, settling=True)
    print(phase, "requested", pet.settings, "actual", info, flush=True)
    assert info and (info.width, info.height) == pet.size
    if pet.settings.x is not None:
        assert (info.x, info.y) == (pet.settings.x, pet.settings.y)


async def exercise(studio, shot):
    page = studio.page
    panel = studio.pets
    panel.show(True)
    studio.load(SAMPLE)
    await wait_for(lambda: not panel.call.disabled, studio)
    source = studio.current
    assert isinstance(source, anim.Spine)
    before = source.renderer_pid
    # Keep smoke tests small and out of the user's input path.
    panel.scale.value = 60
    panel.opacity.value = 10
    panel.pass_through.value = True
    await panel.summon()
    one = panel.current
    assert one and len(panel.items) == 1 and one.player is not source
    view = one.player
    assert view.renderer_pid and view.renderer_pid != before
    await wait_for(lambda: view.frames_rendered >= 3, studio, pet=one)
    assert source.mounted and source.renderer_pid == before
    assert one.settings.click_through and one.size == (192, 192)
    if sys.platform == "win32":
        page.window.minimized = True
        page.update()
        try:
            await asyncio.sleep(0.55)
            frozen, live = source.frames_rendered, view.frames_rendered
            await wait_for(lambda: view.frames_rendered >= live + 5, studio)
            assert source.frames_rendered == frozen
        finally:
            page.window.minimized = False
            page.update()
        await wait_for(lambda: source.frames_rendered > frozen, studio)
        print("Minimized preview parked, companion remained active", flush=True)
    print("Independent preview and pet", one.backend, before, view.renderer_pid, flush=True)
    panel.show_actions(True)
    view.speed = 0.25
    await panel.react(None)
    wave = await view.flush(timeout=TIMEOUT)
    assert wave.state["animation"] == "wave" and wave.state["queue"] == ["idle"]
    view.speed = 4
    await wait_for(lambda: view.state["animation"] == "idle", studio, pet=one)
    view.pause()
    panel.outfit.value = "peach"
    await panel.outfit_changed(SimpleNamespace(control=panel.outfit))
    assert (await view.flush(timeout=TIMEOUT)).state["skin"] == "peach"
    assert len(view.list_layers()) == 18 and len(view.list_bones()) == 19
    assert (await view.hit_test(160, 160))["slot"] == "slot-body"
    pid = view.renderer_pid
    modes = []
    for mode in anim.PetMode:
        if mode == anim.PetMode.WALLPAPER and not (
            sys.platform == "darwin" or os.getenv("FLET_ANIM_TEST_WALLPAPER")
        ):
            # Weston and bare Xvfb have no wallpaper layer. Exercise the
            # native hosts separately on a compatible, logged-in desktop.
            continue
        await panel.set_mode(mode)
        modes.append(mode.value)
        assert one.settings.mode == mode and view.renderer_pid == pid
        assert panel.pin.disabled == (mode == anim.PetMode.WALLPAPER)
        assert panel.pointer_actions.visible == (mode != anim.PetMode.WALLPAPER)
        assert one.settings.click_through
    panel.mirror.value = True
    panel.scale.value = 85
    # Studio shows configuration errors in a SnackBar. Preserve the
    # original exception and requested frame in headless CI output too.
    from unittest.mock import patch

    original = one.configure

    async def configure(**changes):
        try:
            return await original(**changes)
        except Exception:
            traceback.print_exc()
            raise

    with patch.object(one, "configure", configure):
        await panel.changed()
    await verify_mac_frame(one, "After zoom")
    assert one.size == (272, 272) and one.settings.mirror
    await panel.visibility()
    assert not one.visible
    await panel.visibility()
    assert one.visible and view.paused
    await panel.set_mode("floating")
    view.speed = 1
    await panel.play()
    n = view.frames_rendered
    await wait_for(lambda: view.frames_rendered > n, studio, pet=one)
    print("Interaction, skin, hide and resume OK", modes, flush=True)

    if os.environ.get("FLET_ANIM_PET_SHOT"):
        # Only the original included artwork is shown in these documents.
        panel.pass_through.value = False
        panel.scale.value = 100
        panel.opacity.value = 100
        await panel.changed()
        panel.show_actions(False)
        page.update()
        await asyncio.sleep(0.55)
        path = Path(os.environ["FLET_ANIM_PET_SHOT"])
        path.write_bytes(await shot.capture(pixel_ratio=1))
        panel.show_actions(True)
        page.update()
        await asyncio.sleep(0.5)
        path.with_name(path.stem + "-actions.png").write_bytes(await shot.capture(pixel_ratio=1))
        panel.opacity.value = 10
        panel.pass_through.value = True
        await panel.changed()

    # A new preview or a failed model load must not drop an existing pet.
    sources = [anim.sample("gif")]
    for var in ("LIVE2D_MODEL", "SPINE_MODEL"):
        if os.getenv(var):
            sources.append(Path(os.environ[var]))
    for path in sources:
        studio.load(path)
        await wait_for(lambda: not panel.call.disabled, studio)
        assert not one.closed and one.player.renderer_pid == pid
        await panel.summon()
        two = panel.current
        assert two and two is not one and len(panel.items) == 2
        assert two.player is not studio.current
        await wait_for(lambda pet=two: pet.player.frames_rendered >= 2, studio, pet=two)
        if isinstance(two.player, anim.ModelView):
            pose = await two.player.get_pose()
            assert len(pose.layers) == len(two.player.list_layers())
            assert two.player.renderer_pid != studio.current.renderer_pid
        if isinstance(two.player, anim.Live2D):
            two.player.look_at(0.25, 0.5)
            await two.player.flush(timeout=TIMEOUT)
        print("Switched to", type(two.player).__name__, flush=True)
        await panel.remove()
        assert two.closed and panel.current is one and not one.closed
    assert isinstance(panel.dock, anim.PetController)
    panel.show_actions(True)
    await panel.area_changed(SimpleNamespace(control=SimpleNamespace(value="slot-body")))
    await panel.response_changed(SimpleNamespace(control=SimpleNamespace(value="auto")))
    await panel.random_changed(SimpleNamespace(control=SimpleNamespace(value=True)))
    assert view.behavior.interval == (15, 60) and len(view.behavior.taps) == 2
    with TemporaryDirectory() as folder:
        dest = await panel.items.save(Path(folder) / "room.json")
        await panel.restore(dest)
        new = panel.current
        assert one.closed and new and new is not one and new.visible
        await verify_mac_frame(new, "After restore")
        assert new.player.state["skin"] == "peach" and new.settings.mirror
        assert len(new.player.behavior.taps) == 2 and new.player.behavior.interval == (15, 60)
        assert new.player.on_hit is not None and new.player.renderer_pid != pid
        await panel.dock.toggle_visibility()
        assert not new.visible
        await panel.dock.toggle_visibility()
        await wait_for(lambda: new.player.frames_rendered >= 3, studio, pet=new)
        print("Dock, rule bindings and layout replacement OK", flush=True)
    await panel.close_all()
    assert not panel.items and new.closed and one.closed and not view.mounted
    if "wallpaper" in modes:
        await panel.set_mode("wallpaper")
        assert panel.call.content == "添加到壁纸层"
        await panel.summon()
        wall = panel.current
        assert wall and wall.settings.mode == "wallpaper" and wall.settings.click_through
        assert not wall.settings.draggable and not wall.settings.pinned
        await wait_for(lambda: wall.player.frames_rendered >= 3, studio, pet=wall)
        await panel.close_all()
        assert wall.closed
        print("New wallpaper from the Studio preview OK", flush=True)
    studio.pets.show(False)
    assert studio.current.mounted and studio.right.visible and not panel.panel.visible
    await panel.shutdown()
    assert not [p for p in mp.active_children() if p.name.startswith("FletAnim-")]


async def main(page):
    global success
    if sys.platform == "linux":
        # Use an actual mapped main window on the virtual display. An
        # off-screen, hidden GTK view can stall before its first scene.
        page.window.top = page.window.left = 24
    else:
        page.window.opacity = 0
        page.window.visible = False
        page.window.skip_task_bar = True
        page.window.top = page.window.left = -12000
    studio = None
    try:
        studio = Studio(page)
        shot = ft.Screenshot(content=studio.root, expand=True)
        page.add(shot)
        await asyncio.sleep(0.25)
        await show_window(page)
        await exercise(studio, shot)
        success = True
        print("Desktop pets OK", flush=True)
    except Exception:
        traceback.print_exc()
    finally:
        if studio is not None:
            await studio.pets.close_window()
        else:
            await page.window.destroy()


def check():
    from unittest.mock import patch

    import flet_desktop

    # ft.run() only reports selected loader errors. Check the actual client
    # return codes too, including all auxiliary windows launched by the app.
    clients = []
    launch = flet_desktop.open_flet_view_async

    async def tracked(*args, **kwargs):
        proc, pid_file = await launch(*args, **kwargs)
        clients.append(proc)
        print("Desktop client started", proc.pid, flush=True)
        return proc, pid_file

    with patch.object(flet_desktop, "open_flet_view_async", tracked):
        anim.run_desktop(
            main,
            view=ft.AppView.FLET_APP if sys.platform == "linux" else ft.AppView.FLET_APP_HIDDEN,
        )
    codes = [(p.pid, p.returncode) for p in clients]
    print("Desktop client exit codes", codes, flush=True)
    if not success or not clients or any(code != 0 for _, code in codes):
        raise SystemExit(1)


if __name__ == "__main__":
    check()
