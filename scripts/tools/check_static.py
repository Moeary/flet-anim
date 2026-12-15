"""Test the distributed Pyodide archive in a browser, including input after going offline."""

import asyncio
import io
import os
import socket

import uvicorn
from build_static import unpack_demo
from check_web import launch
from PIL import Image, ImageChops
from playwright.async_api import async_playwright
from starlette.applications import Starlette
from starlette.routing import Mount
from starlette.staticfiles import StaticFiles


def changed(first, second):
    return sum(ImageChops.difference(first, second).convert("L").histogram()[16:])


async def exercise(browser, origin):
    context = await browser.new_context(
        viewport={"width": 1040, "height": 728}, service_workers="block"
    )
    errors = []
    tab = await context.new_page()

    async def only_site(route):
        url = route.request.url
        if url.startswith((origin + "/", "data:", "blob:")):
            await route.continue_()
        else:
            errors.append("External resource requested")
            await route.abort()

    def message(event):
        if event.type == "error" or "[stderr]" in event.text:
            errors.append(event.text[:240])

    await context.route("**/*", only_site)
    tab.on("console", message)
    tab.on("pageerror", lambda e: errors.append(str(e)))
    tab.on("websocket", lambda _: errors.append("Unexpected server session"))
    tab.on(
        "response", lambda r: errors.append(f"HTTP {r.status} {r.url}") if r.status >= 400 else None
    )

    async def capture():
        if errors:
            raise AssertionError(errors)
        return Image.open(io.BytesIO(await tab.screenshot())).convert("RGB")

    def stage(img):
        return img.crop((132, 168, 484, 506))

    await tab.goto(origin)
    # Wait for the real sample pixels, not just for Flutter's splash screen.
    async with asyncio.timeout(70):
        while True:
            screenshot = await capture()
            red, green, _ = stage(screenshot).split()
            if sum(ImageChops.subtract(green, red).histogram()[85:]) > 1200:
                break
            await asyncio.sleep(0.18)
    await asyncio.sleep(0.4)
    assert changed(stage(screenshot), stage(await capture())) > 140
    await context.set_offline(True)
    assert not await tab.evaluate("navigator.onLine")
    await tab.mouse.click(88, 553)
    await asyncio.sleep(0.35)
    paused = await capture()
    await asyncio.sleep(0.42)
    assert changed(stage(paused), stage(await capture())) == 0, "Pause failed while offline"
    await tab.mouse.click(354, 553)
    await asyncio.sleep(0.4)
    scrubbed = await capture()
    if changed(stage(scrubbed), stage(paused)) < 140:
        await tab.mouse.click(223, 553)
        await asyncio.sleep(0.35)
        scrubbed = await capture()
    assert changed(stage(scrubbed), stage(paused)) > 140, "Seeking did not redraw"
    await tab.mouse.click(719, 329)
    await asyncio.sleep(0.38)
    selected = await capture()
    details = (638, 510, 978, 612)
    assert changed(scrubbed.crop(details), selected.crop(details)) > 130, "No bone details"
    if shot := os.getenv("FLET_ANIM_STATIC_SHOT"):
        await tab.screenshot(path=shot)
    await tab.mouse.click(733, 214)
    await tab.keyboard.type("slot-arm0c", delay=45)
    await asyncio.sleep(0.6)
    filtered = await capture()
    tree = (635, 250, 973, 496)
    assert changed(selected.crop(tree), filtered.crop(tree)) > 230, "Tree filter had no effect"
    await tab.mouse.click(88, 553)
    await asyncio.sleep(0.45)
    assert changed(stage(filtered), stage(await capture())) > 140, "Resume failed"
    assert not errors, errors
    print("Pyodide offline playback, pause, seek, bone properties, search and resume OK")
    await context.close()


async def run(site):
    app = Starlette(routes=[Mount("/", StaticFiles(directory=site, html=True))])
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        origin = f"http://127.0.0.1:{sock.getsockname()[1]}"
        server = uvicorn.Server(
            uvicorn.Config(app, loop="asyncio", log_level="warning", timeout_graceful_shutdown=8)
        )
        serving = asyncio.create_task(server.serve(sockets=[sock]))
        try:
            async with asyncio.timeout(10):
                while not server.started:
                    if serving.done():
                        await serving
                        raise RuntimeError("Server did not start")
                    await asyncio.sleep(0.05)
            async with async_playwright() as pw:
                browser = await launch(pw)
                try:
                    await exercise(browser, origin)
                finally:
                    await browser.close()
        finally:
            server.should_exit = True
            await serving


def main():
    with unpack_demo() as site:
        asyncio.run(run(site))


if __name__ == "__main__":
    main()
