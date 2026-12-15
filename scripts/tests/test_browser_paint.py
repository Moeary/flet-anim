"""Exercise the CI browser check before a desktop compositor has painted."""

import io
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from PIL import Image

from scripts.tools.check_actions import wait_for_browser_paint


def screenshot(size, *, drawn=False):
    with io.BytesIO() as out:
        image = Image.new("RGB", size, "white")
        if drawn:
            image.paste("black", (0, 0, size[0] // 2, size[1] // 2))
        image.save(out, "PNG")
        return out.getvalue()


async def test_browser_waits_for_a_nonblank_frame_after_initial_resize():
    window = SimpleNamespace(wait_until_ready_to_show=AsyncMock())
    frames = [
        screenshot((1, 1)),
        screenshot((540, 388)),
        screenshot((540, 388), drawn=True),
    ]
    capture = AsyncMock(side_effect=frames)
    await wait_for_browser_paint(SimpleNamespace(window=window), SimpleNamespace(capture=capture))
    window.wait_until_ready_to_show.assert_awaited_once()
    assert capture.await_count == 3


@pytest.mark.parametrize("size", [(1, 1), (540, 388)])
async def test_browser_rejects_a_permanently_empty_surface(monkeypatch, size):
    window = SimpleNamespace(wait_until_ready_to_show=AsyncMock())
    capture = AsyncMock(return_value=screenshot(size))
    monkeypatch.setenv("FLET_ANIM_TEST_TIMEOUT", "0.05")
    with pytest.raises(TimeoutError, match="No painted browser frame"):
        await wait_for_browser_paint(
            SimpleNamespace(window=window), SimpleNamespace(capture=capture)
        )
    capture.assert_awaited()
