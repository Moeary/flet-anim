"""Players and their controls inside Flet's declarative components, without a client."""

import asyncio
from types import SimpleNamespace

import flet as ft
import msgpack
import pytest
from flet.controls.base_control import BaseControl
from flet.messaging.connection import Connection
from flet.messaging.protocol import configure_encode_object_for_msgpack
from flet.messaging.session import Session
from flet.pubsub.pubsub_hub import PubSubHub

import flet_anim as anim
from flet_anim.core import AnimationView


class Client(Connection):
    """Serialize every message as Flet does. Its encoder also tracks later changes."""

    def __init__(self):
        super().__init__()
        self.loop = asyncio.get_running_loop()
        self.pubsubhub = PubSubHub(self.loop)

    def send_message(self, message):
        self.encode([message.action, message.body])

    def encode(self, value):
        msgpack.packb(value, default=configure_encode_object_for_msgpack(BaseControl))

    def dispose(self):
        pass


@pytest.fixture
async def stage(monkeypatch):
    async def present(player, frame):
        await asyncio.sleep(0)

    monkeypatch.setattr(AnimationView, "_present", present)
    client = Client()
    session = Session(client)
    client.encode(session.get_page_patch())  # The client registers.
    stage = SimpleNamespace(page=session.page, players=[], errors=[], set=None)

    def gif(name="gif", **options):
        player = anim.Gif(anim.sample(name), width=32, height=32, **options)
        player.subscribe("error", lambda e: stage.errors.append(e.data))
        stage.players.append(player)
        return player

    stage.gif = gif
    yield stage
    session.page.views[0].controls = []
    session.page.update()
    for player in stage.players:
        await player.wait_closed(timeout=10)
    assert not stage.errors
    session.close()


async def playing(player, frames=2):
    count = player.frames_rendered
    async with asyncio.timeout(10):
        while player.frames_rendered < count + frames:
            await asyncio.sleep(0.01)


async def render(stage, value):
    stage.set(value)
    await asyncio.sleep(0.1)


async def test_memoized_player_continues_across_renders_and_containers(stage):
    @ft.component
    def App():
        value, stage.set = ft.use_state(0)
        player = ft.use_memo(stage.gif, [])
        box = ft.Container(player) if value % 2 else ft.Row([ft.Text("Player"), player])
        return ft.Column([ft.Text(str(value)), box])

    stage.page.render(App)
    (player,) = stage.players
    await playing(player)
    task = player._task
    for value in (1, 2, 3):
        await render(stage, value)
        await playing(player)
        assert player._task is task, "The renderer must not restart"
        player.on_hit = print if value % 2 else None  # Rebuilds the player's content.
    player.reload()
    await playing(player)
    assert stage.players == [player]


@pytest.mark.parametrize("key", [None, "hero"])
@pytest.mark.parametrize("direct", [False, True])
async def test_player_created_by_every_render_replaces_the_last_one(stage, key, direct):
    @ft.component
    def App():
        value, stage.set = ft.use_state(0)
        player = stage.gif(key=key)
        return player if direct else ft.Column([ft.Text(str(value)), player])

    stage.page.render(App)
    await playing(stage.players[0])
    for value in (1, 2):
        await render(stage, value)
        await playing(stage.players[-1])
        *old, current = stage.players
        assert len(old) == value and current.mounted
        assert not any(player.mounted or player._active_session for player in old)


async def test_keyed_player_is_also_replaced_without_components(stage):
    view = stage.page.views[0]
    for _ in range(3):
        view.controls = [stage.gif(key="hero")]
        stage.page.update()
        await playing(stage.players[-1])
    assert [player.mounted for player in stage.players] == [False, False, True]


async def test_controls_follow_the_player_in_components(stage):
    made = []

    @ft.component
    def App():
        value, stage.set = ft.use_state(0)
        player = ft.use_memo(stage.gif, [])
        made.append(anim.AnimationTimeline(player))
        picker = ft.use_memo(lambda: anim.MotionPlayer(player), [])
        pets = ft.use_memo(lambda: anim.PetController(anim.PetManager()), [])
        browser = ft.use_memo(anim.ModelBrowser, [])
        inspector = ft.use_memo(lambda: anim.ModelInspector(anim.inspect_model(anim.sample())), [])
        made.extend((picker, pets, browser, inspector))
        return ft.Column([ft.Text(str(value)), player, *made[-5:]])

    stage.page.render(App)
    await playing(stage.players[0])
    for value in (1, 2):
        await render(stage, value)
        *_, timeline, picker, pets, browser, inspector = made
        timeline.refresh()
        picker.refresh()
        pets.refresh()
        browser.set_models(())
        inspector.search("a")
        timeline.seek(0.5)
        assert timeline._binding.attached and not made[0]._binding.attached
    await playing(stage.players[0])


async def test_close_desktop_releases_a_declarative_root(stage, monkeypatch):
    from flet_anim import desktop

    # Select the non-GTK teardown path without changing sample/path lookup on Windows.
    monkeypatch.setattr(desktop, "sys", SimpleNamespace(platform="darwin"))

    @ft.component
    def App():
        return ft.Column([ft.use_memo(stage.gif, [])])

    stage.page.render(App)
    (player,) = stage.players
    await playing(player)
    await anim.close_desktop(stage.page, player, destroy=False)
    assert stage.page.controls == []
    assert not player._mounted
