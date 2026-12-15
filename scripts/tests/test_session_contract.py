"""Public behavior of playback sessions, cancellation, events and reloads."""

import asyncio
import multiprocessing as mp

import pytest
from PIL import Image

import flet_anim as anim


@pytest.mark.parametrize("kind", ["gif", "spine", "lottie"])
async def test_structural_errors_leave_session_usable(kind):
    if not anim.available(kind):
        pytest.skip(f"Needs {kind}")
    view = anim.Player(anim.sample(kind), width=76, height=84)
    async with view.session() as s:
        initial = await s.frame()
        for bad in (
            (),
            ("", 2),
            ("view", 0, 0, 0),
            ("hit", 0),
            ("drag", 1, "bad"),
            ("seek", float("nan")),
            ("extra", object()),
        ):
            with pytest.raises(ValueError):
                await s.frame(0.1, bad)
        pose = await s.frame()
        assert pose.state["time"] == initial.state["time"]
        error = await s.frame(0.1, ("unknown",))
        assert error.events[0][0] == "error"
        assert (await s.frame(0.2)).image().getbbox()
    assert s.pid is None
    with pytest.raises(anim.RenderError):
        await s.frame()


async def test_reloading_sequence_keeps_explicit_order(tmp_path):
    a, b = tmp_path / "a.png", tmp_path / "b.png"
    Image.new("RGBA", (8, 8), "red").save(a)
    Image.new("RGBA", (8, 8), "blue").save(b)
    view = anim.ImageSequence([a, b], width=8, height=8)
    view.reload([b, a])
    view.reload()
    with pytest.raises(ValueError):
        view.reload([])
    async with view.session() as s:
        first = (await s.frame()).image().getpixel((4, 4))
        assert first == (0, 0, 255, 255)
    view.reload(tmp_path)
    async with view.session() as s:
        assert (await s.frame()).image().getpixel((4, 4)) == (255, 0, 0, 255)


async def test_callbacks_snapshots_and_command_recovery(monkeypatch):
    events = []
    first = asyncio.Event()

    async def ready(e):
        events.append(e.name)
        e.data.clear()
        first.set()
        raise RuntimeError("simulated app error")

    def error(e):
        events.append((e.name, e.data))

    async def upload(*args, **kwargs):
        pass

    view = anim.Gif(anim.sample("gif"), autoplay=False, on_ready=ready, on_error=error)
    monkeypatch.setattr(view._image, "render_rgba", upload)
    task = asyncio.create_task(view._run(0))
    try:
        await asyncio.wait_for(first.wait(), 2)
        assert events == ["ready", ("error", "on_ready: RuntimeError: simulated app error")]
        assert view.info["format"] == "GIF"
        view.set_animation("unknown")
        frame = await view.flush(timeout=2)
        assert frame.events and frame.events[0][0] == "error" and view.last_error
        view.seek(0.2)
        snapshot = await view.flush(timeout=2)
        assert view.last_error is None
        snapshot.state["time"] = -1
        view.state.clear()
        view.info.clear()
        assert view.current_time == pytest.approx(0.2) and view.info["format"] == "GIF"
    finally:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task


@pytest.mark.parametrize("kind", ["gif", "spine", "lottie"])
async def test_concurrent_close_waits_for_resource_release(kind):
    if not anim.available(kind):
        pytest.skip(f"Needs {kind}")
    session = anim.Player(anim.sample(kind), width=100, height=82).session()
    await session.__aenter__()
    pid = session.pid
    await session.frame(0.1)
    first = asyncio.create_task(session.close())
    await asyncio.sleep(0)
    first.cancel()
    await asyncio.gather(first, return_exceptions=True)
    await asyncio.gather(session.close(), session.close())
    assert session.pid is None
    if pid:
        assert pid not in {p.pid for p in mp.active_children()}
    with pytest.raises(RuntimeError, match="new session"):
        async with session:
            pass


async def test_export_tiny_speed_fails_before_allocating(tmp_path):
    output = tmp_path / "too-long.gif"
    with pytest.raises(ValueError, match="exceeds"):
        await anim.Gif(anim.sample("gif"), width=32, height=32).export(output, speed=1e-310)
    assert not output.exists()


async def test_metadata_survives_clip_selection():
    async with anim.Aseprite(anim.sample("aseprite")).session() as s:
        name = next(iter(s.info["animations"]))
        metadata = dict(s.info)
        pose = await s.frame(0, ("animation", name, False))
        assert pose.state["animation"] == name
        assert s.info["format"] == metadata["format"]
        assert s.info["size"] == metadata["size"]


async def test_cancellation_during_exit_waits_for_teardown(monkeypatch):
    session = anim.RenderSession("flet_anim.spine.renderer", {}, 16, 16)
    entered = asyncio.Event()
    release = asyncio.Event()
    finished = asyncio.Event()

    async def delayed_release():
        entered.set()
        await release.wait()
        finished.set()

    monkeypatch.setattr(session, "_release", delayed_release)
    task = asyncio.create_task(session.__aexit__(None, None, None))
    await asyncio.wait_for(entered.wait(), 2)
    for _ in range(2):
        task.cancel()
        await asyncio.sleep(0)
        assert not task.done()
    release.set()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert finished.is_set()
    await session.close()
