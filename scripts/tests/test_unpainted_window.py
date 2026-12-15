"""A desktop client opens the image channel only after it painted the control."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

import flet_anim as anim
from flet_anim.core import view as core


@pytest.fixture
def stage(monkeypatch):
    """A mounted player whose images fail until told otherwise."""
    player = anim.Gif("animation.gif", width=2, height=2)
    page = SimpleNamespace(
        app_visible=True,
        wait_until_visible=AsyncMock(),
        window=SimpleNamespace(visible=True, minimized=False),
    )
    uploads = []

    async def upload(image, *args, **kwargs):
        uploads.append(image)
        result = outcomes.pop(0)
        if result is not None:
            raise result

    outcomes: list = []
    monkeypatch.setattr(core._FrameImage, "render_rgba", upload)
    monkeypatch.setattr(type(player), "page", property(lambda _: page))
    monkeypatch.setattr(player, "update", Mock())
    player._mounted = True
    yield SimpleNamespace(player=player, page=page, uploads=uploads, outcomes=outcomes)
    player._mounted = False


FRAME = anim.Frame(2, 2, bytes(16), {}, [])


async def test_covered_window_is_awaited_with_the_same_image(stage):
    stage.page.app_visible = False
    stage.outcomes += [TimeoutError(), TimeoutError(), TimeoutError(), None]
    await stage.player._present(FRAME)
    assert len(set(map(id, stage.uploads))) == 1
    assert stage.page.wait_until_visible.await_count == 3
    stage.player.update.assert_not_called()


async def test_visible_window_gets_one_new_image(stage):
    stage.outcomes += [TimeoutError(), None]
    await stage.player._present(FRAME)
    assert stage.uploads[1] is stage.player._image is not stage.uploads[0]
    assert stage.player.content is stage.player._image
    stage.player.update.assert_called_once()


async def test_persistent_failure_is_reported_with_the_window_state(stage):
    stage.outcomes += [TimeoutError(), TimeoutError()]
    with pytest.raises(TimeoutError, match="did not display.*visible: True"):
        await stage.player._present(FRAME)
    assert len(stage.uploads) == 2


async def test_lost_client_and_replaced_player_do_not_retry(stage):
    stage.player._image._ready = asyncio.Event()
    stage.player._image._ready.set()
    stage.outcomes += [TimeoutError("not acknowledged")]
    with pytest.raises(TimeoutError, match="not acknowledged"):
        await stage.player._present(FRAME)

    stage.player._image._ready.clear()
    stage.page.app_visible = False
    stage.page.wait_until_visible.side_effect = lambda: setattr(stage.player, "_generation", -1)
    stage.outcomes += [TimeoutError()]
    await stage.player._present(FRAME)
    assert len(stage.uploads) == 2 and not stage.outcomes
