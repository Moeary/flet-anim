"""Lifecycle and process-local checks. No network or external models."""

import asyncio
from types import SimpleNamespace

import pytest

import flet_anim as anim
from flet_anim.live2d import build, runtime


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


def test_compatibility_build_inputs_checked_before_use(tmp_path):
    with pytest.raises(FileNotFoundError):
        build.fetch(tmp_path, build.ARCHIVE, True)
    (tmp_path / build.ARCHIVE).write_bytes(b"damaged")
    with pytest.raises(ValueError, match="SHA256"):
        build.fetch(tmp_path, build.ARCHIVE, True)


def test_legacy_gl_guard(monkeypatch):
    monkeypatch.setattr(runtime, "sys", SimpleNamespace(platform="linux"))
    monkeypatch.setattr(runtime, "local_package", lambda: None)
    surface = SimpleNamespace(describe=lambda: {"opengl": "3.3 (Compatibility Profile)"})
    events = []
    sdk = SimpleNamespace(
        __version__="1.1.1",
        glInit=lambda: events.append("start"),
        glRelease=lambda: events.append("stop"),
    )
    with pytest.raises(RuntimeError, match="build-live2d"), runtime.open_graphics(sdk, surface):
        pass
    assert not events
    monkeypatch.setattr(runtime, "local_package", lambda: True)
    with runtime.open_graphics(sdk, surface):
        assert events == ["start"]
    assert events == ["start", "stop"]


def test_compatibility_sdk_resolution(tmp_path, monkeypatch):
    monkeypatch.setattr(runtime, "sys", SimpleNamespace(platform="darwin"))
    monkeypatch.setattr(runtime, "platform", SimpleNamespace(machine=lambda: "x86_64"))
    monkeypatch.setenv("FLET_ANIM_LIVE2D_HOME", str(tmp_path))
    monkeypatch.delenv("FLET_ANIM_LIVE2D_STOCK", raising=False)
    assert not runtime.sdk_installed()
    package = tmp_path / "live2d"
    package.mkdir()
    (package / "__init__.py").touch()
    assert not runtime.sdk_installed()
    (package / "_live2d.so").touch()
    assert runtime.local_package() == package and runtime.sdk_installed()
    monkeypatch.setenv("FLET_ANIM_LIVE2D_STOCK", "1")
    assert not runtime.sdk_installed()
