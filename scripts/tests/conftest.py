"""Frame comparisons and a fake desktop page shared by several tests."""

import asyncio
from itertools import islice
from types import SimpleNamespace
from unittest.mock import AsyncMock

import flet as ft
import pytest


@pytest.fixture
def assert_same_pose():
    def compare(actual, expected):
        assert (actual.width, actual.height) == (expected.width, expected.height)
        left, right = actual.pixels, expected.pixels
        if left == right:
            return
        # Apple Software Renderer differs by one 8-bit RGB level at a single
        # subpixel edge on an otherwise identical pose. This allowance is for
        # the entire image, not per channel or per pixel. Alpha stays exact.
        error = sum(abs(x - y) for x, y in zip(left, right, strict=True))
        if error > 1:
            changed = (
                (i // 4, "RGBA"[i % 4], a, b)
                for i, (a, b) in enumerate(zip(left, right, strict=True))
                if a != b
            )
            pytest.fail(
                f"Restored pose total absolute RGBA error: {error}. "
                f"First changes (pixel, channel, actual, expected): {list(islice(changed, 8))}"
            )
        assert left[3::4] == right[3::4], "A restored pose changed coverage"
        print(f"Restored pose rounding difference: {error} in {len(left)} bytes")

    return compare


class FrameChannel:
    """The client's end of a RawImage channel. It acknowledges frames on request."""

    def __init__(self):
        self.sent, self.closed, self.answering, self.reply = [], False, True, None

    def on_bytes(self, callback):
        self.reply = callback

    def send(self, packet):
        self.sent.append(packet)
        if self.answering:
            self.reply(b"\xff")

    def close(self):
        self.closed = True


@pytest.fixture
async def open_stage(monkeypatch):
    """Play a control on a fake desktop page that follows Flet's channel protocol."""
    page = SimpleNamespace(
        web=False,
        app_visible=True,
        wait_until_visible=AsyncMock(),
        window=SimpleNamespace(visible=True, minimized=False),
        session=SimpleNamespace(connection=SimpleNamespace(local_data_transport=True)),
        run_task=lambda fn, *args: asyncio.ensure_future(fn(*args)),
    )
    channels: dict[int, FrameChannel] = {}
    players = []
    monkeypatch.setattr(ft.RawImage, "page", property(lambda _: page))
    monkeypatch.setattr(ft.RawImage, "get_data_channel", lambda _, key: channels[key])

    async def open_(player):
        monkeypatch.setattr(type(player), "page", property(lambda _: page))
        monkeypatch.setattr(type(player), "update", lambda _: None)
        errors = []
        player.subscribe("error", lambda e: errors.append(e.data))

        def show():
            """The client builds the control and announces a fresh channel."""
            channel = channels[len(channels)] = FrameChannel()
            event = SimpleNamespace(channel_id=len(channels) - 1)
            player._image.on_data_channel_open(event)
            return channel

        def mount():
            player._mounted = True
            player._start()

        async def unmount():
            player._mounted = False
            player._release_view()
            await player.wait_closed(timeout=10)

        mount()
        players.append(unmount)
        return SimpleNamespace(
            player=player, show=show, mount=mount, unmount=unmount, errors=errors, page=page
        )

    yield open_
    for unmount in players:
        await unmount()
