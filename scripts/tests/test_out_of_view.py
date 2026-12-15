"""The client closes the image channel of a control that it does not build.

A list that scrolled on, another tab or a hidden parent must only pause a player.
"""

import asyncio
from unittest.mock import Mock

import pytest

import flet_anim as anim


@pytest.fixture
async def stage(open_stage):
    return await open_stage(anim.Gif(anim.sample("gif"), width=32, height=32, fps=60))


async def frames(player, count):
    async with asyncio.timeout(5):
        while player.frames_rendered < count:
            await asyncio.sleep(0.01)


async def test_player_resumes_after_leaving_the_screen(stage):
    player = stage.player
    first = stage.show()
    await frames(player, 3)
    first.answering = False
    # Frames without a visible change are not uploaded. Reach one that is.
    await asyncio.sleep(0.4)
    with pytest.raises(TimeoutError, match="continues once it is visible"):
        await player.flush(timeout=0.2)
    count, position = player.frames_rendered, player.current_time
    await asyncio.sleep(0.3)
    assert player.frames_rendered == count and not stage.errors

    second = stage.show()
    assert first.closed and second.sent[0] == first.sent[-1]
    await player.flush(timeout=5)
    # The time out of view is not skipped.
    assert (player.current_time - position) % player.duration < 0.3
    await frames(player, count + 3)
    assert not stage.errors and player.last_error is None


async def test_late_acknowledgment_continues_on_the_same_channel(stage):
    channel = stage.show()
    await frames(stage.player, 2)
    channel.answering = False
    await asyncio.sleep(0.2)
    sent, count = len(channel.sent), stage.player.frames_rendered
    channel.answering = True
    channel.reply(b"\xff")
    await frames(stage.player, count + 3)
    assert len(channel.sent) > sent and not channel.closed


async def test_player_below_the_fold_starts_when_it_is_first_shown(stage):
    image = stage.player._image
    assert image.ready_timeout is None and image.ack_timeout is None
    await asyncio.sleep(0.3)
    assert stage.player.frames_rendered == 0 and not stage.errors
    stage.show()
    await frames(stage.player, 2)


async def test_unseen_player_can_be_reloaded_and_removed(stage):
    player = stage.player
    stage.show().answering = False
    await asyncio.sleep(0.2)
    player.reload()
    await asyncio.sleep(0.2)
    stage.show()
    await frames(player, 2)
    stage.page.update = Mock()
    player._mounted = False
    player._release_view()
    await player.wait_closed(timeout=5)
    assert player._image.ready_timeout is None and not stage.errors
