"""Public behavior of playback sessions, cancellation, events and reloads."""

import asyncio
import json
import multiprocessing as mp
import os
import signal
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from PIL import Image

import flet_anim as anim
from flet_anim.core.session import describe_load, wait_awake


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


def test_damaged_files_are_named_instead_of_raw_parser_errors(tmp_path):
    for error in (KeyError("skin"), IndexError("index out of range"), AttributeError("get")):
        text = describe_load(error, tmp_path / "actor.json")
        assert text.startswith("Could not load actor.json") and type(error).__name__ in text
    # Messages that already explain the problem stay as they are.
    assert (
        describe_load(ValueError("No animation"), "a.json") == "Could not load a.json: No animation"
    )
    assert "missing.png" in describe_load(FileNotFoundError(2, "Not found", "missing.png"), "a")


async def test_damaged_animation_reports_its_name(tmp_path):
    path = tmp_path / "broken.gif"
    path.write_bytes(anim.sample("gif").read_bytes()[:13017])
    with pytest.raises(anim.RenderError, match="Could not load broken.gif"):
        async with anim.Gif(path, width=16, height=16).session():
            pass


@pytest.mark.skipif(not anim.available("spine", family="4.2"), reason="Needs Spine 4.2")
async def test_renderer_exit_names_the_model_and_the_next_step():
    async with anim.Spine(anim.sample(), width=32, height=32).session() as session:
        await session.frame()
        os.kill(session.pid, getattr(signal, "SIGKILL", signal.SIGTERM))
        with pytest.raises(anim.RenderError, match=r"while playing lumi.json \(.*reload\(\)"):
            await session.frame(0.1)


async def test_system_sleep_does_not_expire_a_pending_answer(monkeypatch):
    """The Windows clock includes suspended time. The answer follows the wakeup."""
    loop = asyncio.get_running_loop()
    clock, asleep = loop.time, 0.0
    monkeypatch.setattr(loop, "time", lambda: clock() + asleep)
    answer = loop.create_future()
    waiting = asyncio.create_task(wait_awake(answer, 30))
    await asyncio.sleep(0.05)
    asleep = 8 * 3600
    await asyncio.sleep(0.05)
    assert not waiting.done()
    answer.set_result("ready")
    assert await waiting == "ready"

    with pytest.raises(TimeoutError):
        await wait_awake(loop.create_future(), 0.05)
    abandoned = loop.create_future()
    waiting = asyncio.create_task(wait_awake(abandoned, 30))
    await asyncio.sleep(0)
    waiting.cancel()
    with pytest.raises(asyncio.CancelledError):
        await waiting
    assert abandoned.cancelled()


@pytest.mark.parametrize(
    "command,name,content,expected",
    [
        ("inspect", "bad.json", b"not a model", "not valid JSON"),
        ("inspect", "zero.gif", b"", "Could not load zero.gif"),
        ("models", "a.json", b"{}", "Expected a folder"),
    ],
)
def test_command_line_ends_tidily_on_unusable_files(
    tmp_path, monkeypatch, capsys, command, name, content, expected
):
    from flet_anim.__main__ import main

    path = tmp_path / name
    path.write_bytes(content)
    monkeypatch.setattr("sys.argv", ["flet-anim", command, str(path)])
    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code and expected in capsys.readouterr().err


def test_command_line_escapes_names_the_console_cannot_show(tmp_path):
    path = tmp_path / "rig.json"
    skeleton = {"skeleton": {"spine": "4.2.0"}, "bones": [{"name": "\u2665 hand"}]}
    path.write_text(json.dumps(skeleton), encoding="utf-8")
    run = subprocess.run(
        [sys.executable, "-m", "flet_anim", "inspect", str(path), "--tree"],
        capture_output=True,
        env={**os.environ, "PYTHONIOENCODING": "gbk"},
        timeout=60,
    )
    assert run.returncode == 0, run.stderr
    assert b"\\u2665 hand" in run.stdout


async def test_busy_application_threads_do_not_stop_a_renderer():
    pytest.importorskip("rlottie_python")
    loop = asyncio.get_running_loop()
    release = threading.Event()
    with ThreadPoolExecutor(1) as shared:
        loop.set_default_executor(shared)
        async with anim.Lottie(anim.sample("lottie"), width=32, height=32).session() as session:
            job = asyncio.create_task(asyncio.to_thread(release.wait, 30))
            try:
                await asyncio.sleep(0.05)
                async with asyncio.timeout(10):
                    await session.frame(0.1)
                    await session.close()
            finally:
                release.set()
                await job


@pytest.mark.parametrize("failure", [ValueError("simulated"), asyncio.CancelledError()])
async def test_failing_handlers_do_not_end_playback(caplog, failure):
    class Output:
        def __init__(self):
            self.loop = asyncio.get_running_loop()
            self.showing = asyncio.Event()
            self.showing.set()

        async def present(self, frame):
            pass

        def playback_ended(self, error):
            pytest.fail(f"Playback ended: {error}")

    async def observe(event):
        raise failure

    view = anim.Gif(anim.sample("gif"), width=16, height=16, on_ready=observe)
    output = Output()
    view._attach_output(output)
    try:
        for _ in range(3):
            await view.flush(timeout=10)
    finally:
        output.playback_ended = lambda error: None
        view._detach_output(output)
        await view.wait_closed()
    assert type(failure).__name__ in view.last_error
    # The log names the line of the application.
    assert "in observe" in caplog.text


async def test_an_ended_iterator_does_not_leave_the_caller_waiting():
    from flet_anim.core._threads import in_thread

    with pytest.raises(RuntimeError, match="ended unexpectedly"):
        await asyncio.wait_for(in_thread(next, iter(())), 10)
