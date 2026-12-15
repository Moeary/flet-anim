"""Exercise actual companion positions, hide/show and layout restore on local desktops.

Run from the checkout with: pixi run --locked python scripts/tools/check_pet_move.py
"""

from __future__ import annotations

import argparse
import asyncio
import ctypes as c
import os
import struct
import sys
import tempfile
import traceback
from dataclasses import dataclass
from pathlib import Path

import flet_anim as anim


@dataclass(frozen=True)
class Native:
    pid: int
    window: int
    x: int
    y: int
    visible: bool
    alpha: float | None = None
    mapped: bool | None = None
    regions: tuple[int, int] | None = None


def windows_state(pet, previous):
    from ctypes import wintypes as w

    from flet_anim.pet import _user32 as api

    surface = pet._surface
    native = pet.backend == "win32"
    pid = os.getpid() if native else surface._process.pid
    get_pid = api._bind(api.user, "GetWindowThreadProcessId", w.DWORD, w.HWND, c.POINTER(w.DWORD))
    bounds = api._bind(api.user, "GetWindowRect", w.BOOL, w.HWND, c.POINTER(w.RECT))
    visible = api._bind(api.user, "IsWindowVisible", w.BOOL, w.HWND)
    get_dpi = api._bind(api.user, "GetDpiForWindow", w.UINT, w.HWND)
    callback = c.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    enum_windows = api._bind(api.user, "EnumWindows", w.BOOL, callback, w.LPARAM)
    candidates = []

    @callback
    def collect(hwnd, _):
        proc = w.DWORD()
        get_pid(hwnd, c.byref(proc))
        if proc.value == pid:
            candidates.append(hwnd)
        return True

    desired = previous.window if previous else (surface.handle if native else None)
    old = api.dpi_context(-4) if api.dpi_context else None
    try:
        api.check(enum_windows(collect, 0))
        for hwnd in candidates:
            if desired is not None and hwnd != desired:
                continue
            rect = w.RECT()
            api.check(bounds(hwnd, c.byref(rect)))
            ratio = 1 if native else get_dpi(hwnd) / 96
            if not desired and abs((rect.right - rect.left) / ratio - pet.size[0]) > 3:
                continue
            return Native(
                pid, hwnd, round(rect.left / ratio), round(rect.top / ratio), bool(visible(hwnd))
            )
    finally:
        if old:
            api.dpi_context(old)
    return None


def x11_state(pet):
    from check_pet_x11 import mapped, rectangles

    # Read X11 metadata using the XCB connection that owns the pet's shape.
    # This is an X11 position test. Wayland compositors own global placement.
    surface = pet._surface
    shape = surface._shape
    if shape is None or not shape.window:
        raise RuntimeError(
            "Position verification requires X11 with SHAPE. Use check_wayland.py for Wayland."
        )
    handle = shape.window
    call = shape.x.xcb_translate_coordinates
    call.argtypes = [c.c_void_p, c.c_uint32, c.c_uint32, c.c_int16, c.c_int16]
    call.restype = c.c_uint32
    reply = shape.x.xcb_translate_coordinates_reply
    reply.argtypes = [c.c_void_p, c.c_uint32, c.c_void_p]
    reply.restype = c.c_void_p
    geometry = shape._request("get_geometry", handle)
    if not geometry:
        return None
    root = struct.unpack_from("=I", geometry, 8)[0]
    coords = shape._request("translate_coordinates", handle, root, 0, 0)
    if not coords:
        return None
    x, y = struct.unpack_from("=hh", coords, 12)
    # On X11 Flet can leave an invisible GTK window mapped. The library
    # then explicitly clears both bounding and pointer-input SHAPE regions.
    is_mapped = mapped(shape)
    bounds, inputs = len(rectangles(shape, 0)), len(rectangles(shape, 2))
    return Native(
        surface._process.pid,
        handle,
        x,
        y,
        is_mapped and bounds > 0,
        mapped=is_mapped,
        regions=(bounds, inputs),
    )


def observe(pet, previous=None):
    surface = pet._surface
    if sys.platform == "darwin":
        from flet_anim.pet._macos import client_pid, is_onscreen, running, window_info

        pid = client_pid(surface._pid_file)
        if not running(pid):
            raise RuntimeError(f"The actual Flet app {pid} has exited")
        item = window_info(pid, pet.size, number=previous.window if previous else None)
        if item is None:
            return None
        return Native(
            pid,
            item.number,
            item.x,
            item.y,
            item.alpha > 0 and is_onscreen(item),
            item.alpha,
        )
    if sys.platform == "win32":
        return windows_state(pet, previous)
    if sys.platform == "linux":
        return x11_state(pet)
    raise RuntimeError("This verification requires a supported desktop")


def check_alive(pets, pet, player):
    if pet.closed or pet.last_error or pet.close_error or pets.get("orbit") is not pet:
        raise RuntimeError(
            f"Lost pet: closed={pet.closed}, error={pet.last_error!r}, cleanup={pet.close_error!r}"
        )
    if not player.mounted or pet.player is not player:
        raise RuntimeError("Player was detached or replaced")
    if pet.backend == "flet":
        surface = pet._surface
        if surface._page is None or surface._server.session is not surface._page.session:
            raise RuntimeError("Desktop client session was disconnected")
        if sys.platform != "darwin" and surface._process.returncode is not None:
            raise RuntimeError(f"Desktop client exited: {surface._process.returncode}")


async def check_state(pets, pet, player, phase, target, visible, previous=None, *, wait=2):
    deadline = asyncio.get_running_loop().time() + wait
    while True:
        check_alive(pets, pet, player)
        native = observe(pet, previous)
        if native and previous and (native.pid, native.window) != (previous.pid, previous.window):
            raise RuntimeError(f"Client identity changed: {previous} -> {native}")
        if native is not None:
            if (native.x, native.y) == target and native.visible == visible:
                if (visible or native.alpha in (0, None)) and (
                    visible or native.regions in (None, (0, 0))
                ):
                    break
        if asyncio.get_running_loop().time() >= deadline:
            raise RuntimeError(f"{phase}: expected {target} visible={visible}, observed {native}")
        await asyncio.sleep(0.05)
    assert (pet.settings.x, pet.settings.y) == target, (pet.settings, native)
    assert pet.visible == pet.settings.visible == visible
    if sys.platform == "darwin":
        assert abs(native.alpha - (pet.settings.opacity if visible else 0)) < 0.01
        if not visible:
            assert pet._surface._page.window.ignore_mouse_events
    print(phase, native, "frames", player.frames_rendered, flush=True)
    return native


def make_player(sample):
    return anim.Player(anim.sample(sample), width=192, height=192)


async def continued_frames(pets, pet, player):
    count = player.frames_rendered
    await asyncio.sleep(0.5)
    check_alive(pets, pet, player)
    middle = player.frames_rendered
    await asyncio.sleep(0.5)
    check_alive(pets, pet, player)
    end = player.frames_rendered
    if not count < middle < end:
        raise AssertionError(
            f"Playback did not continue across both half-seconds: {count}, {middle}, {end}"
        )
    return end - count


async def trial(move, args):
    async with anim.PetManager(backend=args.backend) as pets:
        pet = await pets.summon(
            "orbit", make_player(args.sample), x=64, y=100, opacity=0.35, click_through=True
        )
        player = pet.player
        renderer = player.renderer_pid
        await asyncio.sleep(2)
        target = (64, 100)
        native = await check_state(pets, pet, player, "start", target, True)
        if move:
            target = (212, 170)
            await pet.move_to(*target)
        await asyncio.sleep(1)
        await check_state(pets, pet, player, "before hide", target, True, native)
        await pet.hide()
        # Give an in-flight frame a chance to drain, then require a parked clock.
        await asyncio.sleep(0.2)
        check_alive(pets, pet, player)
        parked = player.frames_rendered
        await asyncio.sleep(0.5)
        assert player.frames_rendered == parked, "Frames continued while hidden"
        await check_state(pets, pet, player, "hidden", target, False, native, wait=0)
        await pet.show()
        delta = await continued_frames(pets, pet, player)
        await check_state(pets, pet, player, "resumed", target, True, native, wait=0)
        assert player.renderer_pid == renderer, "Renderer process was replaced"
        print("PASS", "moved" if move else "stationary", "new frames", delta, flush=True)
    await pet.wait_closed()
    assert pet.closed and not player.mounted and not pets
    await verify_retired(pet, native)


async def verify_retired(pet, native):
    if sys.platform == "darwin":
        from flet_anim.pet._macos import running

        async with asyncio.timeout(4):
            while running(native.pid):
                await asyncio.sleep(0.05)
    elif pet.backend == "flet":
        assert pet._surface._process.returncode == 0
    else:
        assert pet._surface.handle is None


async def layout(args):
    with tempfile.TemporaryDirectory() as tmp:
        async with anim.PetManager(backend=args.backend) as pets:
            old = await pets.summon(
                "orbit", make_player(args.sample), x=64, y=100, opacity=0.35, click_through=True
            )
            native = await check_state(pets, old, old.player, "layout start", (64, 100), True)
            await old.move_to(212, 170)
            await check_state(pets, old, old.player, "layout moved", (212, 170), True, native)
            await old.hide()
            await asyncio.sleep(0.7)
            await check_state(pets, old, old.player, "layout hidden", (212, 170), False, native)
            saved = await pets.save(Path(tmp) / "room.json")
            await pets.restore(saved, replace=True)
            pet = pets["orbit"]
            assert old.closed and old is not pet
            await verify_retired(old, native)
            player = pet.player
            hidden = await check_state(pets, pet, player, "restored hidden", (212, 170), False)
            count = player.frames_rendered
            await asyncio.sleep(0.7)
            assert player.frames_rendered == count, "A hidden player continued to stream"
            await pet.show()
            await continued_frames(pets, pet, player)
            await check_state(pets, pet, player, "restored visible", (212, 170), True, hidden)
        await verify_retired(pet, hidden)
    print("PASS restored layout and disposal", flush=True)


async def main(args):
    failed = []
    cases = [("move=" + str(move), trial(move, args)) for move in (False, True, False, True)]
    cases.append(("restore", layout(args)))
    for name, exercise in cases:
        try:
            async with asyncio.timeout(args.timeout):
                await exercise
        except Exception as exc:
            exc.add_note("Pet lifecycle case " + name)
            traceback.print_exc()
            failed.append(exc)
    if failed:
        raise ExceptionGroup("Pet lifecycle verification failed", failed)
    print("PASS 2 stationary, 2 moved, 1 layout", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", choices=["auto", "win32", "flet"], default="auto")
    parser.add_argument("--sample", choices=["gif", "aseprite", "spine"], default="gif")
    parser.add_argument("--timeout", type=float, default=25, help="Per-case timeout in seconds")
    asyncio.run(main(parser.parse_args()))
