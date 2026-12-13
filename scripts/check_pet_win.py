"""Check real Win32 composition and pointer routing on a local interactive desktop.

Only our own windows receive messages. The test never moves the system cursor.
"""

import asyncio
import ctypes as c
import gc
import os
import sys
import threading
from ctypes import wintypes as w
from dataclasses import replace

import flet_anim as anim

if sys.platform != "win32":
    raise SystemExit("Run on an interactive Windows desktop")

from flet_anim.pet import _user32 as api
from flet_anim.pet._win32 import LayeredWindow

window_at = api._bind(api.user, "WindowFromPoint", w.HWND, w.POINT)
get_dc = api._bind(api.user, "GetDC", w.HANDLE, w.HWND)
release_dc = api._bind(api.user, "ReleaseDC", c.c_int, w.HWND, w.HANDLE)
color_at = api._bind(api.gdi, "GetPixel", w.DWORD, w.HANDLE, c.c_int, c.c_int)
visible = api._bind(api.user, "IsWindowVisible", w.BOOL, w.HWND)
is_window = api._bind(api.user, "IsWindow", w.BOOL, w.HWND)
foreground = api._bind(api.user, "GetForegroundWindow", w.HWND)
style = api._bind(api.user, "GetWindowLongPtrW", c.c_ssize_t, w.HWND, c.c_int)
process = api._bind(api.kernel, "GetCurrentProcess", w.HANDLE)
counts = api._bind(api.user, "GetGuiResources", w.DWORD, w.HANDLE, w.DWORD)
owner = api._bind(api.user, "GetWindowThreadProcessId", w.DWORD, w.HWND, c.c_void_p)


async def settle():
    await asyncio.sleep(0.08)
    c.WinDLL("dwmapi").DwmFlush()


async def composition():
    # Observe five points on a known test backdrop. Refuse to read any pixel
    # if an unrelated window covers that point.
    backdrop = LayeredWindow((144, 128), lambda *args: None)
    front = LayeredWindow((96, 72), lambda *args: None)
    try:
        base = await backdrop.open(anim.PetSettings(x=410, y=290, topmost=True))
        await backdrop.draw(anim.Frame(144, 128, bytes([15, 40, 80, 255]) * (144 * 128), {}, []))
        left, top = base.x + 20, base.y + 18
        opts = await front.open(anim.PetSettings(x=left, y=top, topmost=True))
        row = b"".join(
            bytes(value) * 32 for value in ([0, 0, 0, 0], [220, 80, 10, 255], [100, 40, 50, 128])
        )
        await front.draw(anim.Frame(96, 72, row * 72, {}, []))
        assert foreground() not in (front.handle, backdrop.handle)

        def expect(x, window, rgb):
            sx, sy = left + x, top + 34
            handle = window_at(w.POINT(sx, sy))
            if handle not in (front.handle, backdrop.handle):
                raise RuntimeError("Test surface obscured. Keep the desktop unlocked.")
            assert handle == window.handle, ("unexpected hit at", x)
            dc = get_dc(None)
            try:
                value = color_at(dc, sx, sy)
            finally:
                release_dc(None, dc)
            observed = tuple(value >> n & 255 for n in (0, 8, 16))
            assert max(abs(a - b) for a, b in zip(rgb, observed, strict=True)) <= 2, (observed, rgb)

        for mode in ("floating", "compatible", "panel", "desktop", "compatible", "floating"):
            await front.apply(replace(opts, mode=mode))
            await settle()
            if mode == "panel":
                expect(10, front, (19, 34, 55))
            else:
                expect(10, backdrop, (15, 40, 80))
            expect(42, front, (220, 80, 10))
            if mode == "compatible":
                expect(79, front, (199, 79, 99))
            elif mode != "panel":
                expect(79, front, (107, 60, 90))
        await front.apply(replace(opts, opacity=0.5))
        await settle()
        expect(42, front, (118, 60, 45))
        await front.apply(replace(opts, mirror=True))
        await settle()
        expect(79, backdrop, (15, 40, 80))
        expect(10, front, (107, 60, 90))
        await front.apply(replace(opts, click_through=True))
        await settle()
        assert window_at(w.POINT(left + 42, top + 34)) == backdrop.handle
        assert style(front.handle, -20) & 0x08
        print("Native color blending, color key, panel, mirror, opacity and click-through OK")
    finally:
        await front.close()
        await backdrop.close()


async def until(test):
    async with asyncio.timeout(5):
        while not test():
            await asyncio.sleep(0.01)


async def interactions():
    hits = []
    actor = anim.Spine(
        anim.sample(),
        animation="idle",
        width=162,
        height=162,
        fit=0.8,
        on_hit=hits.append,
        autoplay=False,
    )
    async with await anim.summon(actor, x=466, y=376, opacity=0.05) as pet:
        window = pet._surface.handle
        pid = w.DWORD()
        owner(window, c.byref(pid))
        assert pid.value == os.getpid()

        def send(msg, x=81, y=81, mask=0):
            api.check(api.post(window, msg, mask, (y << 16) | x))

        def drag():
            send(0x201, mask=1)
            send(0x200, x=121, y=108, mask=1)
            send(0x202)

        start = pet.settings
        send(0x201, mask=1)
        send(0x202)
        await until(lambda: bool(hits))
        assert hits[0].data["slot"] == "slot-body"
        drag()
        await until(lambda: pet.settings.x == start.x + 40)
        assert pet.settings.y == start.y + 27 and len(hits) == 1
        await pet.configure(draggable=False)
        fixed = pet.settings
        drag()
        send(0x20A, mask=120 << 16)
        await until(lambda: pet.settings.scale > 1)
        assert pet.settings.x + pet.size[0] // 2 == fixed.x + 81
        assert pet.settings.y + pet.size[1] == fixed.y + 162
        send(0x208)
        await until(lambda: not actor.paused)
        await pet.set_mode("desktop")
        assert not style(window, -20) & 0x08
        await pet.hide()
        assert not visible(window)
        await pet.show()
        assert visible(window)
        send(0x205)
        await asyncio.wait_for(pet.wait_closed(), 6)
        assert not is_window(window) and actor.renderer_pid is None
        print("Tap, drag, lock, wheel, middle-click, desktop ordering and right-click OK")


async def repeated():
    gc.collect()

    def resources():
        return tuple(counts(process(), n) for n in (0, 1))

    initial = resources()
    for _ in range(30):
        async with await anim.summon(
            anim.sample("gif"),
            width=64,
            height=64,
            opacity=0.01,
            click_through=True,
            autoplay=False,
        ) as pet:
            await pet.configure(scale=1.5, mode="compatible")
            await pet.set_mode("floating")
    gc.collect()
    end = resources()
    assert not any(t.name == "FletAnim-Window" for t in threading.enumerate())
    assert all(b <= a + 1 for a, b in zip(initial, end, strict=True)), (initial, end)
    print("30 cycles, GDI and USER handles", initial, "->", end)


async def main():
    old = api.dpi_context(-4) if api.dpi_context else None
    try:
        await composition()
        await interactions()
        await repeated()
    finally:
        if old:
            api.dpi_context(old)


if __name__ == "__main__":
    asyncio.run(main())
