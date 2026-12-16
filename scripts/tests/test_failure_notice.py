"""A failed player explains itself unless the application handles errors."""

import asyncio

import flet as ft
import pytest
from PIL import Image

import flet_anim as anim


@pytest.fixture
async def stage(open_stage, tmp_path):
    (tmp_path / "broken.gif").write_bytes(b"not a picture")
    Image.new("RGB", (8, 8), "red").save(tmp_path / "good.gif")
    stage = await open_stage(anim.Gif(tmp_path / "broken.gif", width=64, height=32))
    stage.player._listeners.clear()  # The stage itself listens for errors.
    stage.folder = tmp_path
    return stage


async def failed(player):
    async with asyncio.timeout(10):
        while player._behind_notice is None:
            await asyncio.sleep(0.01)
    assert isinstance(player.content, ft.Text)
    return player.content.value


async def test_notice_until_the_next_start(stage):
    player = stage.player
    stage.show()
    assert "Could not load broken.gif" in await failed(player)
    assert "broken.gif" in player.last_error

    # Listeners that change meanwhile apply to the next picture.
    player.on_hit = print
    assert isinstance(player.content, ft.Text)
    player.reload(stage.folder / "good.gif")
    assert isinstance(player.content, ft.GestureDetector)
    assert player.content.content is player._image and player.content.on_tap_up
    stage.show()
    await player.flush(timeout=10)
    assert player.last_error is None

    player.reload(stage.folder / "broken.gif")
    stage.show()
    await failed(player)
    await stage.unmount()
    assert player.content.content is player._image


async def test_visitors_of_a_website_see_no_server_paths(stage):
    stage.player._remote = True
    stage.player._show_notice()
    assert stage.player.content.value == "This animation is unavailable."


async def test_handled_errors_and_bad_commands_leave_the_picture(stage):
    player = stage.player
    errors = []
    player.subscribe("error", lambda e: errors.append(e.data))
    stage.show()
    async with asyncio.timeout(10):
        while not errors:
            await asyncio.sleep(0.01)
    await asyncio.sleep(0.05)
    assert player.content is player._image

    player._listeners.clear()
    player.reload(stage.folder / "good.gif")
    stage.show()
    await player.flush(timeout=10)
    player._send("animation", "nope", True)
    await player.flush(timeout=10)
    assert "nope" in player.last_error and player.content is player._image
