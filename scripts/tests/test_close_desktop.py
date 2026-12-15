"""Exercise desktop teardown independently of a platform's Flutter client."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from flet_anim import AnimationView, close_desktop, desktop


def desktop_page(events):
    window = SimpleNamespace(
        visible=True, destroy=AsyncMock(side_effect=lambda: events.append("destroy"))
    )
    page = SimpleNamespace(web=False, app_visible=True, controls=["first", "second"], window=window)

    def add(control):
        assert not page.controls
        page.controls.append(control)
        events.append("empty frame")

    def update():
        events.append("update" if page.window.visible else "hide")
        if not page.window.visible:
            page.app_visible = False

    page.add = add
    page.update = update
    return page


def view(events, label, error=None):
    actor = Mock(spec=AnimationView)
    actor.pause.side_effect = lambda: events.append(f"pause {label}")

    async def wait():
        events.append(f"release {label}")
        if error:
            raise error

    actor.wait_closed = AsyncMock(side_effect=wait)
    return actor


async def test_shutdown_drains_every_renderer_before_reporting_error(monkeypatch):
    monkeypatch.setattr(desktop.sys, "platform", "win32")
    events = []
    page = desktop_page(events)
    a, b = view(events, "a", RuntimeError("worker")), view(events, "b")
    with pytest.raises(RuntimeError, match="worker"):
        await close_desktop(page, a, None, b)
    assert not page.controls
    assert events == ["pause a", "pause b", "update", "release a", "release b", "destroy"]


async def test_many_failed_releases_and_owner_shutdown(monkeypatch):
    monkeypatch.setattr(desktop.sys, "platform", "darwin")
    events = []
    page = desktop_page(events)
    actors = [view(events, i, ValueError(str(i))) for i in range(2)]
    with pytest.raises(ExceptionGroup) as exc:
        await close_desktop(page, *actors, destroy=False)
    assert [str(e) for e in exc.value.exceptions] == ["0", "1"]
    page.window.destroy.assert_not_awaited()


async def test_window_that_is_gone_already_is_not_an_error(monkeypatch):
    monkeypatch.setattr(desktop.sys, "platform", "darwin")
    page = desktop_page([])
    page.window.destroy.side_effect = RuntimeError("Session closed")
    actor = view([], "a", ValueError("worker"))
    await close_desktop(page)
    with pytest.raises(ValueError, match="worker"):
        await close_desktop(page, actor)
    page.window.destroy.side_effect = RuntimeError("Window.destroy failed")
    with pytest.raises(RuntimeError, match="failed"):
        await close_desktop(page)


@pytest.mark.parametrize("visible", (False, True))
async def test_linux_releases_after_empty_frame_and_hides_before_destroy(monkeypatch, visible):
    monkeypatch.setattr(desktop.sys, "platform", "linux")
    events = []
    page = desktop_page(events)
    page.app_visible = visible
    capture = AsyncMock(side_effect=TimeoutError())
    monkeypatch.setattr(desktop.ft, "Screenshot", lambda **kw: SimpleNamespace(capture=capture))
    await close_desktop(page, view(events, "a"))
    assert events == [
        "pause a",
        "empty frame" if visible else "update",
        "release a",
        "hide",
        "destroy",
    ]
    assert capture.await_count == int(visible)


async def test_browser_rejected_before_any_changes():
    events = []
    page = desktop_page(events)
    page.web = True
    with pytest.raises(RuntimeError, match="desktop"):
        await close_desktop(page, view(events, "a"))
    assert not events and len(page.controls) == 2
