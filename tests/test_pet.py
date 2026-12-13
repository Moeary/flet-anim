"""Contracts shared by native pets, including headless lifecycle and pointer tests."""

import asyncio
import json
import math
import os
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
        x, y = position((0, 0, 1280, 720), config.size(self.logical), config.x, config.y)
        self.settings = replace(config, x=x, y=y)
        return self.settings

    async def close(self):
        self.releases += 1


@pytest.fixture
def displays(monkeypatch):
    hosts = []

    def create(backend, size, notify):
        hosts.append(Window(size, notify))
        return hosts[-1]

    monkeypatch.setattr(desktop, "_surface", create)
    return hosts


async def wait_for(test):
    async with asyncio.timeout(5):
        while not test():
            await asyncio.sleep(0.01)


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
        {"mode": "wallpaper"},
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
        ("live2d", "model", "legacy"),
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
    original = renderer.close

    async def fail_renderer():
        await original()
        raise OSError("renderer close failed")

    monkeypatch.setattr(renderer, "close", fail_renderer)
    displays[0].exit_code = -6
    with pytest.raises(LookupError, match="application") as primary:
        async with pet:
            raise LookupError("application")
    assert "renderer close failed" in str(primary.value.__notes__)
    assert "code -6" in str(primary.value.__notes__)
    assert pet.closed and len(pet.close_error.errors) == 2
    assert displays[0].releases == 1 and not desktop._active
