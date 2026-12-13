"""Additional local Flet desktop client, independent of the application's main page."""

import asyncio
import logging
import os
import secrets
import struct
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from typing import Any

import flet as ft

from ..core.session import Frame, finish_cleanup
from ..core.view import _FrameImage
from ._window import Notify, PetMode, PetSettings, Point


class FletWindow:
    """Keep desktop-client integration isolated from renderer and page lifetimes."""

    name = "flet"

    def __init__(self, logical: Point, notify: Notify):
        self._logical = logical
        self._notify = notify
        self._page: ft.Page | None = None
        self._server: Any = None
        self._process: asyncio.subprocess.Process | None = None
        self.exit_code: int | None = None
        self._pid_file: str | None = None
        self._wait: asyncio.Task | None = None
        self._ready: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        self._image = _FrameImage(fit=ft.BoxFit.CONTAIN, ready_timeout=20)
        self._container = ft.Container(self._image)
        self._options = PetSettings()
        self._shown = False
        self._placed = asyncio.Event()
        self._mapped = asyncio.Event()
        self._hidden = asyncio.Event()
        self._x11 = (
            sys.platform == "linux"
            and bool(os.getenv("DISPLAY"))
            and (not os.getenv("WAYLAND_DISPLAY") or os.getenv("GDK_BACKEND") == "x11")
        )
        self._title = "FletAnim Pet " + secrets.token_hex(6) if self._x11 else "FletAnim · Pet"
        self._mask_lock = asyncio.Lock()
        self._shape: Any = None
        self._last: Frame | None = None

    async def open(self, settings: PetSettings) -> PetSettings:
        if sys.platform == "linux" and not (os.getenv("DISPLAY") or os.getenv("WAYLAND_DISPLAY")):
            raise RuntimeError("A local X11 or Wayland desktop is required to open a pet")
        try:
            from flet.messaging.flet_socket_server import FletSocketServer
            from flet_desktop import open_flet_view_async
        except ImportError as exc:
            raise RuntimeError(
                'Install "flet[desktop]==1.1.4" for additional Flet windows'
            ) from exc

        self._options = settings
        self._server = FletSocketServer(
            loop=asyncio.get_running_loop(),
            executor=ThreadPoolExecutor(max_workers=2),
            on_session_created=self._connected,
        )
        await self._server.start()

        async def launch():
            self._process, self._pid_file = await open_flet_view_async(
                self._server.page_url, None, True
            )

        await finish_cleanup(asyncio.create_task(launch()))
        self._wait = asyncio.create_task(self._wait_for_exit())
        await self._ready
        return self._options

    async def _wait_for_exit(self):
        assert self._process is not None
        code = await self._process.wait()
        self.exit_code = code
        if not self._ready.done():
            self._ready.set_exception(
                RuntimeError(f"Flet desktop client exited before setup ({code})")
            )
        self._notify("close", 0, 0)

    async def _connected(self, session):
        if self._ready.done():
            return
        try:
            page = session.page
            self._page = page
            page.title = self._title
            page.padding = page.spacing = 0
            win = page.window
            win.visible = False
            # A zero-alpha NSWindow may be treated as occluded. RawImage
            # then waits for a visible application before sending more frames.
            win.opacity = (
                self._options.opacity if sys.platform == "darwin" and self._options.visible else 0
            )
            win.frameless = True
            win.title_bar_hidden = True
            win.title_bar_buttons_hidden = True
            win.resizable = win.maximizable = win.minimizable = False
            win.skip_task_bar = True
            win.shadow = False
            win.focused = False
            win.prevent_close = True
            win.on_event = self._event
            self._set(page, self._options)
            page.add(
                ft.GestureDetector(
                    content=self._container,
                    on_pan_start=self._drag,
                    on_hover=self._hover,
                    on_tap_up=self._tap,
                    on_secondary_tap=lambda _: self._notify("close", 0, 0),
                    on_tertiary_tap_up=lambda _: self._notify("pause", 0, 0),
                    on_scroll=self._wheel,
                    hover_interval=20,
                )
            )
            await win.wait_until_ready_to_show()
            if sys.platform != "linux":
                # An unchanged size on some clients produces no resize event.
                with suppress(TimeoutError):
                    await asyncio.wait_for(self._placed.wait(), timeout=0.75)
            self._set(page, self._options)
            win.visible = True
            page.update()
            if sys.platform == "linux":
                # GTK can acknowledge RawImage frames before its first map.
                await win.to_front()
            if not self._ready.done():
                self._ready.set_result(None)
        except Exception as exc:
            if not self._ready.done():
                self._ready.set_exception(exc)

    async def _event(self, event):
        if event.type in (ft.WindowEventType.RESIZED, ft.WindowEventType.RESIZE):
            self._placed.set()
        elif event.type == ft.WindowEventType.SHOW:
            self._mapped.set()
            self._hidden.clear()
        elif event.type == ft.WindowEventType.HIDE:
            self._mapped.clear()
            self._hidden.set()
        elif event.type == ft.WindowEventType.CLOSE:
            self._notify("close", 0, 0)
        elif self._page is not None and event.type in (
            ft.WindowEventType.MOVE,
            ft.WindowEventType.MOVED,
        ):
            win = self._page.window
            if win.left is not None and win.top is not None:
                self._notify("move", round(win.left), round(win.top))

    async def _drag(self, event):
        if self._options.draggable and self._page is not None:
            await self._page.window.start_dragging()

    def _hover(self, event):
        if (p := event.local_position) is not None:
            self._notify("hover", int(p.x), int(p.y))

    def _tap(self, event):
        if (p := event.local_position) is not None:
            self._notify("tap", int(p.x), int(p.y))

    def _wheel(self, event):
        if event.scroll_delta.y:
            self._notify("wheel", 1 if event.scroll_delta.y < 0 else -1, 0)

    def _set(self, page: ft.Page, opts: PetSettings):
        win = page.window
        w, h = opts.size(self._logical)
        win.width = self._image.width = self._container.width = w
        win.height = self._image.height = self._container.height = h
        self._container.scale = ft.Scale(scale_x=-1 if opts.mirror else 1, scale_y=1)
        if opts.x is None:
            win.alignment = ft.Alignment.BOTTOM_RIGHT
        else:
            win.alignment = None
            win.left, win.top = opts.x, opts.y
        solid = opts.mode == PetMode.PANEL or (opts.mode == PetMode.COMPATIBLE and not self._x11)
        win.bgcolor = page.bgcolor = "#132237" if solid else ft.Colors.TRANSPARENT
        win.always_on_top = opts.pinned
        win.ignore_mouse_events = opts.click_through or not opts.visible
        if self._shown:
            win.opacity = opts.opacity if opts.visible else 0
            win.visible = opts.visible

    def _update_shape(self, frame: Frame, settings: PetSettings):
        try:
            if self._shape is None:
                from ._x11 import Shape

                if not self._process:
                    return
                self._shape = Shape()
                if not self._shape.attach(self._process.pid, self._title):
                    raise OSError("No matching X11 client or SHAPE support")
            self._shape.update(frame, settings)
        except (ImportError, OSError, ValueError, AttributeError, struct.error) as exc:
            self._x11 = False
            if self._shape is not None:
                self._shape.close()
                self._shape = None
            logging.getLogger(__name__).warning("Using ordinary Flet window input: %s", exc)

    async def _mask(self):
        async with self._mask_lock:
            if self._last is not None and self._x11:
                await finish_cleanup(
                    asyncio.create_task(
                        asyncio.to_thread(self._update_shape, self._last, self._options)
                    )
                )

    async def draw(self, frame: Frame) -> None:
        page = self._page
        if page is None:
            raise RuntimeError("Flet desktop window is not open")
        await self._image.render_rgba(frame.width, frame.height, frame.pixels, premultiplied=True)
        if self._x11:
            self._last = frame
            await self._mask()
            if not self._x11 and self._options.mode == PetMode.COMPATIBLE:
                self._set(page, self._options)
                page.update()
        if not self._shown:
            # The macOS window_manager plugin emits focus, not SHOW. Hiding
            # and showing an already visible NSWindow can strand its image
            # channel behind an asynchronous hide event.
            if sys.platform == "win32" and not self._mapped.is_set():
                with suppress(TimeoutError):
                    await asyncio.wait_for(self._mapped.wait(), timeout=0.5)
                if not self._mapped.is_set():
                    page.window.visible = False
                    page.update()
                    await page.window.wait_until_ready_to_show()
                    page.window.visible = True
            self._shown = True
            self._set(page, self._options)
            page.update()

    async def apply(self, settings: PetSettings) -> PetSettings:
        page = self._page
        if page is None:
            raise RuntimeError("Flet desktop window is not open")
        old = self._options
        self._options = settings
        self._set(page, settings)
        page.update()
        if settings.visible and not old.visible and sys.platform == "linux":
            await page.window.to_front()
        if self._x11:
            if settings.scale != old.scale:
                await page.window.wait_until_ready_to_show()
            await self._mask()
        return settings

    async def close(self) -> None:
        page, self._page = self._page, None
        process = self._process
        async with self._mask_lock:
            self._last = None
            if self._shape is not None:
                self._shape.close()
                self._shape = None
        try:
            if page is not None and process is not None and process.returncode is None:
                if sys.platform == "linux":
                    # Let GTK detach the native surface before destroying the Flutter
                    # engine. Destroying during a pending redraw can race its raster thread.
                    if self._shown and page.app_visible:
                        with suppress(Exception):
                            await asyncio.wait_for(self._image.clear(), timeout=1.5)
                    with suppress(Exception):
                        page.window.visible = False
                        page.update()
                        await asyncio.wait_for(self._hidden.wait(), timeout=1)
                    await asyncio.sleep(0.2)
                else:
                    with suppress(Exception):
                        page.controls.clear()
                        page.update()
                with suppress(Exception):
                    await asyncio.wait_for(page.window.destroy(), timeout=2)
            self._image.release_channel()
            self._container.content = None
            self._image = _FrameImage()
            if process is not None and process.returncode is None:
                with suppress(TimeoutError):
                    await asyncio.wait_for(process.wait(), timeout=2)
                if process.returncode is None:
                    with suppress(ProcessLookupError):
                        process.terminate()
                    try:
                        await asyncio.wait_for(process.wait(), timeout=2)
                    except TimeoutError:
                        with suppress(ProcessLookupError):
                            process.kill()
                        await process.wait()
            if self._pid_file:
                from flet_desktop import close_flet_view

                close_flet_view(self._pid_file)
        finally:
            if self._wait is not None:
                await asyncio.gather(self._wait, return_exceptions=True)
            if self._server is not None:
                await self._server.close()
                self._server = None
