"""Lifecycle and process-local checks. No network or external models."""

import asyncio

import pytest

import flet_anim as anim


async def test_flush_after_paused_seek(monkeypatch):
    player = anim.Gif(anim.sample("gif"), autoplay=False, fps=1)
    notified = asyncio.Event()
    captured = []

    async def upload(width, height, pixels, **kwargs):
        captured.append(pixels)
        notified.set()

    with pytest.raises(RuntimeError, match="Mount"):
        await player.flush()
    with pytest.raises(ValueError, match="timeout"):
        await player.flush(timeout=0)
    monkeypatch.setattr(player._image, "render_rgba", upload)
    task = asyncio.create_task(player._run(0))
    try:
        await asyncio.wait_for(notified.wait(), 2)
        player.seek(0.48)
        a, b = await asyncio.gather(player.flush(timeout=2), player.flush(timeout=2))
        assert a.pixels == b.pixels == captured[-1] != captured[0]
        assert a.state["time"] == pytest.approx(0.48)
        assert player.paused
        player.visible = False
        with pytest.raises(TimeoutError):
            await player.flush(timeout=0.1)
        assert not player._waiters
        player.visible = True
        player.seek(0)
        assert (await player.flush(timeout=2)).pixels == captured[0]
    finally:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task


async def test_flush_unblocks_on_render_failure_and_disallows_reentry(monkeypatch):
    ready = asyncio.Event()

    async def upload(*args, **kwargs):
        if ready.is_set():
            raise RuntimeError("simulated upload failure")

    async def on_ready(event):
        with pytest.raises(RuntimeError, match="callback"):
            await event.control.flush(timeout=1)
        ready.set()

    player = anim.Gif(anim.sample("gif"), autoplay=False, on_ready=on_ready)
    monkeypatch.setattr(player._image, "render_rgba", upload)
    task = asyncio.create_task(player._run(0))
    await asyncio.wait_for(ready.wait(), 2)
    player.seek(0.35)
    with pytest.raises(RuntimeError, match="simulated upload failure"):
        await player.flush(timeout=2)
    await task
    assert not player._waiters


async def test_flush_cancel_during_unmount(monkeypatch):
    player = anim.Gif(anim.sample("gif"), visible=False)
    player._task = asyncio.create_task(player._run(0))
    waiting = asyncio.create_task(player.flush(timeout=1))
    await asyncio.sleep(0)
    task = player._task
    player._stop()
    with pytest.raises(RuntimeError, match="Playback ended"):
        await waiting
    with pytest.raises(asyncio.CancelledError):
        await task
