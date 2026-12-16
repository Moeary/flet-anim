"""Take players off the screen or the page in a real headless browser and bring them back.

The client drops the image channel of controls that it does not build. Frames stay
unacknowledged for longer than Flet's own timeouts, and playback must still resume.
"""

import asyncio
import socket
import time
from functools import partial

import flet as ft
import uvicorn
from check_web import launch
from playwright.async_api import async_playwright

import flet_anim as anim

AWAY = 12
SCENES = (
    "scroll",
    "late",
    "parent",
    "player",
    "view",
    "tabs",
    "return",
    "failed",
    "component",
    "reconnect",
)
results: dict[str, str] = {}
disconnected, released = asyncio.Event(), asyncio.Event()


async def changed(page, name):
    """Lasting changes also reach the renderer that replaces the first one."""
    player = anim.DragonBones(anim.sample("dragonbones"), width=200, height=200, autoplay=False)
    ready = asyncio.Event()
    player.subscribe("ready", lambda _: ready.set())
    page.add(player)
    async with asyncio.timeout(40):
        await ready.wait()
        await player.flush()
        plain = player.snapshot().tobytes()
        for slot in player.info["slots"][::2]:
            player.set_slot_visible(slot, False)
        await player.flush()
        partial_view = player.snapshot().tobytes()
        assert partial_view != plain
        ready.clear()
        if name == "return":
            page.controls.clear()
            page.update()
            await player.wait_closed()
            page.add(player)
        else:
            # The tab leaves the site, and its session waits for it to return.
            disconnected.set()
            while player.frames_rendered:
                await asyncio.sleep(0.05)
            released.set()
        await ready.wait()
        await player.flush()
    assert player.snapshot().tobytes() == partial_view, "The changes were lost"


async def failed(page, name):
    """The notice of a failed player gives way to the picture after a reload."""
    sample = anim.sample("gif")
    player = anim.Gif(sample.with_name("missing.gif"), width=200, height=200)
    page.add(player)
    async with asyncio.timeout(25):
        while not isinstance(player.content, ft.Text):
            await asyncio.sleep(0.05)
    await asyncio.sleep(1)
    player.reload(sample)
    await frames(player, 10)


async def component(page, name):
    """Renders keep a memoized player and replace one that they create anew."""
    made, update = [], []

    def create():
        made.append(anim.Gif(anim.sample("gif"), width=200, height=200))
        return made[-1]

    @ft.component
    def app():
        value, set_value = ft.use_state(0)
        update[:] = [set_value]
        kept = ft.use_memo(create, [])
        box = ft.Container(kept) if value % 2 else ft.Row([kept])
        return ft.Column([box, create()])

    page.render(app)
    for value in (1, 2, 3):
        await frames(made[0], made[0].frames_rendered + 10)
        await frames(made[-1], 10)
        update[0](value)
        await asyncio.sleep(0.5)
    await frames(made[0], 60)
    await frames(made[-1], 10)
    assert [player.mounted for player in made] == [True, False, False, False, True]


async def frames(player, count):
    async with asyncio.timeout(25):
        while player.frames_rendered < count:
            assert player.last_error is None, player.last_error
            await asyncio.sleep(0.05)


async def scene(page, name):
    player = anim.Gif(anim.sample("gif"), width=200, height=200)

    def filler():
        return [ft.Container(height=300, bgcolor="#224466") for _ in range(20)]

    async def show(control, visible):
        control.visible = visible
        page.update()

    async def push():
        page.views.append(ft.View(route="/other", controls=[ft.Text("Another view")]))
        page.update()

    async def pop():
        page.views.pop()
        page.update()

    if name in ("scroll", "late"):
        # The list builds only what is near the viewport.
        content = [player, *filler()] if name == "scroll" else [*filler(), player]
        scroller = ft.ListView(controls=content, expand=True)
        page.add(scroller)
        leave, back = partial(scroller.scroll_to, offset=-1), partial(scroller.scroll_to, offset=0)
        if name == "late":
            await asyncio.sleep(AWAY)
            assert player.frames_rendered == 0 and player.last_error is None
            await scroller.scroll_to(offset=-1)
            await frames(player, 5)
            return
    elif name == "tabs":
        tabs = ft.Tabs(
            length=2,
            expand=True,
            content=ft.Column(
                expand=True,
                controls=[
                    ft.TabBar(tabs=[ft.Tab(label="Player"), ft.Tab(label="Other")]),
                    ft.TabBarView(expand=True, controls=[player, ft.Text("Other")]),
                ],
            ),
        )
        page.add(tabs)
        leave, back = partial(tabs.move_to, 1), partial(tabs.move_to, 0)
    elif name == "view":
        page.add(player)
        leave, back = push, pop
    else:
        target = player if name == "player" else ft.Container(player)
        page.add(target)
        leave, back = partial(show, target, False), partial(show, target, True)
    await frames(player, 5)
    await leave()
    await asyncio.sleep(AWAY)
    assert player.last_error is None, player.last_error
    count = player.frames_rendered
    await back()
    await frames(player, count + 10)


async def main(page: ft.Page):
    name = page.query.to_dict.get("scene")
    if name not in SCENES:
        return
    try:
        checks = {"return": changed, "reconnect": changed, "failed": failed, "component": component}
        await checks.get(name, scene)(page, name)
        results[name] = ""
    except Exception as exc:
        results[name] = f"{type(exc).__name__}: {exc}"


async def run():
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    server = uvicorn.Server(uvicorn.Config(anim.web_app(main), log_level="warning"))
    serving = asyncio.create_task(server.serve(sockets=[listener]))
    try:
        async with async_playwright() as pw:
            browser = await launch(pw)
            for name in SCENES:
                # A background tab would pause its page. Separate contexts do not.
                context = await browser.new_context(viewport={"width": 640, "height": 480})
                tab = await context.new_page()
                address = f"http://127.0.0.1:{listener.getsockname()[1]}/?scene={name}"
                await tab.goto(address)
            # The last tab belongs to the reconnect scene.
            async with asyncio.timeout(60):
                await disconnected.wait()
                await tab.goto("about:blank")
                await released.wait()
                await tab.goto(address)
            start = time.monotonic()
            while len(results) < len(SCENES) and time.monotonic() - start < 120:
                await asyncio.sleep(0.2)
            await browser.close()
    finally:
        server.should_exit = True
        await serving
    for name in SCENES:
        print(
            f"{name:10} {'resumed' if results.get(name) == '' else results.get(name, 'no result')}"
        )
    if any(results.get(name) != "" for name in SCENES):
        raise SystemExit(1)


if __name__ == "__main__":
    asyncio.run(run())
