import asyncio
from types import SimpleNamespace

import flet as ft
import pytest

from flet_anim import Live2D, Spine
from flet_anim.core import Frame, RenderError
from flet_anim.core.view import _emit


@pytest.mark.parametrize(
    "kwargs",
    [
        {"width": 0},
        {"height": -1},
        {"fps": 0},
        {"speed": float("nan")},
        {"pixel_ratio": -1},
        {"width": 2100, "pixel_ratio": 2},
    ],
)
def test_invalid_layout(kwargs):
    with pytest.raises(ValueError):
        Live2D("a.json", **kwargs)


def test_control_structure_and_lazy_state():
    s = Spine("a.skel")
    assert isinstance(s, ft.Container)
    assert isinstance(s.content, ft.RawImage)
    assert isinstance(Live2D("a.json", mouse_tracking=False).content, ft.RawImage)
    assert s.renderer_pid is None and s.frames_rendered == 0
    s.pause()
    assert s.paused
    s.resume()
    assert not s.paused
    s.set_animation("walk")
    s.set_skin("blue")
    s.seek(0.25)
    s.set_slot_visible("nose", False)
    assert s._take_commands() == [
        ("animation", "walk", True),
        ("skin", "blue"),
        ("seek", 0.25),
        ("slot", "nose", False),
    ]
    s.reload("b.json")
    assert s.src.endswith("b.json")
    with pytest.raises(ValueError):
        s.seek(-1)
    with pytest.raises(ValueError):
        s.set_view(0)


def test_hidpi_input_and_event_coalescing():
    w = Live2D("a.json", width=300, height=200, pixel_ratio=2, on_hit=lambda e: None)
    assert isinstance(w.content, ft.GestureDetector)
    assert (w.session().width, w.session().height) == (600, 400)

    def p(x, y):
        return SimpleNamespace(local_position=ft.Offset(x, y))

    w.content.on_size_change(SimpleNamespace(width=500, height=200))
    w.content.on_tap_up(p(50, 10))  # letterbox
    w.content.on_tap_up(p(250, 100))
    for i in range(100):
        w.content.on_hover(p(100 + i, 0))
        w.set_parameter("eyes", i)
    assert w._take_commands() == [("hit", 300, 200), ("drag", 198, 0), ("parameter", "eyes", 99)]
    w.play_motion("Tap", 1, loop=True)
    w.set_expression("smile")
    w.set_view(1.2)
    assert w._take_commands() == [
        ("motion", "Tap", 1, True),
        ("expression", "smile"),
        ("view", 1.2, 0, 0),
    ]
    with pytest.raises(ValueError):
        w.set_parameter("eyes", float("inf"))


async def test_sync_and_async_event_handlers():
    events = []
    s = Spine("a.skel")

    async def callback(e):
        events.append(e.control)

    await _emit(callback, s, {})
    await _emit(lambda e: events.append(e.data), s, "hello")
    assert events == [s, "hello"]


async def test_closed_and_invalid_session():
    s = Spine("a.skel").session()
    with pytest.raises(ValueError):
        await s.frame(-0.001)
    with pytest.raises(RenderError):
        await s.frame(0)
    await s.close()


def test_premultiplied_frame_conversion():
    frame = Frame(1, 1, bytes([128, 0, 0, 128]), {}, [])
    assert frame.image().getpixel((0, 0)) == (255, 0, 0, 128)


async def test_pacing_paused_start_and_error_dispatch(monkeypatch):
    order = []
    first = asyncio.Event()
    second = asyncio.Event()
    model = Spine(
        "x",
        autoplay=False,
        on_ready=lambda e: order.append(e.data),
        on_error=lambda e: order.append(e.data),
    )

    class Fake:
        pid = 15
        info = {"test": True}

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            order.append("closed")

        async def frame(self, dt, *commands):
            assert dt == 0
            errors = [["error", "bad animation"]] if commands else []
            return Frame(1, 1, b"1234", {}, errors)

    async def render(*args, **opts):
        (first if not first.is_set() else second).set()

    monkeypatch.setattr(model, "session", Fake)
    monkeypatch.setattr(model._image, "render_rgba", render)
    task = asyncio.create_task(model._run(0))
    await asyncio.wait_for(first.wait(), 1)
    await asyncio.sleep(0.08)
    assert model.frames_rendered == 1
    model.set_animation("bad")
    await asyncio.wait_for(second.wait(), 1)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert order == [Fake.info, "bad animation", "closed"]
    assert model.renderer_pid is None


async def test_independent_subscriptions_order_isolation_and_removal():
    events = []
    actor = Spine("a", on_hit=lambda e: e.data["parts"].clear())

    async def first(e):
        events.append(e.data)
        remove_later()
        raise ValueError("observer failed")

    off = actor.subscribe("hit", first)
    remove_later = actor.subscribe("hit", lambda e: events.append("should not run"))
    actor.subscribe("error", lambda e: events.append(e.data))
    tail = actor.subscribe("hit", lambda e: events.append(e.name))
    await actor._dispatch("hit", {"parts": ["A"]})
    assert events == [{"parts": ["A"]}, "on_hit: ValueError: observer failed", "hit"]
    off()
    off()
    tail()
    actor.on_hit = None
    assert isinstance(actor.content, ft.RawImage)
    with pytest.raises(ValueError):
        actor.subscribe("bogus", first)
    with pytest.raises(TypeError):
        actor.subscribe("loop", "wrong")


async def test_subscriber_generation_guard_and_late_subscription():
    actor = Spine("a")
    calls = []

    def replace(event):
        calls.append("first")
        actor.subscribe("hit", lambda e: calls.append("late"))
        actor.reload()

    off = actor.subscribe("hit", replace)
    actor.subscribe("hit", lambda e: calls.append("stale"))
    assert isinstance(actor.content, ft.GestureDetector)
    await actor._dispatch("hit", {})
    assert calls == ["first"]
    off()
    await actor._dispatch("hit", {})
    assert calls == ["first", "stale", "late"]
