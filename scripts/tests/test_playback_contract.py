"""Playback timing, shared-state invariants and release tests across backends."""

import asyncio
import time

import pytest
from PIL import Image

import flet_anim as anim
from flet_anim.spine.platforms import check_library, native_tag
from flet_anim.spine.runtime import PINS


@pytest.mark.parametrize("fps", [1, 2])
async def test_low_fps_keeps_real_time(fps, monkeypatch):
    player = anim.Player(anim.sample("sheet"), width=80, height=80, fps=fps)
    drawn = asyncio.Event()

    async def accept(*args, **kwargs):
        drawn.set()

    monkeypatch.setattr(player._image, "render_rgba", accept)
    task = asyncio.create_task(player._run(0))
    try:
        await asyncio.wait_for(drawn.wait(), 3)
        before = time.perf_counter()
        drawn.clear()
        await asyncio.wait_for(drawn.wait(), 3)
        elapsed = time.perf_counter() - before
        timeline = player.current_time + player.duration * player.iterations
        assert timeline >= 0.8 / fps
        assert timeline == pytest.approx(elapsed, abs=0.18)
    finally:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task


async def test_hidden_player_does_not_upload_or_advance(monkeypatch):
    visible = asyncio.Event()
    player = anim.Gif(anim.sample("gif"), visible=False)

    async def accept(*args, **kwargs):
        visible.set()

    monkeypatch.setattr(player._image, "render_rgba", accept)
    task = asyncio.create_task(player._run(0))
    try:
        await asyncio.sleep(0.12)
        assert not visible.is_set() and player.frames_rendered == 0
        player.visible = True
        await asyncio.wait_for(visible.wait(), 2)
        assert player.current_time == 0
    finally:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task


async def test_seek_is_not_playback_and_multi_loop_delivery():
    async with anim.Player(anim.sample("sequence"), frame_rate=24).session() as session:
        state = (await session.frame(0, ("seek", 4.25))).state
        assert state["time"] == pytest.approx(0.25)
        assert state["iterations"] == 0 and state["loops_crossed"] == 0
        state = (await session.frame(3.81)).state
        assert state["iterations"] == 4 and state["loops_crossed"] == 4
        state = (await session.frame(0.11)).state
        assert state["iterations"] == 4 and state["loops_crossed"] == 0
        state = (await session.frame(0, ("restart",))).state
        assert state["iterations"] == 0


@pytest.mark.parametrize("extension", ["gif", "apng", "webp"])
@pytest.mark.parametrize("repeat", [True, False])
async def test_export_round_trip(tmp_path, extension, repeat):
    player = anim.Player(anim.sample("gif"), width=68, height=68, loop=repeat)
    output = await player.export(tmp_path / f"loop.{extension}", speed=1.5, fps=24)
    with Image.open(output) as image:
        assert image.info.get("loop") == (0 if repeat else None if extension == "gif" else 1)
        total = 0
        for i in range(image.n_frames):
            image.seek(i)
            image.load()
            total += image.info["duration"]
        assert total == pytest.approx(960, abs=10 if extension == "gif" else 1)


@pytest.mark.parametrize("extension", ["gif", "apng", "webp"])
@pytest.mark.parametrize("fps", [60, 120])
async def test_fast_exports_keep_their_speed_in_browsers(tmp_path, extension, fps):
    player = anim.Player(anim.sample("dragonbones"), width=32, height=32)
    output = await player.export(tmp_path / f"fast.{extension}", duration=0.5, fps=fps)
    times = []
    with Image.open(output) as image:
        for i in range(image.n_frames):
            image.seek(i)
            image.load()
            times.append(image.info["duration"])
    # Browsers show frames of 10 ms or less for 100 ms.
    assert min(times) > 10 and sum(times) == pytest.approx(500, abs=1)


def test_platform_tags_and_mismatched_files(tmp_path, monkeypatch):
    monkeypatch.delenv("MACOSX_DEPLOYMENT_TARGET", raising=False)
    assert native_tag("darwin", "arm64") == "macosx_14_0_arm64"
    assert native_tag("darwin", "x86_64") == "macosx_14_0_x86_64"
    assert native_tag("linux", "aarch64") == "linux_aarch64"
    assert native_tag("linux", "x86_64") == "linux_x86_64"
    assert native_tag("win32", "AMD64") == "win_amd64"
    with pytest.raises(RuntimeError):
        native_tag("win32", "arm64")
    fake = tmp_path / "wrong.dylib"
    fake.write_bytes(b"\xcf\xfa\xed\xfe\x0c\x00\x00\x01" + bytes(60))
    check_library(fake, "darwin", "arm64")
    with pytest.raises(RuntimeError):
        check_library(fake, "darwin", "x86_64")
    with pytest.raises(RuntimeError):
        check_library(fake, "linux", "arm64")


def test_overlay_validation():
    view = anim.Spine(anim.sample())
    with pytest.raises(ValueError):
        view.set_overlay(0, "idle")
    with pytest.raises(ValueError):
        view.set_overlay(1, "wave", alpha=2)
    with pytest.raises(ValueError):
        view.queue_animation("wave", mix=-1)


@pytest.mark.parametrize("family", list(PINS))
async def test_spine_tracks_queue_and_mix(tmp_path, family, assert_same_pose):
    from examples.make_sample import generate

    if not anim.available("spine", family=family):
        pytest.skip(f"Needs Spine {family}")
    ctrl = anim.Spine(generate(tmp_path, family), width=200, height=200)
    async with ctrl.session() as session:
        t = session.info["animations"]["idle"]
        before = await session.frame(t - 0.4, ("queue", "wave", False, 0.2))
        assert before.state["animation"] == "idle" and before.state["queue"] == ["wave"]
        fade = await session.frame(0.3)
        assert fade.state["animation"] == "wave" and fade.state["time"] == pytest.approx(
            0.1, abs=0.001
        )
        assert fade.state["queue"] == []
        assert fade.events == [
            ["animation_change", {"previous": "idle", "animation": "wave", "mix": 0.2}]
        ]
        assert fade.state["loop"] is False
        base = await session.frame(0.3)
        with_overlay = await session.frame(0, ("overlay", 1, "idle", True, 0, 0.7))
        assert (
            with_overlay.state["overlays"] == {"1": "idle"} and with_overlay.pixels != base.pixels
        )
        no_overlay = await session.frame(0, ("overlay", 1, None, False, 0, 1))
        assert no_overlay.state["overlays"] == {}
        assert_same_pose(no_overlay, base)
        failure = await session.frame(0, ("animation", "missing", True))
        assert failure.state["loop"] is False and failure.events[0][0] == "error"
        await session.frame(0, ("queue", "idle", True, 0.1), ("clear_queue",))
        done = await session.frame(2)
        assert done.state["completed"] and done.state["animation"] == "wave"


@pytest.mark.parametrize("fmt", ["spine", "lottie"])
async def test_odd_frame_buffer_size(fmt):
    if not anim.available(fmt):
        pytest.skip(f"Install the {fmt} backend")
    async with anim.Player(anim.sample(fmt), width=137, height=113).session() as session:
        frame = await session.frame(0.1)
        assert len(frame.pixels) == 137 * 113 * 4 and frame.image().getbbox()


@pytest.mark.parametrize("family", list(PINS))
async def test_paused_spine_scrub_completes_mix_without_advancing_queue(
    tmp_path, family, assert_same_pose
):
    from examples.make_sample import generate

    if not anim.available("spine", family=family):
        pytest.skip(f"Needs Spine {family}")
    actor = anim.Spine(generate(tmp_path, family), width=160, height=160)
    async with actor.session() as session:
        await session.frame(0, ("animation", "wave", False))
        expected = [await session.frame(0, ("seek", t)) for t in (0.1, 0.4, 0.8)]
        assert len({frame.pixels for frame in expected}) == 3
        await session.frame(0.25, ("animation", "idle", True))
        await session.frame(0, ("one_shot", "wave", "idle", 0.12))
        for t, reference in zip((0.1, 0.4, 0.8), expected, strict=True):
            frame = await session.frame(0, ("seek", t))
            assert_same_pose(frame, reference)
            assert not frame.events and not frame.state["completed"]
            assert frame.state["queue"] == ["idle"] and frame.state["animation"] == "wave"
        duration = frame.state["duration"]
        last = await session.frame(0, ("seek", duration))
        assert last.state["time"] == pytest.approx(duration)
        assert not last.state["completed"] and last.state["queue"] == ["idle"]
        assert (await session.frame(0)).state["animation"] == "wave"
        resumed = await session.frame(0.03)
        assert resumed.state["animation"] == "idle" and not resumed.state["queue"]
        assert [kind for kind, _ in resumed.events] == ["animation_change"]
        await session.frame(
            0.04, ("overlay", 1, "idle", True, 0, 0.45), ("animation", "wave", True, 0.6)
        )
        seek = await session.frame(0, ("seek", 0.52))
        assert seek.state["overlays"] == {"1": "idle"}
        assert (await session.frame(0, ("seek", 0.93))).pixels != seek.pixels
        reference = await session.frame(0, ("animation", "wave", True), ("seek", 0.52))
        assert_same_pose(seek, reference)


async def test_rejected_command_keeps_the_renderer_alive():
    """One bad request is reported. It must not end playback."""
    view = anim.Gif(anim.sample("gif"), width=32, height=32)
    with pytest.raises(ValueError, match="animation accepts only finite"):
        view._send("animation", float("nan"), True)
    assert view._take_commands() == []
    async with view.session() as session:
        for command in (("animation", ["tag"], True), ("seek", "soon"), ("seek",), ("unknown", 1)):
            frame = await session.frame(0.05, command)
            assert [name for name, _ in frame.events] == ["error"]
            assert frame.events[0][1]
        assert not (await session.frame(0.05)).events


def test_pose_comparison_allows_rounding_only(assert_same_pose):
    def frame(*values):
        return anim.Frame(8, 8, bytes(values).ljust(256, b"\x64"), {}, [])

    plain = frame()
    assert_same_pose(frame(0x65, 0x63), plain)
    with pytest.raises(pytest.fail.Exception, match="changed 1 values"):
        assert_same_pose(frame(0x66), plain)
    with pytest.raises(pytest.fail.Exception, match="changed 9 values"):
        assert_same_pose(frame(*[0x65] * 9), plain)
