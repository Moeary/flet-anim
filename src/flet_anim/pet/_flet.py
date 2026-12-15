"""Additional local Flet desktop client, independent of the application's main page."""

import asyncio
import logging
import os
import secrets
import struct
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from dataclasses import replace
from typing import Any

import flet as ft

from ..core.session import Frame, finish_cleanup, wait_awake
from ..core.view import _FrameImage
from ._window import Notify, PetMode, PetSettings, Point

# Tallest menu bar in points, next to the camera of a scaled display, plus a margin.
MENU_BAR = 64


def _lower_right(info: Any) -> bool:
    """Whether a window reaches into the lower right quarter of its display."""
    from ._macos import screen_of

    screen = screen_of(info)
    if screen is None:
        return False
    left, top, right, bottom = screen
    return info.x + info.width > (left + right) / 2 and info.y + info.height > (top + bottom) / 2


def _below_menu_bar(info: Any, requested: int) -> bool:
    """Whether macOS stopped a window that was asked to cover the menu bar."""
    from ._macos import screen_of

    screen = screen_of(info)
    return screen is not None and requested < info.y <= screen[1] + MENU_BAR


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
        self._client_pid: int | None = None
        self._window_number: int | None = None
        self._placing = False
        self._placement_version = 0
        self._presentation = asyncio.Lock()
        self._wait: asyncio.Task | None = None
        self._ready: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        self._image = _FrameImage(fit=ft.BoxFit.CONTAIN, ready_timeout=20, ack_timeout=None)
        self._container = ft.Container(self._image)
        self._options = PetSettings()
        self._shown = False
        self._placed = asyncio.Event()
        self._last_event = 0.0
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
            from .._flet_extra import requirement
            from .._python import has_python

            needed = f'"{requirement("desktop")}"'
            raise RuntimeError(
                f"Install {needed} for additional Flet windows"
                if has_python()
                else f"Add {needed} to the dependencies of the application. "
                "Desktop pets open additional Flet windows."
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
        if sys.platform == "darwin":
            from ._macos import client_pid

            self._client_pid = client_pid(self._pid_file)
            if settings.x is not None and not settings.visible:
                # A parked layout has no Flutter paint to await.
                self._options = await self._confirm_mac_position(settings)
        return self._options

    async def _wait_for_exit(self):
        assert self._process is not None
        code = await self._process.wait()
        # open -W is a launcher on macOS. Its status alone does not identify
        # the app, and retiring an active session would destroy its window.
        if sys.platform == "darwin" and code == 0 and self._ready.done():
            from ._macos import running

            try:
                while self._page is not None and self._server.session is not None:
                    if self._client_pid is not None and not running(self._client_pid):
                        break
                    await asyncio.sleep(0.1)
            except Exception:
                self._notify("exit", code, 0)
                raise
        self.exit_code = code
        if not self._ready.done():
            self._ready.set_exception(
                RuntimeError(f"Flet desktop client exited before setup ({code})")
            )
        self._notify("exit", code, 0)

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
            win.opacity = (
                self._options.opacity if sys.platform == "darwin" and self._options.visible else 0
            )
            win.frameless = True
            win.title_bar_hidden = True
            win.title_bar_buttons_hidden = True
            win.on_event = self._event
            if sys.platform == "darwin":
                # The client applies the size before the title bar of the same
                # update, and AppKit then takes the height of that bar off the
                # window. Finish the style before the geometry. The other options
                # must not come first: AppKit reports a window that cannot be
                # resized as maximized, and Flet then ignores its size.
                page.update()
                await self._settle()
            win.resizable = win.maximizable = win.minimizable = False
            win.skip_task_bar = True
            win.shadow = False
            win.focused = False
            win.prevent_close = True
            # Give Flutter a correctly sized image from the first layout.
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
            if sys.platform == "win32":
                # An unchanged size on some clients produces no resize event.
                with suppress(TimeoutError):
                    await asyncio.wait_for(self._placed.wait(), timeout=0.75)
            self._set(page, self._options)
            if sys.platform == "darwin":
                win.opacity = self._options.opacity if self._options.visible else 0
                page.update()
                await self._settle()
            win.visible = True
            page.update()
            if sys.platform == "linux":
                # GTK can acknowledge RawImage frames before its first map.
                await win.to_front()
            if not self._ready.done():
                self._ready.set_result(None)
            if sys.platform == "darwin":
                await self._keep_shown(page)
        except Exception as exc:
            if not self._ready.done():
                self._ready.set_exception(exc)

    async def _settle(self, quiet: float = 0.3, limit: float = 3) -> None:
        """Wait until the client has reported every change of the window.

        For each native event the client queries its window in several steps and
        then applies the result to the Flet control. If the window is shown in
        between, the result still says hidden and hides it again. Without a
        visible window, AppKit may also quit the client with status 0.
        """
        loop = asyncio.get_running_loop()
        end = loop.time() + limit
        self._last_event = loop.time()
        while (now := loop.time()) < end and (rest := self._last_event + quiet - now) > 0:
            await asyncio.sleep(rest)

    async def _keep_shown(self, page: ft.Page, duration: float = 1) -> None:
        """Show the window again if a report from before did arrive late."""
        loop = asyncio.get_running_loop()
        end = loop.time() + duration
        while loop.time() < end and self._page is page:
            if not page.window.visible:
                page.window.visible = True
                page.update()
            await asyncio.sleep(0.05)

    async def _event(self, event):
        self._last_event = asyncio.get_running_loop().time()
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
            if self._placing:
                return
            win = self._page.window
            if sys.platform == "darwin":
                if self._client_pid is None or not self._shown or not self._options.visible:
                    return
                # A queued MOVED event can contain the coordinates from before
                # move_to(). Never put an old Flet snapshot back into a layout.
                version = self._placement_version
                info = await self._read_mac_window(self._options)
                if self._page is None or version != self._placement_version or info is None:
                    return
                win.left, win.top = info.x, info.y
                self._options = replace(self._options, x=info.x, y=info.y)
                self._notify("move", info.x, info.y)
            elif win.left is not None and win.top is not None:
                self._notify("move", round(win.left), round(win.top))

    async def _drag(self, event):
        if self._options.draggable and self._page is not None:
            if sys.platform == "darwin":
                self._notify("drag_start", 0, 0)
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

    def _set(self, page: ft.Page, opts: PetSettings, *, place: bool = True):
        win = page.window
        w, h = opts.size(self._logical)
        win.width = self._image.width = self._container.width = w
        win.height = self._image.height = self._container.height = h
        self._container.scale = ft.Scale(scale_x=-1 if opts.mirror else 1, scale_y=1)
        if place:
            if opts.x is None:
                win.alignment = ft.Alignment.BOTTOM_RIGHT
            else:
                win.alignment = None
                if sys.platform == "darwin":
                    # Flet skips macOS positioning when a client snapshot
                    # reports a maximized or minimized window.
                    win.maximized = win.minimized = False
                win.left, win.top = opts.x, opts.y
        solid = opts.mode == PetMode.PANEL or (opts.mode == PetMode.COMPATIBLE and not self._x11)
        win.bgcolor = page.bgcolor = "#132237" if solid else ft.Colors.TRANSPARENT
        win.always_on_top = opts.pinned
        win.ignore_mouse_events = opts.click_through or not opts.visible
        if self._shown:
            win.opacity = opts.opacity if opts.visible else 0
            # Keep the same NSWindow mapped through temporary hides. On macOS
            # ordering it out can park the Flutter client after a move. Opacity
            # and ignore_mouse_events hide it without a native close transition.
            win.visible = sys.platform == "darwin" or opts.visible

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
        if sys.platform != "darwin":
            await self._draw(frame)
            return
        if self._options.visible and self._page is not None and not self._page.app_visible:
            # Do not hold the presentation lock while an occluded client is
            # waiting for visibility. hide/show need that lock to wake it up.
            await self._page.wait_until_visible()
        async with self._presentation:
            if not self._options.visible:
                # Layout restore primes a hidden player before publishing it.
                # No visible Flutter surface is available to acknowledge it yet.
                self._last = frame
                self._shown = True
                return
            await self._draw(frame)

    async def _draw(self, frame: Frame) -> None:
        page = self._page
        if page is None:
            raise RuntimeError("Flet desktop window is not open")
        upload = self._image.render_rgba(
            frame.width, frame.height, frame.pixels, premultiplied=True
        )
        try:
            await wait_awake(asyncio.ensure_future(upload), 30)
        except TimeoutError:
            raise TimeoutError("The companion window did not display a frame in time") from None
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
            if sys.platform == "darwin" and self._options.x is not None:
                # A visible window may not be registered at its final size
                # until Flutter acknowledges its first frame. The caller's
                # initial flush still waits for this native confirmation.
                self._options = await self._confirm_mac_position(self._options)

    async def apply(self, settings: PetSettings) -> PetSettings:
        if sys.platform == "darwin":
            async with self._presentation:
                return await self._apply_mac(settings)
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

    async def _read_mac_window(self, settings: PetSettings, *, settling: bool = False):
        from ._macos import window_info

        if self._client_pid is None:
            raise RuntimeError("Flet did not report a running desktop client")
        return await asyncio.to_thread(
            window_info,
            self._client_pid,
            settings.size(self._logical),
            number=self._window_number,
            settling=self._placing or settling,
        )

    async def _describe_mac_windows(self) -> str:
        """Both views of the window, for errors that cannot be reproduced at will."""
        from ._macos import windows

        win = self._page.window if self._page is not None else None
        flet = {
            key: getattr(win, key, None)
            for key in ("left", "top", "width", "height", "visible", "maximized", "minimized")
        }
        try:
            native = [
                (w.number, w.x, w.y, w.width, w.height, w.alpha, w.onscreen)
                for w in await asyncio.to_thread(windows, self._client_pid or 0)
            ]
        except Exception as exc:
            return f"Flet reports {flet}. No native windows: {exc}"
        return f"Flet reports {flet}. Native windows: {native}"

    async def mac_corner(self) -> Point:
        """Snapshot the outer edge of a pet automatically aligned by AppKit."""
        # Flet's automatic alignment animates on macOS, unlike explicit
        # setPosition. The first visible frame can be a long way from the
        # actual corner. Sample only for the first automatic zoom.
        width, height = self._options.size(self._logical)
        previous = None
        stable = 0
        for attempt in range(100):
            if attempt:
                await asyncio.sleep(0.04)
            info = await self._read_mac_window(self._options, settling=True)
            if (
                info is None
                or info.width != width
                or (self._options.visible and (info.alpha <= 0 or info.onscreen is False))
            ):
                previous, stable = None, 0
                continue
            bounds = info.number, info.x, info.y, info.width, info.height
            stable = stable + 1 if bounds == previous else 1
            previous = bounds
            # On a busy machine the window can rest at its startup place, with or
            # without its final height, for longer than six samples. Alignment
            # ends in the lower right of the display. Accept any other place
            # only when nothing has moved for much longer.
            settled = info.height == height and await asyncio.to_thread(_lower_right, info)
            if stable >= (6 if settled else 40):
                # This is the edge to preserve, not a size acknowledgement.
                # Both the subsequent move and resize still require exact bounds.
                self._window_number = info.number
                return info.x + info.width, info.y + info.height
        raise RuntimeError(
            f"WindowServer did not report a stable automatic corner. Last frame: {previous}. "
            f"{await self._describe_mac_windows()}"
        )

    async def _confirm_mac_position(self, settings: PetSettings) -> PetSettings:
        """Read back native points, independent of the values just sent to Flet."""
        page, pid = self._page, self._client_pid
        if page is None or pid is None or settings.x is None or settings.y is None:
            raise RuntimeError("A live macOS companion and explicit coordinates are required")
        win = page.window
        target = (settings.x, settings.y)
        self._placement_version += 1
        self._placing = True
        try:
            expected_size = settings.size(self._logical)
            startup = self._window_number is None
            observations: list[tuple[int, int, int, int, int] | None] = []
            previous_match = None
            # An NSWindow may report its decorated bounds until AppKit
            # completes a resize and posts a final MOVED snapshot. On startup
            # wait for a second matching sample from the very same window.
            attempts = (12, 24, 36) if startup else (12, 12)
            for attempt, samples in enumerate(attempts):
                info = None
                for sample in range(samples + 1):
                    # Every wait is followed by a measurement. If the first
                    # match comes at the boundary, verify its stability too.
                    if sample == samples and previous_match is None:
                        break
                    if attempt or sample:
                        await asyncio.sleep(0.04)
                    info = await self._read_mac_window(settings)
                    bounds = (
                        None
                        if info is None
                        else (
                            info.number,
                            info.x,
                            info.y,
                            info.width,
                            info.height,
                        )
                    )
                    if not observations or observations[-1] != bounds:
                        observations.append(bounds)
                    if (
                        info is not None
                        and (info.x, info.y) == target
                        and (info.width, info.height) == expected_size
                    ):
                        if not startup or previous_match == info.number:
                            reported = win.left, win.top, win.width, win.height
                            win.left, win.top = target
                            win.width, win.height = expected_size
                            if reported != (*target, *expected_size):
                                # The client would apply its outdated report
                                # together with the next change of the window.
                                page.update()
                            if startup:
                                await self._settle()
                                info = await self._read_mac_window(settings)
                                if info is None or (
                                    (info.number, info.x, info.y, info.width, info.height)
                                    != (previous_match, *target, *expected_size)
                                ):
                                    previous_match = None
                                    continue
                            self._window_number = info.number
                            return settings
                        previous_match = info.number
                    else:
                        previous_match = None
                if attempt == len(attempts) - 1:
                    break
                # Reconcile stale Python/Dart geometry before resubmitting the
                # target. wait_until_ready_to_show can unmaximize a window;
                # it does not wait for the native geometry patch to finish.
                if info is not None:
                    win.maximized = win.minimized = False
                    top, height = info.y, info.height
                    # The client skips values that equal the last ones it was
                    # sent, even if AppKit has changed the window since. If it
                    # reported the actual bounds already, nothing would be sent
                    # here and the target below would be skipped as well.
                    if (info.x, top) != target and (win.left, win.top) == (info.x, top):
                        top += 2 if top + 1 == target[1] else 1
                    if (info.width, height) != expected_size and (
                        (win.width, win.height) == (info.width, height)
                    ):
                        height += 2 if height + 1 == expected_size[1] else 1
                    win.left, win.top = info.x, top
                    win.width, win.height = info.width, height
                    page.update()
                    await self._settle()
                self._set(page, settings)
                win.opacity = settings.opacity if settings.visible else 0
                win.visible = True
                page.update()
            if (
                info is not None
                and (info.width, info.height) == expected_size
                and info.x == target[0]
                and await asyncio.to_thread(_below_menu_bar, info, target[1])
            ):
                # AppKit never lets a window cover the menu bar. Growing upward
                # from a fixed corner can ask for that, and this is as far as
                # the window goes.
                self._window_number = info.number
                win.left, win.top = info.x, info.y
                win.width, win.height = expected_size
                return replace(settings, y=info.y)
            if info is not None:
                win.left, win.top = info.x, info.y
                self._options = replace(self._options, x=info.x, y=info.y)
                self._notify("move", info.x, info.y)
            raise RuntimeError(
                f"WindowServer did not confirm move to {target} at {expected_size}. "
                f"Observed (window, x, y, width, height): {observations[-8:]}. "
                f"Client PID: {pid}. {await self._describe_mac_windows()}"
            )
        finally:
            self._placing = False

    async def _apply_mac(self, settings: PetSettings) -> PetSettings:
        page = self._page
        if page is None:
            raise RuntimeError("Flet desktop window is not open")
        old = self._options
        self._placement_version += 1
        # DesktopPet also forwards an explicit move_to() with unchanged
        # coordinates. A repeat is allowed to correct a stale client position.
        moving = (settings.x, settings.y) != (old.x, old.y) or (
            settings == old and settings.x is not None
        )
        resizing = settings.size(self._logical) != old.size(self._logical)
        try:
            if (
                settings.visible
                and old.visible
                and settings.x is not None
                and moving
                and resizing
                and settings.scale > old.scale
            ):
                # Flet applies window size before position. Growing at a
                # screen edge first lets AppKit clamp the intermediate frame
                # and send a stale MOVED event during the same update.
                staged = replace(old, x=settings.x, y=settings.y)
                self._set(page, staged)
                page.update()
                await self._confirm_mac_position(staged)
            self._set(page, settings, place=moving)
            page.update()
            if (
                settings.visible
                and settings.x is not None
                and (moving or resizing or not old.visible)
            ):
                settings = await self._confirm_mac_position(settings)
            if settings.visible and not old.visible and self._last is not None:
                await asyncio.wait_for(self._draw(self._last), timeout=20)
                self._last = None
        except BaseException as exc:
            # If publishing a primed layout failed, the hidden window must
            # remain transparent and mouse-through until a successful retry.
            try:
                self._set(page, self._options, place=False)
                page.update()
            except Exception as cleanup:
                exc.add_note(f"Could not restore companion window settings: {cleanup!r}")
            raise
        self._options = settings
        return settings

    async def close(self) -> None:
        page, self._page = self._page, None
        self._placement_version += 1
        process = self._process
        session = self._server.session if self._server is not None else None
        errors: list[Exception] = []
        lost_reply: RuntimeError | None = None
        forced = False
        async with self._mask_lock:
            self._last = None
            if self._shape is not None:
                self._shape.close()
                self._shape = None
        try:
            # A failed initial placement can race the client's own teardown.
            # Avoid issuing control patches into a session that already ended.
            if (
                page is not None
                and process is not None
                and session is not None
                and self._server.session is session
                and (process.returncode is None or sys.platform == "darwin")
            ):
                if sys.platform == "linux":
                    # Let GTK detach the native surface before destroying the Flutter
                    # engine. Destroying during a pending redraw can race its raster thread.
                    if self._shown and self._options.visible and page.app_visible:
                        try:
                            await asyncio.wait_for(self._image.clear(), timeout=1.5)
                        except Exception as exc:
                            errors.append(exc)
                    try:
                        page.window.visible = False
                        page.update()
                        # HIDE is optional, particularly on Wayland.
                        with suppress(TimeoutError):
                            await asyncio.wait_for(self._hidden.wait(), timeout=1)
                    except Exception as exc:
                        errors.append(exc)
                    await asyncio.sleep(0.2)
                else:
                    try:
                        page.controls.clear()
                        page.update()
                    except Exception as exc:
                        errors.append(exc)
                # Removing controls may itself disconnect the client. Never
                # dispatch a destroy RPC into a closed or replacement session.
                if self._server.session is session:
                    try:
                        await asyncio.wait_for(page.window.destroy(), timeout=2)
                    except RuntimeError as exc:
                        # A client can disconnect between handling destroy and
                        # returning its RPC response. Verify the teardown below.
                        if str(exc) == "Session closed":
                            lost_reply = exc
                        else:
                            errors.append(exc)
                    except Exception as exc:
                        errors.append(exc)
            self._image.release_channel()
            self._container.content = None
            self._image = _FrameImage()
            if process is not None and process.returncode is None:
                with suppress(TimeoutError):
                    await asyncio.wait_for(process.wait(), timeout=2)
                if process.returncode is None:
                    forced = True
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

                if sys.platform == "darwin" and self._client_pid is not None:
                    from ._macos import running

                    # An already completed launcher cannot be used to wait
                    # for the app to finish handling the destroy command.
                    try:
                        async with asyncio.timeout(2):
                            while running(self._client_pid):
                                await asyncio.sleep(0.05)
                    except TimeoutError:
                        forced = True
                        errors.append(
                            TimeoutError("Flet app did not exit after window destruction")
                        )
                close_flet_view(self._pid_file)
            if lost_reply is not None:
                if (
                    forced
                    or process is None
                    or process.returncode != 0
                    or self._server.session is not None
                    or (sys.platform == "darwin" and self._client_pid is None)
                ):
                    errors.append(lost_reply)
                else:
                    logging.getLogger(__name__).debug(
                        "Window destroy disconnected the session before the RPC reply. "
                        "Client termination verified."
                    )
        finally:
            try:
                if self._wait is not None:
                    await self._wait
            finally:
                if self._server is not None:
                    await self._server.close()
                    self._server = None
        if len(errors) == 1:
            raise errors[0]
        if errors:
            raise ExceptionGroup("Flet companion window cleanup failed", errors)
