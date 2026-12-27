"""Contracts shared by native pets, including headless lifecycle and pointer tests."""

import asyncio
import json
import math
import os
import signal
import sys
from dataclasses import replace
from types import SimpleNamespace

import pytest

import flet_anim as anim
from flet_anim import pet as desktop
from flet_anim.pet._window import model_point, position
from flet_anim.pet._x11 import mask_bytes


class Window:
    name = "test"
    workarea = (0, 0, 1280, 720)

    def __init__(self, size, notify):
        self.logical = size
        self.notify = notify
        self.frames = []
        self.releases = 0

    async def open(self, config):
        return await self.apply(config)

    async def draw(self, frame):
        self.frames.append(frame)

    async def apply(self, config):
        x, y = position(self.workarea, config.size(self.logical), config.x, config.y)
        self.settings = replace(config, x=x, y=y)
        return self.settings

    async def close(self):
        self.releases += 1


@pytest.fixture
def displays(monkeypatch):
    hosts = []

    def create(backend, size, notify):
        hosts.append(Window(size, notify))
        hosts[-1].backend = backend
        return hosts[-1]

    monkeypatch.setattr(desktop, "_surface", create)
    return hosts


async def wait_for(test):
    async with asyncio.timeout(5):
        while not test():
            await asyncio.sleep(0.01)


def run_command(monkeypatch, *args):
    from flet_anim.__main__ import main

    monkeypatch.setattr(sys, "argv", ["flet-anim", *args])
    main()


def test_play_desktop_opens_only_a_live_corner_window(displays, monkeypatch, capsys):
    run_command(monkeypatch, "play", "--desktop", "--sample", "gif", "--seconds", "0.28")
    (display,) = displays
    assert display.settings.mode == "desktop" and not display.settings.pinned
    assert display.logical == (320, 320)
    assert (display.settings.x, display.settings.y) == (936, 376)
    assert len({frame.pixels for frame in display.frames}) > 1
    assert "Right-click or Ctrl+C" in capsys.readouterr().out
    assert display.releases == 1 and not desktop._active


def test_wallpaper_cli_starts_multiple_live_players(displays, monkeypatch, capsys):
    run_command(
        monkeypatch,
        "play",
        "--wallpaper",
        "--sample",
        "gif",
        "--add",
        str(anim.sample("apng")),
        "--seconds",
        "0.43",
    )
    assert [(d.settings.x, d.settings.y) for d in displays] == [(936, 376), (616, 376)]
    for display in displays:
        assert display.backend == "wallpaper"
        assert display.settings.mode == anim.PetMode.WALLPAPER
        assert display.settings.click_through and not display.settings.draggable
        assert not display.settings.pinned and display.settings.visible
        assert len({frame.pixels for frame in display.frames}) > 1
        assert display.releases == 1
    message = capsys.readouterr().out
    assert message.count("Wallpaper ready") == 2 and "Right-click" not in message
    assert not desktop._active


def test_wallpaper_timeout_applies_to_each_startup_only(displays, monkeypatch):
    from flet_anim.core.session import Frame, RenderSession

    budgets = []

    class Renderer(RenderSession):
        async def __aenter__(self):
            budgets.append([self.timeout])
            self.requests = budgets[-1]
            return self

        async def frame(self, *args):
            self.requests.append(self.timeout)
            return Frame(1, 1, bytes(4), {}, [])

    def session(view):
        return Renderer("test", {}, 1, 1)

    monkeypatch.setattr(anim.Gif, "session", session)
    run_command(
        monkeypatch,
        "play",
        "--wallpaper",
        "--sample",
        "gif",
        "--add",
        str(anim.sample("gif")),
        "--timeout",
        "95",
        "--seconds",
        "0.25",
    )
    assert len(budgets) == 2
    for requests in budgets:
        assert requests[:3] == [95, 95, 30]
        assert all(t == 30 for t in requests[2:])


def test_wallpaper_python_layout_keeps_players_visible(displays):
    src = anim.sample("gif")
    secondary = anim.Gif(src, width=220, height=150, fps=16)
    anim.play_wallpaper(src, secondary, src, x=24, y=360, seconds=0.06)
    assert [(d.settings.x, d.settings.y) for d in displays] == [(24, 360), (344, 530), (564, 360)]
    assert secondary.fps == 16 and not secondary.mounted
    assert all(d.releases == 1 for d in displays) and not desktop._active
    with pytest.raises(TypeError, match="already selects"):
        anim.play_wallpaper(src, mode="floating")


async def test_wallpaper_switch_preserves_player_and_ignores_retired_events(displays):
    async with await anim.summon(anim.sample("gif"), mode="desktop", draggable=False) as pet:
        old = pet._surface
        before = pet.player._generation
        await pet.set_mode("wallpaper")
        assert pet.player._generation == before and old.releases == 1
        assert displays[1].frames and pet.settings.click_through and not pet.settings.pinned
        old.notify("close", 0, 0)
        old.notify("move", 2, 4)
        await asyncio.sleep(0)
        assert pet.visible and pet.settings.x != 2
        displays[1].notify("suspend", 1, 0)
        await wait_for(lambda: not pet.visible)
        await pet.hide()
        displays[1].notify("suspend", 0, 0)
        await asyncio.sleep(0)
        assert not pet.visible
        await pet.show()
        await pet.set_mode("desktop")
        assert not pet.settings.click_through and not pet.settings.draggable
        assert pet.player._generation == before and pet.visible
    assert len(displays) == 3 and all(w.releases == 1 for w in displays)
    assert not desktop._active


async def test_wallpaper_switch_rolls_back_failed_first_frame(displays, monkeypatch):
    async with await anim.summon(anim.sample("gif")) as pet:
        old = pet._surface
        original = Window.draw

        async def fail(win, frame):
            if win is old:
                await original(win, frame)
                return
            raise RuntimeError("Host rejected wallpaper")

        monkeypatch.setattr(Window, "draw", fail)
        with pytest.raises(RuntimeError, match="rejected wallpaper"):
            await pet.set_mode("wallpaper")
        assert pet._surface is old and pet.settings.mode == "floating" and pet.visible
        assert not old.releases and displays[1].releases == 1
        await wait_for(lambda: len(old.frames) > 1)
    assert old.releases == 1 and not desktop._active


async def test_wallpaper_close_of_one_dismisses_companions(displays):
    players = []
    src = anim.sample("gif")
    task = asyncio.create_task(
        desktop._play_until_closed(src, mode="wallpaper", companions=(src,), ready=players.append)
    )
    await wait_for(lambda: len(players) == 2)
    assert all(p.player.fps == 24 for p in players)
    displays[1].notify("close", 0, 0)
    await asyncio.wait_for(task, 4)
    assert all(w.releases == 1 for w in displays) and not desktop._active


async def test_wallpaper_rejects_incompatible_backend_and_unwinds_group(displays, tmp_path):
    src = anim.sample("gif")
    with pytest.raises(RuntimeError, match="wallpaper"):
        anim.play_wallpaper(src)
    with pytest.raises(ValueError, match="native backend"):
        await anim.summon(src, mode="wallpaper", backend="flet")
    with pytest.raises(ValueError, match="tap"):
        await desktop._play_until_closed(src, mode="wallpaper", tap_action=1)
    with pytest.raises(ValueError, match="wallpaper"):
        await desktop._play_until_closed(src, companions=(src,))
    assert not displays
    with pytest.raises((ValueError, RuntimeError, OSError)):
        await desktop._play_until_closed(
            src, mode="wallpaper", companions=(tmp_path / "missing.gif",)
        )
    assert displays and all(w.releases == 1 for w in displays) and not desktop._active


async def test_wallpaper_layout_roundtrip(displays, tmp_path):
    async with anim.PetManager() as pets:
        await pets.summon(
            "one", anim.sample("gif"), mode="wallpaper", x=12, y=60, fps=22, mirror=True
        )
        path = await pets.save(tmp_path / "room.json")
        await pets.restore(path, replace=True)
        pet = pets["one"]
        assert pet.settings.mode == "wallpaper" and pet.settings.mirror
        assert pet.settings.click_through and not pet.settings.draggable
        assert pet.player.fps == 22 and (pet.settings.x, pet.settings.y) == (12, 60)
        await pet.recover()
        assert pet.settings.mode == "floating" and not pet.settings.click_through
    assert not desktop._active


def test_play_desktop_options_and_legacy_pet(displays, monkeypatch, capsys):
    options = (
        "--desktop --topmost --size 128 --scale 1.5 --position 117 221 "
        "--opacity 0.8 --mirror --click-through --lock --seconds 0.03"
    )
    run_command(monkeypatch, "play", str(anim.sample("gif")), *options.split())
    (display,) = displays
    assert display.settings == anim.PetSettings(
        mode="desktop",
        topmost=True,
        scale=1.5,
        x=117,
        y=221,
        opacity=0.8,
        mirror=True,
        click_through=True,
        draggable=False,
    )
    assert display.logical == (128, 128)
    assert "Right-click" not in capsys.readouterr().out
    run_command(monkeypatch, "pet", "--sample", "gif", "--seconds", "0.03")
    assert displays[-1].settings.mode == "floating" and displays[-1].settings.pinned
    assert all(w.releases == 1 for w in displays) and not desktop._active


@pytest.mark.parametrize(
    "args, code, message",
    [
        ("--web --desktop", 2, "not allowed"),
        ("--web --wallpaper", 2, "not allowed"),
        ("--desktop --wallpaper", 2, "not allowed"),
        ("--wallpaper --topmost", 2, "--topmost"),
        ("--wallpaper --tap-action 1", 2, "--tap-action"),
        ("--desktop --add extra.gif", 2, "--wallpaper"),
        ("--wallpaper --sample gif --backend flet", 1, "native backend"),
        ("--wallpaper --sample rive", 1, "artboard"),
        ("--wallpaper --sample gif --timeout 0", 1, "timeout"),
        ("--web --timeout 90", 2, "--desktop"),
        ("--desktop --host localhost", 2, "--web"),
        ("--desktop --port 1234", 2, "--web"),
        ("--topmost", 2, "--desktop"),
        ("--web --tap-action 1", 2, "--desktop"),
        ("--desktop file.gif --sample gif", 2, "file or --sample"),
        ("--desktop --sample gif --seconds nan", 1, "finite and positive"),
        ("--desktop --sample gif --seconds 0", 1, "finite and positive"),
        ("--desktop --sample gif --tap-action 1", 1, "Live2D and Spine"),
        ("--desktop --sample spine --tap-action 1 --click-through", 1, "click-through"),
        ("--desktop --sample rive", 1, "artboard"),
    ],
)
def test_play_invalid_target_never_opens_a_window(
    args, code, message, displays, monkeypatch, capsys
):
    with pytest.raises(SystemExit) as exc:
        run_command(monkeypatch, "play", *args.split())
    assert exc.value.code == code and message in capsys.readouterr().err
    assert not displays and not desktop._active


def test_play_desktop_with_an_existing_player(displays):
    player = anim.Gif(anim.sample("gif"), width=96, height=80)
    anim.play_desktop(player, seconds=0.05)
    (display,) = displays
    assert display.logical == (96, 80) and display.frames and display.releases == 1
    assert not player.mounted and not desktop._active


async def test_play_desktop_handles_cancel_and_prevents_nested_run(displays):
    src = anim.sample("gif")
    with pytest.raises(RuntimeError, match="await summon"):
        anim.play_desktop(src)
    with pytest.raises(ValueError, match="hidden"):
        await desktop._play_until_closed(src, visible=False)
    assert not displays
    ready = asyncio.Event()
    task = asyncio.create_task(desktop._play_until_closed(src, ready=lambda _: ready.set()))
    await asyncio.wait_for(ready.wait(), 5)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert displays[0].releases == 1 and not desktop._active


@pytest.mark.skipif(not anim.available("spine", family="4.2"), reason="Needs Spine 4.2")
async def test_play_desktop_tap_and_return_to_idle(displays):
    src = anim.sample("spine")
    ready = asyncio.get_running_loop().create_future()
    task = asyncio.create_task(
        desktop._play_until_closed(src, tap_action=1, ready=ready.set_result, seconds=12)
    )
    try:
        pet = await asyncio.wait_for(ready, 10)
        assert pet.player.state["animation"] == "idle"
        displays[0].notify("tap", 160, 160)
        await wait_for(lambda: pet.player.state["animation"] == "wave")
        pet.player.speed = 12
        await wait_for(lambda: pet.player.state["animation"] == "idle")
        displays[0].notify("close")
        await asyncio.wait_for(task, 5)
        assert pet.closed and pet.player.renderer_pid is None
    finally:
        if not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
    with pytest.raises(ValueError, match="Unknown tap action"):
        await desktop._play_until_closed(src, tap_action=9999, seconds=0.1)
    assert all(w.releases == 1 for w in displays) and not desktop._active


async def test_live2d_desktop_motion_selection_and_user_overrides(monkeypatch, tmp_path, displays):
    from flet_anim.live2d.resources import desktop_motion

    source = tmp_path / "actor.model3.json"
    motions = {
        "TapBody": [{"File": "tap.motion3.json"}],
        "": [{"File": "idle_01.motion3.json"}],
        "IDLE": [{"File": "missing.motion3.json"}, {"File": "rest.motion3.json"}],
    }
    refs = {"Moc": "unit.moc3", "Textures": ["actor.png"], "Motions": motions}
    source.write_text(json.dumps({"FileReferences": refs}), encoding="utf-8-sig")
    assert desktop_motion(source) is None
    (tmp_path / "tap.motion3.json").touch()
    assert desktop_motion(source) == ("TapBody", 0)
    (tmp_path / "idle_01.motion3.json").touch()
    assert desktop_motion(source) == ("", 0)
    (tmp_path / "rest.motion3.json").touch()
    assert desktop_motion(source) == ("IDLE", 1)

    calls = []

    async def skip_mount(self, timeout):
        pass

    def record(self, group, index, *, loop):
        calls.append((group, index, loop))

    monkeypatch.setattr(anim.DesktopPet, "_open", skip_mount)
    monkeypatch.setattr(anim.Live2D, "play_motion", record)
    await anim.summon(source, mode="desktop")
    await anim.summon(source, mode="desktop", loop=False)
    await anim.summon(source, mode="desktop", motion=("TapBody", 0))
    await anim.summon(source, mode="desktop", shuffle=True)
    await anim.summon(anim.Live2D(source), mode="desktop")
    await anim.summon(source)
    assert calls == [("IDLE", 1, True), ("IDLE", 1, False)]


@pytest.mark.parametrize(
    "opts",
    [
        {"opacity": 0},
        {"opacity": 1.1},
        {"scale": float("nan")},
        {"scale": True},
        {"scale": -1},
        {"scale": 8.1},
        {"opacity": math.inf},
        {"mode": "invalid"},
        {"mode": "wallpaper", "topmost": True},
        {"x": 1},
        {"x": True, "y": 0},
        {"x": 0, "y": -2_000_000},
        {"mirror": "yes"},
        {"topmost": 1},
    ],
)
def test_bad_settings(opts):
    with pytest.raises(ValueError):
        anim.PetSettings(**opts)


def test_monitor_work_area_supports_negative_origins_and_rescue():
    work = (-1600, -120, 0, 780)
    assert position(work, (300, 200), None, None) == (-324, 556)
    assert position(work, (200, 150), -1500, -96) == (-1500, -96)
    assert position(work, (200, 150), -6000, 5000) == (-1752, 732)
    assert position(work, (100, 100), 250, 375) == (-48, 375)
    assert position(work, (20, 20), 4000, 6000) == (-20, 760)


def test_pointer_mapping_and_x11_scanlines():
    frame = anim.Frame(
        4, 2, b"".join(bytes([0, 0, 0, n]) for n in (255, 0, 47, 48, 1, 0, 0, 255)), {}, []
    )
    assert model_point(frame, (2, 1), 0, 0, False) == (1, 1)
    assert model_point(frame, (4, 2), 0, 1, True) == (3, 1)
    assert mask_bytes(frame, (4, 2), False, 48, 32, True) == bytes([9, 0, 0, 0, 8, 0, 0, 0])
    assert mask_bytes(frame, (4, 2), True, 48, 8, True) == bytes([9, 1])
    assert mask_bytes(frame, (4, 2), False, 1, 8, False) == bytes([0xB0, 0x90])
    # The letterbox above and below a short image must stay click-through.
    assert mask_bytes(frame, (4, 4), False, 48, 8, True) == bytes([0, 9, 8, 0])


async def test_suspend_resume_and_recover_without_restarting(displays):
    calls = []
    player = anim.Gif(anim.sample("gif"), width=96, height=80, autoplay=False)
    pet = await anim.summon(player, on_close=calls.append)
    display = displays[0]
    async with pet:
        assert player.mounted and player.frames_rendered == 1
        assert pet.visible and pet.player is player and pet.settings.pinned
        assert (pet.settings.x, pet.settings.y) == (1160, 616)
        with pytest.raises(RuntimeError, match="Remove"):
            await player.wait_closed()
        with pytest.raises(ValueError, match="new visible"):
            await anim.summon(player)
        await pet.move_to(100, 300)
        await pet.configure(
            scale=1.5, mode="desktop", mirror=True, opacity=0.65, click_through=True
        )
        assert pet.size == (144, 120) and not pet.settings.pinned
        assert (pet.settings.x, pet.settings.y) == (76, 260)
        expected = pet.settings
        with pytest.raises(ValueError):
            await pet.configure(opacity=2, mode="panel")
        assert pet.settings == expected == display.settings
        await pet.hide()
        pet.play()
        await asyncio.sleep(0.18)
        t = player.current_time
        await asyncio.sleep(0.14)
        assert not pet.visible and player.current_time == t
        await pet.show()
        await wait_for(lambda: player.frames_rendered > 1)
        await pet.recover()
        assert pet.visible and pet.settings.pinned and pet.settings.draggable
        assert pet.settings.mirror and not pet.settings.click_through
        assert pet.settings.scale == 1 and pet.settings.opacity == 1
    assert not player.mounted and pet.closed and display.releases == 1
    assert calls == [pet] and not pet.settings.visible
    await asyncio.gather(pet.close(), pet.wait_closed(), pet.close())
    assert display.releases == 1
    with pytest.raises(RuntimeError, match="closed"):
        await pet.show()
    # A released player can be used again in the very same event loop.
    async with await anim.summon(player) as another:
        assert another.player is player and len(displays) == 2
        player.resume()
        pet.pause()
        assert not player.paused


async def test_scaled_mirrored_hit_and_pointer_controls(displays):
    hits = []
    async with await anim.summon(
        anim.sample("gif"),
        on_hit=hits.append,
        width=120,
        height=120,
        scale=1.5,
        mirror=True,
        autoplay=False,
    ) as pet:
        win = displays[0]
        image = pet.player.snapshot()
        point = next(
            (x, y)
            for x in range(20, 160)
            for y in range(14, 160)
            if image.getpixel(model_point(win.frames[0], pet.size, x, y, True))[3]
        )
        expected = model_point(win.frames[0], pet.size, *point, True)
        win.notify("tap", 0, 0)
        win.notify("tap", *point)
        await wait_for(lambda: bool(hits))
        assert len(hits) == 1 and hits[0].data["inside"]
        assert (hits[0].data["x"], hits[0].data["y"]) == expected
        win.notify("wheel", 1, 0)
        await wait_for(lambda: pet.settings.scale > 1.5)
        win.notify("pause")
        await wait_for(lambda: not pet.player.paused)
        await pet.configure(click_through=True)
        win.notify("tap", *point)
        win.notify("move", 222, 335)
        await wait_for(lambda: pet.settings.y == 335)
        await pet.player.flush()
        assert len(hits) == 1
        win.notify("close")
        await asyncio.wait_for(pet.wait_closed(), 5)
        assert win.releases == 1


async def test_owner_close_and_reuse(displays):
    session = SimpleNamespace(connection=object())
    page = SimpleNamespace(session=session, web=False)
    pet = await anim.summon(anim.sample("gif"), page=page, autoplay=False)
    other = await anim.summon(anim.sample("gif"), autoplay=False)
    try:
        assert len(desktop._active) == 2
        session.connection = None
        await asyncio.wait_for(pet.wait_closed(), 4)
        assert pet.closed and not other.closed
        assert len(desktop._active) == 1 and other.player.mounted
    finally:
        await asyncio.gather(pet.close(), other.close())
    assert not desktop._active


async def test_browser_refused_before_opening_a_file(monkeypatch, displays):
    web = SimpleNamespace(web=True)
    with pytest.raises(RuntimeError, match="web session"):
        await anim.summon("not-there.json", page=web)
    monkeypatch.setattr(desktop.ft, "context", SimpleNamespace(page=web))
    with pytest.raises(RuntimeError, match="web session"):
        await anim.summon(anim.sample(), page=SimpleNamespace(web=False))
    assert not displays


async def test_invalid_options_and_first_frame_failure(displays, tmp_path):
    with pytest.raises(ValueError, match="visible"):
        await anim.summon(anim.Gif(anim.sample("gif"), visible=False))
    with pytest.raises(ValueError, match="timeout"):
        await anim.summon(anim.sample("gif"), timeout=0)
    with pytest.raises(TypeError, match="constructing"):
        await anim.summon(anim.Gif(anim.sample("gif")), width=70)
    with pytest.raises(TypeError, match="Rive"):
        await anim.summon(anim.sample("rive"))
    assert displays == []
    bad = anim.Gif(tmp_path / "missing.gif", width=32, height=32, on_error=lambda e: None)
    with pytest.raises(RuntimeError, match="missing.gif"):
        await anim.summon(bad)
    assert not bad.mounted and displays[0].releases == 1
    assert not desktop._active


async def test_cancelled_open_cleans_window(displays, monkeypatch):
    started = asyncio.Event()

    async def hold(self, cfg):
        started.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(Window, "open", hold)
    task = asyncio.create_task(anim.summon(anim.sample("gif")))
    await asyncio.wait_for(started.wait(), 2)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert displays[0].releases == 1 and not desktop._active


async def test_cancelled_present_waits_for_cleanup(monkeypatch, displays):
    entered = asyncio.Event()

    async def blocked(self, frame):
        entered.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(Window, "draw", blocked)
    actor = anim.Gif(anim.sample("gif"))
    task = asyncio.create_task(anim.summon(actor))
    await asyncio.wait_for(entered.wait(), 3)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(task, 3)
    assert not actor.mounted and not actor._active_session
    assert not desktop._active and displays[0].releases == 1


async def test_runtime_failure_and_command_failure_are_distinct(displays, tmp_path):
    errors = []
    player = anim.Gif(anim.sample("gif"), autoplay=False, on_error=lambda e: errors.append(e.data))
    pet = await anim.summon(player)
    player.set_animation("missing")
    await player.flush()
    await wait_for(lambda: bool(errors))
    assert player.mounted and not pet.closed
    player.reload(tmp_path / "missing.gif")
    await asyncio.wait_for(pet.wait_closed(), 4)
    assert "missing.gif" in pet.last_error
    assert not player.mounted and displays[0].releases == 1


def test_scan_model_entrypoints(tmp_path):
    def put(name, data):
        target = tmp_path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(data), encoding="utf-8-sig")
        return target

    put("actor/A.model3.json", {"FileReferences": {"Moc": "a.moc3", "Textures": ["tex.png"]}})
    put("actor/A.motion3.json", {"Meta": {}})
    put("legacy/model.json", {"model": "x.moc", "textures": ["x.png"]})
    put("legacy/bad.json", {"FileReferences": {"Moc": 1}})
    put("Lumi.json", {"bones": [{"name": "body"}]})
    binary = tmp_path / "Side.skel.bytes"
    binary.write_bytes(b"\x00" * 8 + b"4.2.91" + b"\x00" * 33)
    (tmp_path / "bad.json").write_bytes(b"{bad")
    (tmp_path / "extra.atlas.bytes").write_bytes(binary.read_bytes())
    put(".hidden/x.json", {"bones": [{"name": "bad"}]})
    wrapped = put("sub/thing.json", {"bones": [{"name": "root"}]})
    put("sub/model0.json", {"skeleton": wrapped.name, "atlases": [{"atlas": "x.atlas"}]})
    found = anim.find_models(tmp_path)
    assert [(f.kind, f.format, f.name) for f in found] == [
        ("live2d", "model3", "A"),
        ("spine", "spine-json", "Lumi"),
        ("spine", "spine-binary", "Side"),
        ("spine", "viewerex", "sub"),
    ]
    assert len(anim.find_models(tmp_path, recursive=False)) == 2
    with pytest.raises(NotADirectoryError):
        anim.find_models(wrapped)


@pytest.mark.skipif(not anim.available("spine", family="4.2"), reason="Needs Spine 4.2")
async def test_spine_interaction_returns_to_idle_and_preserves_pose(displays):
    actor = anim.Spine(anim.sample(), width=144, height=144, fit=0.8, autoplay=False)
    async with await anim.summon(actor) as companion:
        assert companion.player is actor
        assert "idle" in actor.animations and "wave" in actor.animations
        assert "peach" in actor.skins
        earlier = actor.current_time
        before = actor.snapshot().tobytes()
        picked = await actor.hit_test(72, 72)
        assert picked["slot"] == "slot-body" and picked["bone"] == "body"
        assert earlier == actor.current_time and actor.snapshot().tobytes() == before
        with pytest.raises(ValueError):
            await actor.hit_test(-1, 5)
        actor.play_once("wave")
        first = await actor.flush()
        assert first.state["animation"] == "wave" and first.state["queue"] == ["idle"]
        actor.play_once("wave")
        again = await actor.flush()
        assert again.state["queue"] == ["idle"]
        actor.speed = 12
        await wait_for(lambda: actor.state["animation"] == "idle")
        actor.pause()
        actor.set_skin("peach")
        assert (await actor.flush()).state["skin"] == "peach"
        assert not actor.last_error
    assert actor.renderer_pid is None


@pytest.mark.skipif(
    not os.getenv("LIVE2D_MODEL") or not anim.available("live2d"),
    reason="Needs a trusted Live2D model",
)
async def test_live2d_interaction_hit_is_read_only(displays):
    events = []
    actor = anim.Live2D(
        os.environ["LIVE2D_MODEL"], width=174, height=192, autoplay=False, on_hit=events.append
    )
    async with await anim.summon(actor):
        assert len(actor.motions) == sum(actor.info["motions"].values())
        assert actor.expressions == tuple(actor.info["expressions"])
        count = actor.frames_rendered
        hit = await actor.hit_test(87, 96)
        assert {"drawables", "areas", "parts"} <= hit.keys()
        assert not events and actor.frames_rendered == count
        actor.look_at(0.15, 0.35)
        await actor.flush()
        if actor.motions:
            actor.play_once(*actor.motions[0])
            assert (await actor.flush()).state["motion"] == list(actor.motions[0])
        assert not actor.last_error


@pytest.mark.skipif(sys.platform != "win32", reason="Win32 premultiplied BGRA")
def test_layered_color_channels_are_not_multiplied_twice():
    from flet_anim.pet._win32 import _pixels

    data = bytes((10, 20, 30, 40, 128, 100, 80, 128, 0, 0, 0, 0))
    frame = anim.Frame(3, 1, data, {}, [])
    opts = anim.PetSettings()
    actual = _pixels(frame, (3, 1), opts)
    assert actual == bytes((30, 20, 10, 40, 80, 100, 128, 128, 0, 0, 0, 0))
    assert _pixels(frame, (3, 1), replace(opts, mirror=True))[8:] == actual[:4]
    assert _pixels(frame, (3, 1), replace(opts, mode="panel"))[8:11] == bytes((55, 34, 19))
    key = _pixels(frame, (3, 1), replace(opts, mode="compatible"))
    assert key[:3] == key[8:11] == bytes((1, 0, 1))
    assert key[4:7] != key[:3]


def test_model_clone_preserves_settings_without_sharing_queue_or_callbacks():
    original = anim.Spine(
        anim.sample(),
        width=120,
        height=180,
        animation="idle",
        skin="default",
        pixel_ratio=1.5,
        fps=25,
        on_ready=lambda e: None,
    )
    original.pause()
    original.set_skin("peach")
    fresh = original.clone(width=144)
    assert fresh._size == (216, 270) and fresh.fps == 25 and fresh.paused
    assert fresh._on_ready is None and original._on_ready is not None
    assert fresh._take_commands() == [] and original._take_commands() == [("skin", "peach")]
    live = anim.Live2D("a.model3.json", lip_sync_ids=["Jaw"], mouse_tracking=False)
    clone = live.clone(fps=15)
    assert not clone._tracking and clone.fps == 15
    assert clone.session().options["lip_sync_ids"] == ["Jaw"]
    assert clone._options["lip_sync_ids"] is not live._options["lip_sync_ids"]


@pytest.mark.skipif(not anim.available("spine", family="4.2"), reason="Needs Spine 4.2")
async def test_summon_mounted_spine_copies_skin_but_keeps_distinct_controls(displays):
    source = anim.Spine(anim.sample(), width=144, height=144, autoplay=False, animation="idle")
    async with await anim.summon(source) as first:
        source.set_skin("peach")
        await source.flush()
        async with await anim.summon(source) as second:
            assert source is first.player and source is not second.player
            assert source.renderer_pid != second.player.renderer_pid
            assert second.player.state["skin"] == "peach"
            second.player.set_skin("default")
            await second.player.flush()
            assert source.state["skin"] == "peach" and second.player.state["skin"] == "default"
        assert first.player.mounted and source.renderer_pid is not None
    assert not source.mounted and not desktop._active


async def test_failed_close_is_visible_to_all_waiters_and_callbacks(displays, monkeypatch):
    observed = []

    async def bad_close(win):
        win.releases += 1
        raise OSError("window still alive")

    monkeypatch.setattr(Window, "close", bad_close)
    pet = await anim.summon(
        anim.sample("gif"), autoplay=False, on_close=lambda p: observed.append(p.close_error)
    )
    results = await asyncio.gather(
        pet.close(), pet.wait_closed(), pet.close(), return_exceptions=True
    )
    for result in [*results, *observed]:
        assert isinstance(result, anim.PetCloseError)
        assert isinstance(result.errors[0], OSError)
    assert pet.closed and not pet.player.mounted and displays[0].releases == 1
    assert "window still alive" in pet.last_error
    with pytest.raises(anim.PetCloseError):
        await pet.close()
    assert displays[0].releases == 1


async def test_both_cleanup_errors_do_not_mask_body_failure(monkeypatch, displays):
    actor = anim.Gif(anim.sample("gif"), autoplay=False)
    pet = await anim.summon(actor)
    renderer = actor._active_session
    original = renderer._release

    def fail_renderer():
        original()
        raise OSError("renderer close failed")

    # Fail inside the cleanup that a late cancellation cannot interrupt.
    monkeypatch.setattr(renderer, "_release", fail_renderer)
    displays[0].exit_code = -6
    with pytest.raises(LookupError, match="application") as primary:
        async with pet:
            raise LookupError("application")
    assert "renderer close failed" in str(primary.value.__notes__)
    assert "code -6" in str(primary.value.__notes__)
    assert pet.closed and len(pet.close_error.errors) == 2
    assert displays[0].releases == 1 and not desktop._active


async def test_manager_lifecycle_names_and_groups(displays):
    removed = []
    async with anim.PetManager(on_close=lambda pet: removed.append(pet)) as pets:
        first, second = await asyncio.gather(
            pets.summon("alpha", anim.sample("gif"), visible=False),
            pets.summon("beta", anim.sample("apng")),
        )
        assert not first.visible and len(displays[0].frames) == 1
        assert second.visible and set(pets) == {"alpha", "beta"}
        assert pets["alpha"] is first and not pets.busy
        with pytest.raises(ValueError, match="already"):
            await pets.summon("alpha", anim.sample("gif"))
        with pytest.raises(ValueError, match="name"):
            await pets.summon("  ", anim.sample("gif"))
        pets.pause_all()
        assert all(pet.player.paused for pet in pets.values())
        await pets.show_all()
        await pets.hide_all()
        assert not any(pet.visible for pet in pets.values())
        await pets.show_all()
        pets.play_all()
        assert all(pet.visible and not pet.player.paused for pet in pets.values())
        displays[1].notify("close")
        await second.wait_closed()
        assert removed == [second] and list(pets) == ["alpha"]
        await pets.dismiss("alpha")
        await pets.close_all()
        assert removed == [second, first] and not pets
        await pets.summon("alpha", anim.sample("gif"))
    assert pets.closed and len(removed) == 3 and not desktop._active
    with pytest.raises(RuntimeError, match="closed"):
        await pets.summon("beta", anim.sample("gif"))
    await pets.close()


async def test_manager_cancels_pending_startup_and_reuses_name(displays, monkeypatch, tmp_path):
    start = asyncio.Event()
    original = Window.open

    async def block(win, settings):
        start.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(Window, "open", block)
    async with anim.PetManager() as pets:
        opening = asyncio.create_task(pets.summon("A", anim.sample("gif")))
        await start.wait()
        with pytest.raises(ValueError, match="already"):
            await pets.summon("A", anim.sample("gif"))
        with pytest.raises(RuntimeError, match="pending"):
            await pets.save(tmp_path / "bad.json")
        await asyncio.wait_for(asyncio.gather(pets.close_all(), pets.close_all()), 2)
        with pytest.raises(asyncio.CancelledError):
            await opening
        assert not pets.busy and not pets and displays[0].releases == 1
        monkeypatch.setattr(Window, "open", original)
        await pets.summon("A", anim.sample("gif"))
    assert displays[-1].releases == 1


async def test_manager_release_exceptions_and_outer_cancellation(displays, monkeypatch):
    started, proceed = asyncio.Event(), asyncio.Event()

    async def delayed(win):
        started.set()
        await proceed.wait()
        win.releases += 1
        if win is displays[0]:
            raise OSError("first window failed")

    monkeypatch.setattr(Window, "close", delayed)
    pets = anim.PetManager()
    for name in ("first", "second"):
        await pets.summon(name, anim.sample("gif"), autoplay=False)
    job = asyncio.create_task(pets.close_all())
    await started.wait()
    job.cancel()
    await asyncio.sleep(0)
    assert not job.done()
    proceed.set()
    with pytest.raises(ExceptionGroup) as errors:
        await job
    assert isinstance(errors.value.exceptions[0], anim.PetCloseError)
    assert "first" in str(errors.value.exceptions[0].__notes__)
    assert not pets and all(win.releases == 1 for win in displays)
    await pets.close()


async def test_portable_layout_save_restore_and_replace(displays, tmp_path):
    folder = tmp_path / "外部素材"
    folder.mkdir()
    external = folder / "picture.gif"
    external.write_bytes(anim.sample("gif").read_bytes())
    original = folder / "房间.json"
    actor = anim.Gif(
        external, width=144, height=128, pixel_ratio=1.25, autoplay=False, fps=18, speed=1.2
    )
    actor.set_view(1.2, 0.1, 0.2)
    async with anim.PetManager() as pets:
        pet = await pets.summon(
            "星",
            actor,
            x=44,
            y=96,
            scale=1.5,
            mode="desktop",
            mirror=True,
            draggable=False,
            click_through=True,
            opacity=0.8,
        )
        await pet.hide()
        settings = pet.settings
        await pets.summon("scout", anim.sample("aseprite"), autoplay=False)
        await pets.save(original)
        assert await pets.save(original) == original
        assert str(tmp_path) not in original.read_text(encoding="utf8")
        data = json.loads(original.read_bytes())["pets"]
        assert data[0]["source"] == {"path": "picture.gif"} and data[1]["source"] == {
            "sample": "aseprite"
        }
        assert "core" not in str(data) and "backend" not in str(data)
        with pytest.raises(ValueError, match="already"):
            await pets.restore(original)
        assert len(displays) == 2
        await pets.close_all()
        relocated = tmp_path / "moved"
        folder.rename(relocated)
        layout = relocated / original.name
        assert await pets.restore(layout) == ("星", "scout")
        new = pets["星"]
        assert new.settings == settings and not new.visible and new.player.paused
        assert new.player.speed == 1.2 and new.player.fps == 18
        assert new.player._view_transform == (1.2, 0.1, 0.2) and new.player._size == (180, 160)
        assert pets["scout"].visible and pets["scout"].player.paused
        await new.show()
        other = await pets.summon("other", anim.sample("gif"))
        await pets.restore(layout, replace=True)
        assert new.closed and not pets["星"].visible and pets["other"] is other
    assert not desktop._active and all(win.releases == 1 for win in displays)


async def test_layout_keeps_old_pets_and_rolls_back_failed_start(displays, tmp_path, monkeypatch):
    closed = []
    async with anim.PetManager(on_close=lambda pet: closed.append(pet)) as pets:
        for name in ("one", "two"):
            await pets.summon(name, anim.sample("gif"), autoplay=False)
        layout = await pets.save(tmp_path / "layout.json")
        before = dict(pets)
        original = Window.draw

        async def fail(win, frame):
            assert not win.settings.visible
            if len(displays) == 4 and win is displays[3]:
                raise OSError("bad second frame")
            await original(win, frame)

        monkeypatch.setattr(Window, "draw", fail)
        with pytest.raises(RuntimeError, match="bad second frame"):
            await pets.restore(layout, replace=True)
        assert dict(pets) == before and not closed
        assert all(w.releases == 1 for w in displays[2:]) and len(displays) == 4
    assert len(closed) == 2 and not desktop._active


def test_layout_keeps_model_options(tmp_path):
    from flet_anim.pet._profile import _export_options, _load_options

    wave = tmp_path / "wave.motion3.json"
    angry = tmp_path / "angry.exp3.json"
    wave.write_text("{}")
    angry.write_text("{}")
    live = anim.Live2D(
        tmp_path / "a.model3.json",
        shuffle="",
        expression=["Smile", "Wink"],
        extra_motions={"Wave": [wave]},
        extra_expressions={"Angry": angry},
        physics=False,
        mirrored=True,
    )
    saved = json.loads(json.dumps(_export_options(live, "live2d", tmp_path)))
    assert saved["extra_motions"] == {"Wave": ["wave.motion3.json"]}
    copy = anim.Live2D(tmp_path / "a.model3.json", **_load_options(tmp_path, "live2d", saved))
    assert copy._options == live._options and copy.mirrored
    rig = anim.Spine("b.json", skin=["a", "b"], default_mix=0.2, follow="aim", atlas=wave)
    saved = json.loads(json.dumps(_export_options(rig, "spine", tmp_path)))
    again = anim.Spine("b.json", **_load_options(tmp_path, "spine", saved))
    assert again._options == rig._options
    for bad in ({"skin": [1]}, {"default_mix": -1}, {"mirrored": 1}, {"follow": 3}):
        with pytest.raises(ValueError):
            _load_options(tmp_path, "spine", bad)


async def test_layout_never_supplies_code_or_overwrites_other_json(displays, tmp_path):
    async with anim.PetManager() as pets:
        await pets.summon("x", anim.sample("gif"))
        layout = await pets.save(tmp_path / "scene.json")
        good = layout.read_bytes()
        await pets.close_all()
        for key, value in (
            ("core", "evil.dll"),
            ("on_hit", "a.b"),
            ("width", True),
            ("autoplay", "yes"),
            ("mouse_tracking", True),
            ("fps", float("nan")),
        ):
            data = json.loads(good)
            data["pets"][0]["options"][key] = value
            layout.write_text(json.dumps(data), encoding="utf8")
            with pytest.raises(ValueError):
                await pets.restore(layout)
        for bad in ('{"version":1,"version":1}', "{}", "[]", '{"format":"other"}'):
            layout.write_text(bad, encoding="utf8")
            with pytest.raises(ValueError):
                await pets.save(layout)
            assert layout.read_text(encoding="utf8") == bad
        assert len(displays) == 1


@pytest.mark.parametrize(
    "sample",
    [
        "gif",
        "apng",
        "webp",
        "sequence",
        "sheet",
        "dragonbones",
        "aseprite",
        "lottie",
        "dotlottie",
        "tgs",
        "spine",
        "live2d",
    ],
)
async def test_layout_players_roundtrip(sample, tmp_path, displays):
    if sample in ("lottie", "dotlottie", "tgs") and not anim.available("lottie"):
        pytest.skip("Needs Lottie")
    if sample == "spine" and not anim.available("spine", family="4.2"):
        pytest.skip("Needs Spine 4.2")
    if sample == "live2d" and (not os.getenv("LIVE2D_MODEL") or not anim.available("live2d")):
        pytest.skip("Needs Live2D")
    path = os.environ["LIVE2D_MODEL"] if sample == "live2d" else anim.sample(sample)
    source = anim.Model.load(path) if sample in ("spine", "live2d") else path
    async with anim.PetManager() as pets:
        pet = await pets.summon(sample, source, width=128, height=128, autoplay=False)
        if sample == "spine":
            pet.player.set_skin("peach")
            pet.player.set_animation("wave")
            await pet.player.flush()
        if sample == "live2d":
            pet.player.set_auto_blink(False)
            await pet.player.flush()
        layout = await pets.save(tmp_path / "pets.json")
        await pets.close_all()
        await pets.restore(layout)
        actor = pets[sample].player
        assert actor.paused and actor.frames_rendered == 1 and actor.snapshot().getbbox()
        if sample == "spine":
            assert actor.state["animation"] == "wave" and actor.state["skin"] == "peach"
        if sample == "live2d":
            assert not actor.state["auto_blink"]


async def test_manager_self_join_rejected_before_publication_and_web_denied(displays):
    with pytest.raises(RuntimeError, match="web session"):
        anim.PetManager(SimpleNamespace(web=True))
    called = asyncio.Event()
    async with anim.PetManager() as pets:

        async def callback(event):
            with pytest.raises(RuntimeError, match="callback"):
                await pets.close()
            called.set()

        pet = await asyncio.wait_for(pets.summon("pet", anim.sample("gif"), on_ready=callback), 3)
        await asyncio.wait_for(called.wait(), 2)
        assert not pets.closed and not pet.closed
    assert not desktop._active


async def test_restore_cancelled_while_opening_one_window(displays, monkeypatch, tmp_path):
    original = Window.open
    entered = asyncio.Event()

    async def blocked(win, settings):
        if len(displays) == 4:
            entered.set()
            await asyncio.Event().wait()
        return await original(win, settings)

    async with anim.PetManager() as pets:
        for name in ("one", "two"):
            await pets.summon(name, anim.sample("gif"), autoplay=False)
        path = await pets.save(tmp_path / "layout.json")
        original_pets = dict(pets)
        monkeypatch.setattr(Window, "open", blocked)
        job = asyncio.create_task(pets.restore(path, replace=True))
        await asyncio.wait_for(entered.wait(), 3)
        job.cancel()
        with pytest.raises(asyncio.CancelledError):
            await job
        assert dict(pets) == original_pets and len(desktop._active) == 2 and not pets.busy
        assert all(w.releases == 1 for w in displays[2:])
    assert not desktop._active


@pytest.mark.skipif(not anim.available("spine", family="4.2"), reason="Needs Spine 4.2")
async def test_pet_region_response_and_restored_rules(displays, tmp_path):
    events = []
    actor = anim.Spine(anim.sample(), width=144, height=144, fit=0.8, autoplay=False, speed=0.25)
    actor.behavior.idle("idle").on_tap("slot-body", motion="wave", cooldown=3)
    actor.on_hit = events.append
    async with anim.PetManager() as pets:
        pet = await pets.summon("Lumi", actor)
        path = await pets.save(tmp_path / "pets.json")
        displays[0].notify("tap", 72, 72)
        await wait_for(lambda: len(events) == 1 and actor.state["animation"] == "wave")
        assert actor.state["queue"] == ["idle"] and events[0].data["bone"] == "body"
        await pets.restore(path, replace=True)
        new = pets["Lumi"].player
        assert pet.closed and new.paused and new.on_hit is None
        assert new.behavior.taps[0].target == "slot-body"
        displays[-1].notify("tap", 72, 72)
        await wait_for(lambda: new.state["animation"] == "wave")
        new.behavior.random_motion("wave", interval=(0.12, 0.12))
        new.set_animation("idle")
        new.pause()
        await new.flush()
        await asyncio.sleep(0.18)
        assert new.state["animation"] == "idle"
        await pets.hide_all()
        new.play()
        await asyncio.sleep(0.18)
        assert new.state["animation"] == "idle"
        await pets.show_all()
        await wait_for(lambda: new.state["animation"] == "wave")
        assert new.state["queue"] == ["idle"] and not new.last_error


@pytest.mark.skipif(not anim.available("spine", family="4.2"), reason="Needs Spine 4.2")
async def test_pet_survives_the_loss_of_its_renderer(displays, monkeypatch):
    from flet_anim.core import view

    monkeypatch.setattr(view, "_STABLE", 0.0)
    async with anim.PetManager() as pets:
        pet = await pets.summon("Lumi", anim.Spine(anim.sample(), width=96, height=96))
        player = pet.player
        player.set_skin("peach")
        await player.flush()
        pid = player.renderer_pid
        os.kill(pid, getattr(signal, "SIGKILL", signal.SIGTERM))
        await wait_for(
            lambda: player.renderer_pid not in (None, pid) and player.frames_rendered > 3
        )
        assert not pet.closed and pet.last_error is None and player.state["skin"] == "peach"
        # A second one in a row ends the pet with the reason.
        os.kill(player.renderer_pid, getattr(signal, "SIGKILL", signal.SIGTERM))
        await wait_for(lambda: pet.closed)
        assert "while playing" in str(pet.last_error)


@pytest.mark.parametrize("compact", [False, True])
async def test_pet_controller_does_not_own_lifetime(displays, compact):
    async with anim.PetManager() as pets:
        dock = anim.PetController(pets, compact=compact)
        assert not dock.visible and dock.current is None
        one = await pets.summon("Lumi", anim.sample("gif"), click_through=True)
        two = await pets.summon("Moon", anim.sample("apng"))
        assert dock.refresh() and dock.current is two
        dock.select("Lumi")
        assert dock.current is one and not dock.refresh()
        await dock.toggle()
        assert one.player.paused and not two.player.paused
        await dock.toggle_visibility()
        assert not one.visible and two.visible
        await dock.recover()
        assert one.visible and not one.settings.click_through
        await dock.dismiss()
        assert one.closed and dock.current is two
        with pytest.raises(KeyError):
            dock.select("Missing")
        await dock.close_all()
        assert two.closed and not dock.visible and not dock.manager.closed


@pytest.mark.skipif(not anim.available("spine", family="4.2"), reason="Needs Spine 4.2")
async def test_profile_during_one_shot_restores_idle(displays, tmp_path):
    async with anim.PetManager() as pets:
        pet = await pets.summon("Lumi", anim.Spine(anim.sample(), animation="idle", speed=0.25))
        pet.player.play_once("wave")
        frame = await pet.player.flush()
        assert frame.state["return_to"] == "idle" and frame.state["animation"] == "wave"
        dest = await pets.save(tmp_path / "pets.json")
        await pets.restore(dest, replace=True)
        assert pets["Lumi"].player.state["animation"] == "idle" and pets["Lumi"].player.loop


async def test_macos_companion_can_stream_without_window_show_event(monkeypatch):
    """Focus-only macOS events must not trigger an extra hide/show cycle."""
    from unittest.mock import AsyncMock

    from flet_anim.pet import _flet

    monkeypatch.setattr(_flet, "sys", SimpleNamespace(platform="darwin"))
    surface = _flet.FletWindow((128, 128), lambda *args: None)
    surface._options = anim.PetSettings(opacity=0.4)
    surface._placed.set()
    updates = []
    win = SimpleNamespace(wait_until_ready_to_show=AsyncMock())
    page = SimpleNamespace(
        window=win,
        app_visible=True,
        add=lambda _: None,
        update=lambda: updates.append((win.visible, win.opacity)),
    )
    await surface._connected(SimpleNamespace(page=page))
    await surface._ready
    stream = AsyncMock()
    monkeypatch.setattr(surface._image, "render_rgba", stream)
    frame = SimpleNamespace(width=2, height=2, pixels=bytes(16))
    for _ in range(3):
        await surface.draw(frame)
    assert not surface._mapped.is_set()
    assert updates[:2] == [(False, 0.4)] * 2 and set(updates[2:]) == {(True, 0.4)}
    win.wait_until_ready_to_show.assert_awaited_once()
    assert stream.await_count == 3
    await surface.apply(replace(surface._options, visible=False))
    assert updates[-1] == (True, 0)
    assert win.ignore_mouse_events
    await surface.apply(replace(surface._options, visible=True))
    assert updates[-1] == (True, 0.4)


async def test_unexpected_client_exit_zero_is_a_failure_even_while_hidden(displays):
    observed = []
    manager = anim.PetManager(on_close=lambda pet: observed.append(pet.last_error))
    async with manager:
        pet = await manager.summon("orbit", anim.sample("gif"), x=64, y=100)
        await pet.move_to(212, 170)
        await pet.hide()
        displays[0].exit_code = 0
        pet._post("exit", 0)
        with pytest.raises(anim.PetCloseError, match="unexpectedly.*status 0"):
            await asyncio.wait_for(pet.wait_closed(), timeout=2)
        assert observed == [pet.last_error] and pet.last_error
        assert pet.closed and pet.close_error and not manager
        assert not pet.player.mounted and displays[0].releases == 1
        with pytest.raises(anim.PetCloseError):
            await pet.close()


async def test_requested_close_supersedes_exit_notification(displays):
    pet = await anim.summon(anim.sample("gif"))
    pet._post("close")
    pet._post("exit", 0)
    await asyncio.wait_for(pet.wait_closed(), timeout=2)
    assert pet.closed and not pet.close_error and not pet.last_error
    assert displays[0].releases == 1


async def test_layout_saved_through_directory_alias_uses_physical_parent(tmp_path, displays):
    # macOS exposes /private/var under /var. The two paths have different
    # depths. Place the asset outside both to exercise every ".." segment.
    real = tmp_path / "private" / "var"
    (real / "folders").mkdir(parents=True)
    alias = tmp_path / "var"
    try:
        alias.symlink_to(real, target_is_directory=True)
    except OSError as exc:
        if sys.platform == "win32" and exc.winerror == 1314:
            pytest.skip("Creating directory symlinks requires Windows Developer Mode")
        raise
    user_files = tmp_path / "Users"
    user_files.mkdir()
    image = user_files / "orbit.gif"
    image.write_bytes(anim.sample("gif").read_bytes())
    layout = alias / "folders" / "room.json"
    async with anim.PetManager() as pets:
        original = await pets.summon("orbit", image, x=212, y=170, visible=False)
        assert await pets.save(layout) == layout
        reference = json.loads(layout.read_bytes())["pets"][0]["source"]["path"]
        assert reference == "../../../Users/orbit.gif"
        for location in (layout, real / "folders" / "room.json"):
            assert await pets.restore(location, replace=True) == ("orbit",)
            new = pets["orbit"]
            assert original.closed and new is not original and not new.visible
            assert new.player.src == str(image.resolve())
            assert (new.settings.x, new.settings.y) == (212, 170)
            original = new
    assert not desktop._active


async def test_mac_automatic_corner_zoom_does_not_overhang_or_drift(
    displays, monkeypatch, tmp_path
):
    monkeypatch.setattr(desktop, "sys", SimpleNamespace(platform="darwin"))
    async with anim.PetManager() as pets:
        pet = await pets.summon("orbit", anim.sample("gif"), width=320, height=320, scale=0.6)
        # A 192 point window at the bottom-right of a 1024 point display.
        pet._handle("move", 832, 514)
        for scale in (0.85, 0.6, 0.85):
            await pet.configure(scale=scale)
            x, y = pet.settings.x, pet.settings.y
            w, h = pet.size
            assert (x + w, y + h) == (1000, 682)
        assert (pet.settings.x, pet.settings.y) == (728, 410)
        saved = await pets.save(tmp_path / "room.json")
        await pets.restore(saved, replace=True)
        restored = pets["orbit"]
        assert restored is not pet and pet.closed
        assert restored.size == (272, 272)
        assert (restored.settings.x, restored.settings.y) == (728, 410)


@pytest.mark.parametrize("manual", ["api", "drag"])
async def test_mac_manual_position_retains_bottom_center_when_zooming(
    displays, monkeypatch, manual
):
    monkeypatch.setattr(desktop, "sys", SimpleNamespace(platform="darwin"))
    async with await anim.summon(anim.sample("gif"), width=320, height=320, scale=0.6) as pet:
        pet._handle("move", 832, 514)
        if manual == "api":
            await pet.move_to(212, 170)
        else:
            pet._handle("drag_start", 0, 0)
            pet._handle("move", 212, 170)
        await pet.configure(scale=0.85)
        assert (pet.settings.x, pet.settings.y) == (172, 90)
