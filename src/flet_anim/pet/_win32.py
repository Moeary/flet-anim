"""A focus-free layered tool window, on a private Windows message thread."""

import asyncio
import ctypes as c
import logging
import queue
import sys
import threading
from concurrent.futures import Future
from ctypes import wintypes as w
from dataclasses import replace

from PIL import Image

from ..core.session import Frame
from . import _user32 as api
from ._explorer import DesktopHost, desktop_host
from ._window import Notify, PetMode, PetSettings, Point, position

if sys.platform != "win32":
    raise ImportError("The layered window presenter requires Windows")

log = logging.getLogger(__name__)
# Window styles and message constants from WinUser.h.
_POPUP = 0x80000000
_CHILD = 0x40000000
_TOOL = 0x80 | 0x08000000  # WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
_LAYER = 0x80000
_THROUGH = 0x20
_NOACTIVATE = 0x10
_NOZORDER = 0x04
_NOSIZE = 0x01
_DRAW, _EXIT = 0x8000 + 1, 0x8000 + 2
_KEY = (1, 0, 1)
_COLORREF = 0x010001


def _pixels(frame: Frame, size: Point, settings: PetSettings) -> bytes:
    image = Image.frombytes("RGBa", (frame.width, frame.height), frame.pixels)
    if image.size != size:
        image = image.resize(size, Image.Resampling.BILINEAR)
    if settings.mirror:
        image = image.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    if settings.mode == PetMode.COMPATIBLE:
        # GDI color keying needs straight RGB and a binary contour.
        rgba = image.convert("RGBA")
        result = Image.new("RGB", size, _KEY)
        mask = rgba.getchannel("A").point([0] * 48 + [255] * 208)
        result.paste(rgba.convert("RGB"), mask=mask)
        return result.tobytes("raw", "BGRX")
    if settings.mode == PetMode.PANEL:
        result = Image.new("RGB", size, "#132237")
        result.paste(image.convert("RGBA"), mask=image.getchannel("a"))
        return result.tobytes("raw", "BGRX")
    return image.tobytes("raw", "BGRa")


def _work(settings: PetSettings, size: Point) -> tuple[PetSettings, tuple[int, int, int, int]]:
    rect = w.RECT()
    if settings.x is not None and settings.y is not None:
        rect = w.RECT(settings.x, settings.y, settings.x + size[0], settings.y + size[1])
    info = api.Monitor(c.sizeof(api.Monitor))
    screen = api.monitor(c.byref(rect), 2 if settings.x is not None else 1)
    api.check(api.monitor_info(screen, c.byref(info)))
    area = info.work
    bounds = (area.left, area.top, area.right, area.bottom)
    x, y = position(bounds, size, settings.x, settings.y)
    return replace(settings, x=x, y=y), bounds


class LayeredWindow:
    name = "win32"

    def __init__(self, logical: Point, notify: Notify):
        self._logical = logical
        self._notify = notify
        self._ready: Future[PetSettings] = Future()
        self._jobs: queue.SimpleQueue[tuple[Future, Frame | PetSettings]] = queue.SimpleQueue()
        self._stopping = threading.Event()
        self._thread = threading.Thread(target=self._main, daemon=True, name="FletAnim-Window")
        self.handle: int | None = None
        self._options = PetSettings()
        self._pixels = c.c_void_p()
        self._bitmap = None
        self._original = None
        self._dc = None
        self._dimensions = (0, 0)
        self._frame: Frame | None = None
        self._shown = False
        self._desktop: DesktopHost | None = None
        self._down: Point | None = None
        self._moved = False

    async def open(self, settings: PetSettings) -> PetSettings:
        self._options = settings
        self._thread.start()
        return await asyncio.wrap_future(self._ready)

    async def _submit(self, value):
        handle = self.handle
        if not handle or self._stopping.is_set():
            raise RuntimeError("Window is closed")
        job: Future = Future()
        self._jobs.put((job, value))
        if not api.post(handle, _DRAW, 0, 0):
            job.cancel()
            raise c.WinError(c.get_last_error())
        return await asyncio.wrap_future(job)

    async def draw(self, frame: Frame) -> None:
        await self._submit(frame)

    async def apply(self, settings: PetSettings) -> PetSettings:
        return await self._submit(settings)

    async def close(self) -> None:
        self._stopping.set()
        if self.handle:
            api.post(self.handle, _EXIT, 0, 0)
        if self._thread.is_alive():
            await asyncio.to_thread(self._thread.join, 5)
            if self._thread.is_alive():
                raise TimeoutError("Windows did not release the desktop pet")

    def _main(self):
        # A thread-local context keeps the Flet app's DPI settings unchanged.
        old_dpi = api.dpi_context(-4) if api.dpi_context is not None else None
        proc = api.WNDPROC(self._dispatch)
        name = f"FletAnimPet_{id(self):x}"
        instance = api.module(None)
        atom = None
        try:
            wc = api.WindowClass()
            wc.proc = proc
            wc.instance = instance
            wc.name = name
            wc.cursor = api.cursor(None, 32512)
            atom = api.check(api.register(c.byref(wc)))
            self._dc = api.check(api.dc(None))
            size = self._options.size(self._logical)
            options, self.workarea = _work(self._options, size)
            if options.mode == PetMode.WALLPAPER:
                self._desktop = desktop_host(api)
                self.name = "explorer-wallpaper"
            self.handle = api.check(
                api.create(
                    _TOOL | _LAYER | (_THROUGH if self._desktop else 0),
                    name,
                    "FletAnim",
                    _CHILD if self._desktop else _POPUP,
                    options.x,
                    options.y,
                    *size,
                    self._desktop.parent if self._desktop else None,
                    None,
                    instance,
                    None,
                )
            )
            self._configure(options, first=True)
            if self._ready.set_running_or_notify_cancel():
                self._ready.set_result(options)
            msg = w.MSG()
            while not self._stopping.is_set():
                code = api.receive(c.byref(msg), None, 0, 0)
                if code < 0:
                    raise c.WinError(c.get_last_error())
                if not code:
                    break
                api.dispatch(c.byref(msg))
        except Exception as exc:
            if not self._ready.done() and self._ready.set_running_or_notify_cancel():
                self._ready.set_exception(exc)
            elif not self._stopping.is_set():
                log.exception("Desktop window failed")
        finally:
            self._stopping.set()
            if self.handle:
                api.destroy(self.handle)
                self.handle = None
            if self._bitmap:
                api.select(self._dc, self._original)
                api.delete_object(self._bitmap)
                self._bitmap = None
            if self._dc:
                api.delete_dc(self._dc)
            self._frame = None
            if atom:
                api.unregister(name, instance)
            if old_dpi and api.dpi_context is not None:
                api.dpi_context(old_dpi)
            while not self._jobs.empty():
                job, _ = self._jobs.get()
                if job.set_running_or_notify_cancel():
                    job.set_exception(RuntimeError("Desktop window closed"))
            self._notify("close", 0, 0)

    def _allocate(self, size: Point):
        if size == self._dimensions:
            return
        # Negative height is a top-down, tightly packed 32-bit DIB.
        info = api.BitmapInfo(40, size[0], -size[1], 1, 32)
        address = c.c_void_p()
        bitmap = api.check(api.dib(self._dc, c.byref(info), 0, c.byref(address), None, 0))
        previous = api.select(self._dc, bitmap)
        if not previous:
            api.delete_object(bitmap)
            raise c.WinError(c.get_last_error())
        if self._bitmap:
            api.delete_object(self._bitmap)
        else:
            self._original = previous
        self._bitmap, self._pixels, self._dimensions = bitmap, address, size

    def _write(self, frame: Frame):
        opts = self._options
        size = opts.size(self._logical)
        self._allocate(size)
        data = _pixels(frame, size, opts)
        c.memmove(self._pixels, data, len(data))
        self._frame = frame
        if opts.mode in (PetMode.COMPATIBLE, PetMode.PANEL):
            api.check(api.invalidate(self.handle, None, False))
            api.update(self.handle)
        else:
            point = w.POINT(opts.x or 0, opts.y or 0)
            dimensions = w.SIZE(*size)
            origin = w.POINT()
            blend = api.Blend(0, 0, max(1, round(opts.opacity * 255)), 1)
            api.check(
                api.layered(
                    self.handle,
                    None,
                    None if self._desktop else c.byref(point),
                    c.byref(dimensions),
                    self._dc,
                    c.byref(origin),
                    0,
                    c.byref(blend),
                    2,
                )
            )
        if opts.visible and not self._shown:
            api.show(self.handle, 4)  # SW_SHOWNOACTIVATE
            if self._desktop:
                self._place_desktop(opts, size)
            if opts.pinned:
                api.check(api.position(self.handle, -1, 0, 0, 0, 0, _NOACTIVATE | _NOSIZE | 2))
            self._shown = True

    def _place_desktop(self, opts: PetSettings, size: Point):
        assert self._desktop and self.handle
        x, y = self._desktop.origin(api, self.handle, opts.x or 0, opts.y or 0)
        api.check(api.position(self.handle, self._desktop.after, x, y, *size, _NOACTIVATE))
        self._desktop.verify(api, self.handle)

    def _configure(self, opts: PetSettings, *, first=False):
        old = self._options
        size = opts.size(self._logical)
        if not first:
            opts, self.workarea = _work(opts, size)
        self._options = opts
        if self._down is not None and (
            opts.click_through or not opts.visible or not opts.draggable
        ):
            self._down = None
            api.release()
        legacy = opts.mode in (PetMode.COMPATIBLE, PetMode.PANEL)
        was_legacy = old.mode in (PetMode.COMPATIBLE, PetMode.PANEL)
        if not opts.visible and self._shown:
            api.show(self.handle, 0)
            self._shown = False
        if first or old.click_through != opts.click_through or legacy != was_legacy:
            style = _TOOL | (_THROUGH if opts.click_through else 0)
            if not first and was_legacy != legacy:
                # SetLayeredWindowAttributes and UpdateLayeredWindow require a
                # fresh WS_EX_LAYERED transition when crossing rendering paths.
                api.check(api.style(self.handle, -20, style))
            api.check(api.style(self.handle, -20, style | _LAYER))
        if legacy:
            flags = 2 | (1 if opts.mode == PetMode.COMPATIBLE else 0)
            api.check(
                api.attributes(self.handle, _COLORREF, max(1, round(opts.opacity * 255)), flags)
            )
        flags = _NOACTIVATE if first or opts.pinned != old.pinned else _NOACTIVATE | _NOZORDER
        if self._desktop:
            self._place_desktop(opts, size)
        else:
            api.check(
                api.position(self.handle, -1 if opts.pinned else -2, opts.x, opts.y, *size, flags)
            )
        if self._frame is not None and opts.visible:
            self._write(self._frame)
        return opts

    def _run_job(self):
        job, change = self._jobs.get_nowait()
        if not job.set_running_or_notify_cancel():
            return
        try:
            if isinstance(change, Frame):
                self._write(change)
                job.set_result(None)
            else:
                job.set_result(self._configure(change))
        except Exception as exc:
            job.set_exception(exc)

    def _paint(self, hwnd):
        paint = api.Paint()
        dest = api.begin(hwnd, c.byref(paint))
        try:
            if self._bitmap and self._options.mode in (PetMode.COMPATIBLE, PetMode.PANEL):
                api.check(api.copy(dest, 0, 0, *self._dimensions, self._dc, 0, 0, 0x00CC0020))
        finally:
            api.end(hwnd, c.byref(paint))

    def _pointer(self, hwnd, msg, x, y):
        if self._options.click_through or not self._options.visible:
            return
        if msg == 0x0201:  # WM_LBUTTONDOWN
            self._down = (x, y)
            self._moved = False
            api.capture(hwnd)
        elif msg == 0x0200:  # WM_MOUSEMOVE
            if self._down is not None:
                dx, dy = x - self._down[0], y - self._down[1]
                if abs(dx) + abs(dy) >= 5:
                    self._moved = True
                if self._moved and self._options.draggable:
                    current = self._options
                    px, py = (current.x or 0) + dx, (current.y or 0) + dy
                    api.check(
                        api.position(hwnd, None, px, py, 0, 0, _NOACTIVATE | _NOZORDER | _NOSIZE)
                    )
                    self._options = replace(current, x=px, y=py)
                    self._notify("move", px, py)
            else:
                self._notify("hover", x, y)
        elif msg == 0x0202:  # WM_LBUTTONUP
            if self._down is not None:
                self._down = None
                api.release()
                if not self._moved:
                    self._notify("tap", x, y)
        elif msg == 0x0205:  # WM_RBUTTONUP
            self._notify("close", 0, 0)
        elif msg == 0x0208:  # WM_MBUTTONUP
            self._notify("pause", 0, 0)

    def _dispatch(self, hwnd, msg, wp, lp):
        try:
            if msg == _DRAW:
                self._run_job()
            elif msg == _EXIT:
                self._stopping.set()
            elif msg == 0x0010:  # WM_CLOSE
                self._notify("close", 0, 0)
            elif msg == 0x0002:  # WM_DESTROY
                api.quit_loop(0)
            elif msg == 0x000F:  # WM_PAINT
                self._paint(hwnd)
            elif msg == 0x0014:  # WM_ERASEBKGND
                return 1
            elif msg == 0x0021:  # WM_MOUSEACTIVATE
                return 3
            elif msg == 0x0215:  # WM_CAPTURECHANGED
                self._down = None
            elif msg == 0x020A:  # WM_MOUSEWHEEL
                delta = c.c_short(wp >> 16).value
                if delta:
                    self._notify("wheel", 1 if delta > 0 else -1, 0)
            elif msg in (0x0200, 0x0201, 0x0202, 0x0205, 0x0208):
                self._pointer(hwnd, msg, c.c_short(lp).value, c.c_short(lp >> 16).value)
            else:
                return api.default(hwnd, msg, wp, lp)
        except Exception:
            log.exception("Desktop window message failed")
            self._notify("close", 0, 0)
        return 0
