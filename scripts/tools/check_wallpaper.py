"""Exercise real wallpaper surfaces in a logged-in desktop session without screen capture."""

import argparse
import asyncio
import os
import sys
from contextlib import AsyncExitStack
from pathlib import Path

import flet_anim as anim
from flet_anim import pet as desktop


def rendered_pixels(pet):
    if pet.backend != "appkit-wallpaper":
        return pet.player._latest.pixels
    # Read the content view, without capturing the screen or any other application.
    surface = pet._surface
    with surface.host.pool():
        view = surface.view
        bounds = view.bounds()
        rep = view.bitmapImageRepForCachingDisplayInRect_(bounds)
        view.cacheDisplayInRect_toBitmapImageRep_(bounds, rep)
        return bytes(rep.bitmapData())


async def moving(pet):
    start = pet.player.frames_rendered
    initial = rendered_pixels(pet)
    async with asyncio.timeout(10):
        while pet.player.frames_rendered < start + 3 or rendered_pixels(pet) == initial:
            if pet.last_error or pet.closed:
                raise RuntimeError(pet.last_error or "Wallpaper closed unexpectedly")
            await asyncio.sleep(0.05)


def check_host(pet):
    host = pet._surface
    assert pet.settings.click_through and not pet.settings.draggable and not pet.settings.pinned
    if sys.platform == "darwin":
        from flet_anim.pet import _macos

        info = _macos.window_info(os.getpid(), pet.size, number=host.window.windowNumber())
        assert info and info.onscreen and info.layer == _macos.wallpaper_levels()[0], info
        assert (info.x, info.y, info.width, info.height) == (
            pet.settings.x,
            pet.settings.y,
            *pet.size,
        ), info
        assert host.window.ignoresMouseEvents()
        assert host.bitmap and not host.window.isKeyWindow()
        print(pet.backend, info, flush=True)
    elif sys.platform == "win32":
        from flet_anim.pet import _user32 as api

        host._desktop.verify(api, host.handle)
        assert api.is_visible(host.handle)
        print(pet.backend, host._desktop, flush=True)
    else:
        assert host.mapped and (host.handle or host.g.wayland)
        print(pet.backend, host.handle, pet.size, flush=True)


async def check_menu(pets, switch):
    from flet_anim.pet import _mac_wallpaper as mac
    from flet_anim.pet import _macos

    host = mac._host
    assert host and len(host.panels) == len(pets)
    if switch:
        for index in (1, 2, 0):
            host.menu.performActionForItemAtIndex_(index)
            await asyncio.sleep(0.12)
            for pet in pets:
                number = pet._surface.window.windowNumber()
                info = _macos.window_info(os.getpid(), pet.size, number=number)
                assert info and info.layer == host.levels[index], info
    host.menu.performActionForItemAtIndex_(4)
    await asyncio.sleep(0.2)
    counts = [p.player.frames_rendered for p in pets]
    await asyncio.sleep(0.25)
    assert not any(p.visible for p in pets)
    assert counts == [p.player.frames_rendered for p in pets]
    host.menu.performActionForItemAtIndex_(4)
    await asyncio.gather(*(moving(p) for p in pets))
    host.menu.performActionForItemAtIndex_(6)
    async with asyncio.timeout(15):
        await asyncio.gather(*(p.wait_closed() for p in pets))
    assert mac._host is None


async def check(files, switch):
    async with AsyncExitStack() as stack:
        pets = []
        for index, path in enumerate(files):
            pet = await stack.enter_async_context(
                await anim.summon(
                    path, mode="wallpaper", width=192, height=192, x=80 + 210 * index, y=152
                )
            )
            pets.append(pet)
        await asyncio.gather(*(moving(p) for p in pets))
        for pet in pets:
            check_host(pet)
        first = pets[0]
        await first.hide()
        await first.configure(scale=1.25, mirror=True, opacity=0.85)
        await first.move_to(48, 128)
        await first.show()
        await moving(first)
        check_host(first)
        if switch:
            generation = first.player._generation
            await first.set_mode("desktop")
            await moving(first)
            assert first.settings.draggable and not first.settings.click_through
            await first.set_mode("wallpaper")
            assert generation == first.player._generation
            await moving(first)
            check_host(first)
        if sys.platform == "darwin":
            await check_menu(pets, switch)
    assert not desktop._active and all(p.closed and not p.last_error for p in pets)
    print("Wallpaper playback and cleanup OK")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("models", nargs="*", type=Path)
    parser.add_argument("--switch", action="store_true", help="Also exercise foreground layers")
    args = parser.parse_args()
    asyncio.run(check(args.models or [anim.sample("gif"), anim.sample("apng")], args.switch))
