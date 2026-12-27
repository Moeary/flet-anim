"""Exercise the Flet server with a real, isolated browser. No public listeners or uploads."""

import asyncio
import gc
import io
import multiprocessing as mp
import os
import shutil
import socket
import sys
import time
import weakref
from pathlib import Path
from urllib.parse import urlsplit

import uvicorn
from PIL import Image, ImageChops
from playwright.async_api import async_playwright

import flet_anim as anim
from flet_anim._preview import BrowserPreview

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from examples.web import WebDemo, catalog  # noqa: E402


def browser_path():
    if path := os.getenv("FLET_ANIM_BROWSER"):
        return str(Path(path).resolve(strict=True))
    candidates = ["chromium", "google-chrome", "chromium-browser", "msedge"]
    if sys.platform == "win32":
        for key in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
            if folder := os.getenv(key):
                candidates += [
                    str(Path(folder) / name)
                    for name in (
                        "Google/Chrome/Application/chrome.exe",
                        "Microsoft/Edge/Application/msedge.exe",
                    )
                ]
    elif sys.platform == "darwin":
        candidates.append("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
    return next((path for value in candidates if (path := shutil.which(value))), None)


async def launch(pw):
    engine = os.getenv("FLET_ANIM_ENGINE", "chromium")
    if engine not in ("chromium", "firefox", "webkit"):
        raise ValueError("Expected chromium, firefox or webkit")
    executable = browser_path() if engine == "chromium" else None
    browser = await getattr(pw, engine).launch(executable_path=executable, headless=True)
    print(engine, browser.version, flush=True)
    return browser


async def wait_for(check, description, player=None, timeout=35):
    start = time.monotonic()
    while not check():
        if player and player.last_error:
            raise RuntimeError(player.last_error)
        if time.monotonic() - start > timeout:
            raise TimeoutError(description)
        await asyncio.sleep(0.04)


def workers():
    return {p.pid for p in mp.active_children()}


async def ready(view, count=4):
    player = view.player
    await wait_for(
        lambda: (
            player.frames_rendered >= count
            and (
                view.inspector.rows if isinstance(player, anim.ModelView) else view.details.controls
            )
        ),
        "No acknowledged frame or inventory",
        player,
    )
    return player


async def exercise(browser, origin, sessions, events, sources):
    errors, packets, foreign, webp = [], [], [], []
    context = await browser.new_context(
        viewport={"width": 1100, "height": 732}, service_workers="block"
    )

    async def local_only(route):
        host = urlsplit(route.request.url).hostname
        if host not in (None, "127.0.0.1"):
            foreign.append(host)
            await route.abort()
        else:
            await route.continue_()

    paths = {str(p.resolve()).encode() for p in sources.values()}
    paths.update(p.resolve().as_posix().encode() for p in sources.values())

    def received(data):
        if isinstance(data, bytes):
            if data[:1] == b"\x00" and any(path in data for path in paths):
                errors.append("Server file path in a control patch")
            if b"\x89PNG\r\n\x1a\n" in data[:32]:
                packets.append(len(data))
            elif b"RIFF" in data[:16] and b"WEBP" in data[:24]:
                webp.append(len(data))
            elif len(data) >= 384 * 384 * 4:
                errors.append("unexpected uncompressed frame")

    await context.route("**/*", local_only)
    # Retain our own client's socket to test a reconnect without navigation.
    await context.add_init_script("""window.WebSocket = class extends window.WebSocket {
        constructor(...args) {
            super(...args);
            window.exampleSocket = this;
        }
    };""")

    async def open_tab():
        index = len(sessions)
        tab = await context.new_page()
        tab.on("pageerror", lambda e: errors.append(str(e)))
        tab.on("websocket", lambda ws: ws.on("framereceived", received))
        await tab.goto(origin)
        await wait_for(lambda: len(sessions) > index, "No web session created")
        view = sessions[index]
        return tab, view, await ready(view)

    async def screenshot(tab):
        return (
            Image.open(io.BytesIO(await tab.screenshot())).convert("RGB").crop((145, 165, 510, 525))
        )

    tab, view, first = await open_tab()
    assert view.page.web and packets
    if shot := os.getenv("FLET_ANIM_WEB_SHOT"):
        # Only original public demo art can be saved by this test.
        assert first.src == str(anim.sample("spine").resolve())
        await tab.screenshot(path=shot)

    image = await screenshot(tab)
    await asyncio.sleep(0.48)
    diff = ImageChops.difference(image, await screenshot(tab)).convert("L")
    assert sum(diff.histogram()[16:]) > 100, "Canvas did not animate"
    print(
        "PNG",
        len(packets),
        "frames,",
        round(sum(packets) / len(packets)),
        "bytes/frame",
        flush=True,
    )
    # Headless Chromium may keep all tabs visible. Drive the same DOM event
    # Flutter listens for and verify the actual producer clock before/after.
    await tab.evaluate("""() => {
        Object.defineProperty(document,'hidden',{value:true,configurable:true});
        Object.defineProperty(document,'visibilityState',{value:'hidden',configurable:true});
        document.dispatchEvent(new Event('visibilitychange'));
    }""")
    await wait_for(lambda: not view.page.app_visible, "Missing browser HIDE")
    await asyncio.sleep(0.3)
    frozen = first.frames_rendered
    await asyncio.sleep(0.4)
    assert first.frames_rendered == frozen
    await tab.evaluate("""() => {
        delete document.hidden;
        delete document.visibilityState;
        document.dispatchEvent(new Event('visibilitychange'));
    }""")
    await wait_for(
        lambda: first.frames_rendered > frozen + 2, "Frames did not resume after HIDE", first
    )
    assert isinstance(first, anim.Spine)
    pid = first.renderer_pid
    assert pid in workers()
    assert len(first.list_bones()) == 19 and len(first.list_layers()) == 18
    assert view.timeline.visible and view.motions.player is first
    assert "wave" in view.motions.choices and "peach" in view.looks.choices
    hits = []
    unsubscribe = first.subscribe("hit", lambda event: hits.append(event.data["slot"]))
    await tab.mouse.click(324, 340)
    await wait_for(
        lambda: first.state.get("highlight") == "slot-body",
        "Tap did not select the body",
        first,
    )
    assert view.inspector.selection.id == "slot-body"
    unsubscribe()
    assert hits == ["slot-body"]
    assert len((await first.get_mesh("slot-body")).triangles) == 2
    await tab.mouse.click(202, 532)
    await wait_for(lambda: first.state.get("animation") == "wave", "Wave failed", first)
    await tab.mouse.click(91, 532)
    await wait_for(lambda: first.paused, "Pause failed")
    await first.flush()
    await tab.mouse.click(216, 600)
    await wait_for(
        lambda: first.progress is not None and abs(first.progress - 0.35) < 0.04,
        "Timeline click did not seek while paused",
        first,
    )
    view.looks.select("peach")
    frame = await first.flush()
    assert frame.state["skin"] == "peach" and abs(first.progress - 0.35) < 0.04
    saved = first.frames_rendered
    await view.select("../unlisted")
    await view.select(["bad"])
    assert view.player is first and first.renderer_pid == pid

    second_tab, another, second = await open_tab()
    await wait_for(lambda: second.frames_rendered >= 8, "Second player stalled", second)
    assert view is not another and first is not second
    assert first.frames_rendered == saved and second.renderer_pid != pid
    assert second.renderer_pid in workers() and webp
    print("WebP", len(webp), "frames,", round(sum(webp) / len(webp)), "bytes/frame", flush=True)
    assert not second.paused and another.inspector.selection is None
    assert second.state["skin"] != "peach" and another.looks.player is second
    await second_tab.set_viewport_size({"width": 390, "height": 840})
    await asyncio.sleep(0.3)
    assert isinstance(second, anim.Spine)
    await second_tab.mouse.click(195, 340)
    await wait_for(
        lambda: second.state.get("highlight") == "slot-body", "Narrow hit test failed", second
    )
    print("Isolated tabs, pointer selection and playback controls OK", flush=True)
    # Leave the origin but keep the same tab's sessionStorage. A paused
    # player has no pending ACK so a dropped connection alone would leak it.
    await tab.goto("about:blank")
    await wait_for(
        lambda: "disconnect" in events and pid not in workers() and not first.frames_rendered,
        "Disconnected player kept running",
    )
    assert second.renderer_pid in workers()
    await tab.goto(origin)
    await wait_for(lambda: "connect" in events, "Flet did not reconnect session")
    await ready(view, 1)
    assert len(sessions) == 2 and view.player is first and first.paused
    assert first.renderer_pid and first.renderer_pid != pid
    paused_pid = first.renderer_pid
    await tab.evaluate("() => window.exampleSocket.close(1000, 'reconnect test')")
    await wait_for(lambda: events.count("connect") >= 2, "WebSocket reconnect failed")
    await wait_for(
        lambda: (
            paused_pid not in workers()
            and first.renderer_pid in workers()
            and first.frames_rendered
        ),
        "Reconnected page still attached to the old image channel",
        first,
    )
    assert first.paused and len(sessions) == 2
    await tab.mouse.click(91, 532)
    await ready(view, 5)
    assert not first.paused
    await tab.reload()
    await wait_for(lambda: events.count("connect") >= 3, "Reload did not restore its session")
    await ready(view)
    before = first.frames_rendered
    await wait_for(
        lambda: first.frames_rendered > before + 1, "Browser stalled after reload", first
    )
    assert len(sessions) == 2
    print("Hidden tab, resource release, reconnect and reload OK", flush=True)
    await tab.close()
    await wait_for(lambda: not first.frames_rendered, "Reconnected player kept running")

    retired = []
    second = None  # Let the old tab player be collected during the switch test.
    total = 1
    for name in sources:
        if name == "Lumi · Spine":
            continue
        previous = another.player.renderer_pid
        retired.append(weakref.ref(another.player))
        await another.select(name)
        model = await ready(another)
        assert previous not in workers()
        if isinstance(model, anim.ModelView):
            if isinstance(model, anim.Live2D):
                assert another.parameters.visible and another.parameters.parameters
                key = another.parameters.selected
                high = model.info["parameters"][key][1]
                another.parameters.set_value(high)
                assert key in (await model.flush()).state["parameter_overrides"]
                another.parameters.set_value(None)
                assert key not in (await model.flush()).state["parameter_overrides"]
            layer = model.list_layers()[-1]
            another.inspector.select_layer(layer.id)
            assert (await model.flush()).state["highlight"] == layer.id
            assert len((await model.get_pose()).layers) == len(model.list_layers())
            print(name, "layers", len(model.list_layers()), "server geometry OK", flush=True)
        else:
            assert not another.inspector.visible and another.details.visible
            model.pause()
            assert another.timeline.visible
            another.timeline.seek(0)
            beginning = await model.flush()
            another.timeline.seek(min(0.95, 0.37 / model.duration))
            assert (await model.flush()).pixels != beginning.pixels
        total += 1
    await asyncio.sleep(0.15)
    gc.collect()
    assert not any(ref() is not None for ref in retired), (
        "Old controls still held by the client channel"
    )
    print("Web gallery", total, "sources, previous controls released", flush=True)
    await second_tab.close()
    await wait_for(lambda: not workers() and not another.player.frames_rendered, "Leaked renderers")
    assert not errors, errors
    assert not foreign, foreign
    print("Loopback only, no leaked workers", flush=True)
    await context.close()


async def touch_preview(browser, origin, sessions):
    """Tap real Flutter controls and rotate the viewport without replacing the player."""
    context = await browser.new_context(
        viewport={"width": 390, "height": 844},
        has_touch=True,
        is_mobile=True,
        service_workers="block",
    )
    errors = []

    async def local(route):
        host = urlsplit(route.request.url).hostname
        if host not in (None, "127.0.0.1"):
            errors.append(host)
            await route.abort()
        else:
            await route.continue_()

    await context.route("**/*", local)
    tab = await context.new_page()
    tab.on("pageerror", lambda error: errors.append(str(error)))
    await tab.goto(origin)
    await wait_for(lambda: sessions, "Missing phone session")
    view = sessions[0]
    actor = view.player
    await wait_for(lambda: actor.frames_rendered >= 8, "No phone frames", actor)
    pid = actor.renderer_pid
    assert pid and view.motion.choices == ("idle", "wave")
    if shot := os.getenv("FLET_ANIM_PHONE_SHOT"):
        assert actor.src == str(anim.sample("spine").resolve())
        await tab.screenshot(path=shot)
    tap = tab.touchscreen.tap
    await tap(120, 510)
    await wait_for(lambda: actor.paused, "Touch pause failed", actor)
    for y, picker, expected in ((575, view.motion, "wave"), (640, view.appearance, "peach")):
        await tap(350, y)
        await asyncio.sleep(0.45)
        await tap(125, y + 108)
        await wait_for(
            lambda picker=picker, expected=expected: picker.selection == expected,
            f"Could not select {expected}",
            actor,
        )
        await asyncio.sleep(0.35)
    assert actor.paused
    await tap(345, 510)
    await wait_for(lambda: not actor.paused and actor.current_time > 0, "Restart failed", actor)
    await tab.set_viewport_size({"width": 844, "height": 390})
    await wait_for(lambda: view.stage.height < 305, "Landscape layout is too tall", actor)
    await asyncio.sleep(0.4)
    await tap(620, 169)
    await wait_for(lambda: actor.paused, "Landscape controls unreachable", actor)
    assert actor.renderer_pid == pid and view.appearance.selection == "peach"
    assert view.motion.selection == "wave" and not errors, errors
    await context.close()
    await wait_for(lambda: pid not in workers(), "Mobile preview kept its renderer")
    print("Mobile touch controls, orientation change and renderer shutdown OK", flush=True)


async def run():
    if any(os.getenv(key) for key in ("FLET_ASSETS_DIR", "FLET_UPLOAD_DIR")):
        raise ValueError("Unset FLET_ASSETS_DIR and FLET_UPLOAD_DIR")
    sources = catalog(
        live2d=Path(src) if (src := os.getenv("LIVE2D_MODEL")) else None,
        spine=Path(src) if (src := os.getenv("SPINE_MODEL")) else None,
    )
    if "Lumi · Spine" not in sources:
        raise RuntimeError("Build the 4.2 runtime first with python -m flet_anim build-spine 4.2")
    sessions, events, phones = [], [], []
    preview = False

    async def main(page):
        if preview:
            phones.append(BrowserPreview(page, sources["Lumi · Spine"], "spine", {}))
            return
        page.on_connect = lambda _: events.append("connect")
        page.on_disconnect = lambda _: events.append("disconnect")
        sessions.append(WebDemo(page, sources, web_format="webp" if sessions else "png"))

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        origin = f"http://127.0.0.1:{sock.getsockname()[1]}"
        app = anim.web_app(main, session_timeout_seconds=60)
        server = uvicorn.Server(
            uvicorn.Config(
                app,
                loop="asyncio",
                log_level="warning",
                ws="websockets-sansio",
                timeout_graceful_shutdown=10,
            )
        )
        serving = asyncio.create_task(server.serve(sockets=[sock]))
        try:
            await wait_for(lambda: server.started or serving.done(), "Cannot bind test port")
            if serving.done():
                await serving
                raise RuntimeError("Test server stopped before accepting connections")
            async with async_playwright() as pw:
                browser = await launch(pw)
                try:
                    await exercise(browser, origin, sessions, events, sources)
                    if browser.browser_type.name == "chromium":
                        preview = True
                        await touch_preview(browser, origin, phones)
                finally:
                    await browser.close()
        finally:
            server.should_exit = True
            for view in [*sessions, *phones]:
                if view.player.mounted:
                    view.page.controls.clear()
                    view.page.update()
                    await view.player.wait_closed()
            await serving


if __name__ == "__main__":
    asyncio.run(run())
