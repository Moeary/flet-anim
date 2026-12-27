"""Manage independent desktop animation windows from the host application's loop."""

from __future__ import annotations

import asyncio
import inspect
import logging
import math
import sys
from collections.abc import Awaitable, Callable
from contextlib import AsyncExitStack, suppress
from dataclasses import replace
from pathlib import Path
from typing import Any, Generic, Literal, Self, TypeVar, Unpack, overload

import flet as ft

from .._python import mobile_host
from ..actions import ActionRef
from ..core.session import Frame, finish_cleanup
from ..core.view import AnimationView
from ..live2d import Live2D
from ..model import Model
from ..player import Player
from ..spine import Spine
from ._window import (
    CORNER_MARGIN,
    Backend,
    Changes,
    Notify,
    PetMode,
    PetSettings,
    Point,
    Surface,
    beside,
    model_point,
)

__all__ = [
    "DesktopPet",
    "PetCloseError",
    "PetMode",
    "PetSettings",
    "play_desktop",
    "play_wallpaper",
    "summon",
]

log = logging.getLogger(__name__)
T = TypeVar("T", bound=AnimationView)
Closed = Callable[["DesktopPet[Any]"], None | Awaitable[None]]
_active: set[DesktopPet[Any]] = set()


def _desktop_page(page: ft.Page | None) -> ft.Page | None:
    context = None
    with suppress(RuntimeError):
        context = ft.context.page
    if sys.platform == "emscripten" or any(p is not None and p.web for p in (page, context)):
        raise RuntimeError("Desktop pets require a local desktop application, not a web session")
    if mobile_host() or sys.platform not in ("linux", "darwin", "win32"):
        raise RuntimeError("Desktop pets support Windows, macOS and Linux")
    return page if page is not None else context


def _surface(backend: Backend | Literal["wallpaper"], logical: Point, notify: Notify) -> Surface:
    if backend == "wallpaper":
        if sys.platform == "darwin":
            from ._mac_wallpaper import MacWallpaper

            return MacWallpaper(logical, notify)
        if sys.platform == "linux":
            from ._linux_wallpaper import LinuxWallpaper

            return LinuxWallpaper(logical, notify)
        backend = "win32"
    if backend not in ("auto", "win32", "flet"):
        raise ValueError("backend must be 'auto', 'win32' or 'flet'")
    if backend == "win32" or (backend == "auto" and sys.platform == "win32"):
        if sys.platform != "win32":
            raise RuntimeError("The win32 desktop pet backend requires Windows")
        from ._win32 import LayeredWindow

        return LayeredWindow(logical, notify)
    from ._flet import FletWindow

    return FletWindow(logical, notify)


class PetCloseError(RuntimeError):
    """One or more resources failed to close, even though the handle is retired."""

    def __init__(self, errors: tuple[Exception, ...]):
        self.errors = errors
        super().__init__(
            "Desktop pet cleanup failed: "
            + " | ".join(f"{type(exc).__name__}: {exc}" for exc in errors)
        )


class DesktopPet(Generic[T]):
    """A live player with a separately positioned desktop window. Use summon() to open it."""

    def __init__(
        self,
        player: T,
        settings: PetSettings,
        backend: Backend,
        owner: ft.Page | None,
        on_close: Closed | None,
    ):
        self.player = player
        self.loop = asyncio.get_running_loop()
        self.showing = asyncio.Event()
        self._closing = asyncio.Event()
        self._closed = asyncio.Event()
        self._owner = owner
        self._on_close = on_close
        self._settings = settings
        self._interaction = (False, True)
        # A MOVED event from AppKit reports the geometry of a bottom-right
        # alignment. It is not an explicit request to zoom about the center.
        self._auto_corner = sys.platform == "darwin" and settings.x is None
        self._corner_limit: Point | None = None
        self._logical = (
            round(player.width or player._size[0]),
            round(player.height or player._size[1]),
        )
        settings.size(self._logical)
        self._backend = backend
        self._surface = self._make_surface(settings)
        self._suspended = False
        self._lock = asyncio.Lock()
        self._error: str | None = None
        self._failures: tuple[Exception, ...] = ()
        self._unexpected_exit: RuntimeError | None = None
        self._lifetime: asyncio.Task[None] | None = None
        self._scroll: asyncio.Task[None] | None = None
        self._steps = 0

    def _make_surface(self, settings: PetSettings) -> Surface:
        def notify(kind: str, x: int = 0, y: int = 0) -> None:
            self._post(kind, x, y, sender=surface)

        if self._backend not in ("auto", "win32", "flet"):
            raise ValueError("backend must be 'auto', 'win32' or 'flet'")
        wallpaper = settings.mode == PetMode.WALLPAPER
        if (
            wallpaper
            and self._backend != "auto"
            and not (self._backend == "win32" and sys.platform == "win32")
        ):
            raise ValueError("Wallpaper playback needs the native backend. Use backend='auto'.")
        surface = _surface("wallpaper" if wallpaper else self._backend, self._logical, notify)
        return surface

    @property
    def settings(self) -> PetSettings:
        """An immutable snapshot including the latest known desktop coordinates."""
        return self._settings

    @property
    def backend(self) -> str:
        return self._surface.name

    @property
    def size(self) -> Point:
        return self._settings.size(self._logical)

    @property
    def closed(self) -> bool:
        return self._closed.is_set()

    @property
    def visible(self) -> bool:
        return self.showing.is_set() and not self._closing.is_set()

    @property
    def last_error(self) -> str | None:
        return self._error if self.closed else self._error or self.player.last_error

    async def _open(self, timeout: float) -> None:
        try:
            async with asyncio.timeout(timeout):
                self._settings = await self._surface.open(self._settings)
                if self._closing.is_set():
                    raise RuntimeError("Desktop window closed while starting")
                if self._settings.visible and not self._suspended:
                    self.showing.set()
                self.player._attach_output(self, timeout=timeout)
                _active.add(self)
                self._lifetime = asyncio.create_task(self._watch(), name="flet-anim-pet")
                await self.player.flush(timeout=timeout)
                if self._closing.is_set():
                    raise RuntimeError(self.last_error or "Desktop window closed while starting")
        except BaseException as exc:
            self._closing.set()
            if self._lifetime is None:
                await finish_cleanup(asyncio.create_task(self._dispose()))
            else:
                await self._closed.wait()
            if self._failures:
                exc.add_note(str(PetCloseError(self._failures)))
            raise

    async def _watch(self) -> None:
        try:
            while not self._closing.is_set():
                if self._owner is None:
                    await self._closing.wait()
                    break
                try:
                    session = self._owner.session
                    connection = session.connection
                    if connection is None or getattr(connection, "session", session) is not session:
                        break
                except RuntimeError:
                    break
                with suppress(TimeoutError):
                    await asyncio.wait_for(self._closing.wait(), 0.5)
        finally:
            self._closing.set()
            await finish_cleanup(asyncio.create_task(self._dispose()))

    async def _dispose(self) -> None:
        errors: list[Exception] = []
        if self._unexpected_exit is not None:
            errors.append(self._unexpected_exit)
        self.showing.clear()
        if self._scroll is not None:
            self._scroll.cancel()
        try:
            if self.player._output is self:
                self.player._detach_output(self)
                await self.player.wait_closed()
        except Exception as exc:
            errors.append(exc)
            log.exception("Desktop renderer cleanup failed")
        finally:
            try:
                async with self._lock:
                    await self._surface.close()
                code = getattr(self._surface, "exit_code", None)
                if code and self._unexpected_exit is None:
                    errors.append(RuntimeError(f"Desktop client exited with code {code}"))
                    log.error("%s", errors[-1])
            except Exception as exc:
                errors.append(exc)
                log.exception("Desktop window cleanup failed")
            finally:
                self._failures = tuple(errors)
                if errors:
                    error = str(PetCloseError(self._failures))
                    self._error = f"{self._error} | {error}" if self._error else error
                self._owner = None
                self._settings = replace(self._settings, visible=False)
                active = self in _active
                _active.discard(self)
                callback, self._on_close = self._on_close, None
                self._closed.set()
                if active and callback is not None:
                    try:
                        result = callback(self)
                        if inspect.isawaitable(result):
                            await result
                    except Exception:
                        log.exception("Error in desktop pet close handler")

    async def present(self, frame: Frame) -> None:
        async with self._lock:
            await self._surface.draw(frame)

    def playback_ended(self, error: str | None) -> None:
        self._error = error
        self._closing.set()

    def _post(self, kind: str, x: int = 0, y: int = 0, *, sender: Surface | None = None) -> None:
        # Retiring a window after a mode switch may post a late close event.
        def deliver():
            if sender is None or self._surface is sender:
                self._handle(kind, x, y)

        if not self.loop.is_closed():
            with suppress(RuntimeError):
                self.loop.call_soon_threadsafe(deliver)

    def _handle(self, kind: str, x: int, y: int) -> None:
        if self._closing.is_set():
            return
        if kind == "exit":
            self._unexpected_exit = RuntimeError(f"Desktop client exited unexpectedly (status {x})")
            self._closing.set()
            return
        if kind == "close":
            self._closing.set()
            return
        if kind == "suspend":
            self._suspended = bool(x)
            if self._suspended:
                self.showing.clear()
            elif self.settings.visible:
                self.showing.set()
            return
        if kind == "drag_start":
            self._auto_corner = False
            self._corner_limit = None
            return
        if kind == "move":
            self._settings = replace(self._settings, x=x, y=y)
            return
        if not self.visible or self._settings.click_through:
            return
        if kind == "wheel":
            self._steps += x
            if self._scroll is None or self._scroll.done():
                self._scroll = asyncio.create_task(self._zoom())
            return
        if kind == "pause":
            self.play() if self.player.paused else self.pause()
            return
        frame = self.player._latest
        if frame is None:
            return
        px, py = model_point(frame, self.size, x, y, self._settings.mirror)
        if kind == "hover" and self.player._tracking:
            self.player._send("drag", px, py, key="drag")
        if kind == "tap" and 0 <= px < frame.width and 0 <= py < frame.height:
            if frame.pixels[(py * frame.width + px) * 4 + 3]:
                self.player._send("hit", px, py)

    async def _zoom(self) -> None:
        try:
            while self._steps and not self._closing.is_set():
                steps, self._steps = self._steps, 0
                limit = min(8, 4096 / max(self._logical))
                scale = self._settings.scale * 1.1 ** max(-24, min(24, steps))
                await self.configure(scale=min(limit, max(min(1, 64 / min(self._logical)), scale)))
        except Exception:
            if not self._closing.is_set():
                log.exception("Could not change desktop pet scale")

    def _check(self) -> None:
        if self.loop is not asyncio.get_running_loop():
            raise RuntimeError("Use the desktop pet from its owning event loop")
        if self._closing.is_set():
            raise RuntimeError("This desktop pet is closed")

    async def _switch_host(self, settings: PetSettings) -> Surface:
        """Keep the same renderer and retire the old window only after a successful draw."""
        host = self._make_surface(settings)
        try:
            async with asyncio.timeout(30):
                resolved = await host.open(settings)
                if self.player._latest is not None:
                    await host.draw(self.player._latest)
                self._check()
        except BaseException:
            await finish_cleanup(asyncio.create_task(host.close()))
            raise
        old, self._surface = self._surface, host
        self._settings = resolved
        self._suspended = bool(getattr(host, "suspended", False))
        return old

    async def configure(self, **changes: Unpack[Changes]) -> None:
        """Apply a group of window changes without restarting the model or clock."""
        async with self._lock:
            self._check()
            was_wallpaper = self.settings.mode == PetMode.WALLPAPER
            if "mode" in changes and changes["mode"] != self.settings.mode:
                if was_wallpaper:
                    changes.setdefault("click_through", self._interaction[0])
                    changes.setdefault("draggable", self._interaction[1])
                if changes["mode"] == PetMode.WALLPAPER:
                    changes.setdefault("topmost", None)
            settings = replace(self._settings, **changes)
            width, height = settings.size(self._logical)
            corner = self._corner_limit
            if (
                "scale" in changes
                and not {"x", "y"}.intersection(changes)
                and self.size != (width, height)
            ):
                w, h = self.size
                if self._auto_corner:
                    # A native MOVED event isn't guaranteed after alignment.
                    # Read the actual corner once, before the first resize.
                    if corner is None:
                        read_corner = getattr(self._surface, "mac_corner", None)
                        if read_corner is not None:
                            right, bottom = await read_corner()
                        elif settings.x is not None and settings.y is not None:
                            right, bottom = settings.x + w, settings.y + h
                        else:
                            raise RuntimeError("Cannot locate the auto-aligned companion")
                        corner = right - CORNER_MARGIN, bottom - CORNER_MARGIN
                    settings = replace(settings, x=corner[0] - width, y=corner[1] - height)
                elif settings.x is not None and settings.y is not None:
                    settings = replace(
                        settings, x=settings.x + (w - width) // 2, y=settings.y + h - height
                    )
            if settings == self._settings and "x" not in changes:
                return
            old = None
            if (settings.mode == PetMode.WALLPAPER) != was_wallpaper:
                interaction = self.settings.click_through, self.settings.draggable
                old = await self._switch_host(settings)
                if not was_wallpaper:
                    self._interaction = interaction
            else:
                self._settings = await self._surface.apply(settings)
            if "x" in changes:
                self._auto_corner = sys.platform == "darwin" and changes["x"] is None
                self._corner_limit = None
            else:
                self._corner_limit = corner
            if settings.visible and not self._suspended:
                self.showing.set()
            else:
                self.showing.clear()
            if old is not None:
                await finish_cleanup(asyncio.create_task(old.close()))

    async def move_to(self, x: int, y: int) -> None:
        await self.configure(x=x, y=y)

    async def set_mode(self, mode: PetMode | str) -> None:
        await self.configure(mode=mode, topmost=None)

    async def hide(self) -> None:
        """Park playback and hide the window, retaining the current pose."""
        await self.configure(visible=False)

    async def show(self) -> None:
        await self.configure(visible=True)

    async def recover(self) -> None:
        """Bring an off-screen or click-through pet back within reach."""
        await self.configure(
            x=None,
            y=None,
            visible=True,
            click_through=False,
            draggable=True,
            scale=1,
            opacity=1,
            mode=PetMode.FLOATING,
            topmost=None,
        )

    def play(self) -> None:
        if not self._closing.is_set():
            self.player.play()

    def pause(self) -> None:
        if not self._closing.is_set():
            self.player.pause()

    @property
    def close_error(self) -> PetCloseError | None:
        """An error for an automatic or requested shutdown, independent of playback."""
        return PetCloseError(self._failures) if self._failures else None

    async def close(self) -> None:
        """Request dismissal once. All waiters see the same cleanup outcome."""
        if self.closed:
            return await self.wait_closed()
        if self.loop is not asyncio.get_running_loop():
            raise RuntimeError("Close the desktop pet from its owning event loop")
        self._closing.set()
        if asyncio.current_task() is not self.player._render_task:
            await self.wait_closed()

    async def wait_closed(self) -> None:
        """Wait for both cleanup attempts. Raise PetCloseError if either failed."""
        if not self.closed:
            if (
                self.loop is not asyncio.get_running_loop()
                or asyncio.current_task() is self.player._render_task
            ):
                raise RuntimeError("Wait on the owning event loop outside the player callback")
            await self._closed.wait()
        if self._failures:
            raise PetCloseError(self._failures) from self._failures[0]

    async def __aenter__(self) -> Self:
        self._check()
        return self

    async def __aexit__(self, exc_type: Any, exc: BaseException | None, tb: Any) -> None:
        try:
            await self.close()
        except PetCloseError as cleanup:
            if exc is None:
                raise
            exc.add_note(str(cleanup))


@overload
async def summon(
    source: T,
    *,
    mode: PetMode | str = ...,
    backend: Backend = ...,
    x: int | None = ...,
    y: int | None = ...,
    scale: float = ...,
    opacity: float = ...,
    topmost: bool | None = ...,
    click_through: bool = ...,
    draggable: bool = ...,
    mirror: bool = ...,
    visible: bool = ...,
    page: ft.Page | None = ...,
    on_close: Closed | None = ...,
    timeout: float = ...,
) -> DesktopPet[T]: ...


@overload
async def summon(
    source: str | Path | Model,
    *,
    mode: PetMode | str = ...,
    backend: Backend = ...,
    x: int | None = ...,
    y: int | None = ...,
    scale: float = ...,
    opacity: float = ...,
    topmost: bool | None = ...,
    click_through: bool = ...,
    draggable: bool = ...,
    mirror: bool = ...,
    visible: bool = ...,
    page: ft.Page | None = ...,
    on_close: Closed | None = ...,
    timeout: float = ...,
    **player_options: Any,
) -> DesktopPet[AnimationView]: ...


async def summon(
    source: AnimationView | str | Path | Model,
    *,
    mode: PetMode | str = PetMode.FLOATING,
    backend: Backend = "auto",
    x: int | None = None,
    y: int | None = None,
    scale: float = 1,
    opacity: float = 1,
    topmost: bool | None = None,
    click_through: bool = False,
    draggable: bool = True,
    mirror: bool = False,
    visible: bool = True,
    page: ft.Page | None = None,
    on_close: Closed | None = None,
    timeout: float = 30,
    **player_options: Any,
) -> DesktopPet[Any]:
    """Display a new player in an independent local desktop window.

    Pass an unmounted player to keep its typed control methods, or a trusted local path
    plus Player options. Already mounted Spine and Live2D players are cloned without
    callbacks. Awaiting this call waits for the first frame. A right click
    dismisses interactive pets. Wallpapers always pass clicks through.
    Set visible=False to prime the first frame and park it.
    Browser sessions cannot spawn windows on the server.
    """
    context = _desktop_page(page)
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("timeout must be finite and positive")
    options = PetSettings(
        mode=mode,
        x=x,
        y=y,
        scale=scale,
        opacity=opacity,
        topmost=topmost,
        click_through=click_through,
        draggable=draggable,
        mirror=mirror,
        visible=visible,
    )
    if isinstance(source, (Live2D, Spine)) and source.mounted:
        source = source.clone()
    if isinstance(source, AnimationView):
        if source.mounted or not source.visible:
            raise ValueError(
                "Use a new visible player or pass its file path for an independent pet"
            )
        if player_options:
            raise TypeError(
                "Pass player options when constructing the player, not when summoning it"
            )
        player = source
    elif isinstance(source, (str, Path, Model)):
        player_options.setdefault("width", 320)
        player_options.setdefault("height", 320)
        if options.mode == PetMode.WALLPAPER:
            player_options.setdefault("fps", 24)
            if sys.platform == "darwin" and "pixel_ratio" not in player_options:
                # Render small panels at Retina resolution, capping automatic
                # supersampling at 640 pixels to keep several players affordable.
                side = max(player_options["width"], player_options["height"])
                if 0 < side < 640:
                    player_options["pixel_ratio"] = min(2, 640 / side)
        view = (
            source.player(**player_options)
            if isinstance(source, Model)
            else Player(source, **player_options)
        )
        if not isinstance(view, AnimationView):
            raise TypeError("Rive requires a Flutter artboard. Use a frame-based player.")
        if not view.visible:
            raise ValueError("A new desktop pet must be visible")
        if (
            options.mode in (PetMode.DESKTOP, PetMode.WALLPAPER)
            and isinstance(view, Live2D)
            and not {"motion", "action", "shuffle", "behavior"}.intersection(player_options)
        ):
            # Queue this before mounting so the very first pose has a track.
            # Never override an existing player's own playback decisions.
            from ..live2d.resources import desktop_motion

            if idle := desktop_motion(Path(view.src)):
                view.play_motion(*idle, loop=player_options.get("loop", True))
        player = view
    else:
        raise TypeError("Provide an unmounted animation player or a local model path")
    pet = DesktopPet(player, options, backend, context, on_close)
    await pet._open(timeout)
    return pet


async def _play_until_closed(
    source: AnimationView | str | Path | Model,
    *,
    seconds: float | None = None,
    tap_action: ActionRef | None = None,
    ready: Callable[[DesktopPet[Any]], None] | None = None,
    companions: tuple[AnimationView | str | Path | Model, ...] = (),
    **options: Any,
) -> None:
    if seconds is not None and (not math.isfinite(seconds) or seconds <= 0):
        raise ValueError("seconds must be finite and positive")
    if not options.get("visible", True):
        raise ValueError("Use await summon() to start a hidden desktop player")
    if tap_action is not None and options.get("click_through"):
        raise ValueError("A click-through window cannot receive tap actions")
    options.setdefault("mode", PetMode.DESKTOP)
    if options["mode"] == PetMode.WALLPAPER:
        if tap_action is not None:
            raise ValueError("Wallpaper windows pass clicks through and cannot receive tap actions")
    elif companions:
        raise ValueError("Additional animations require wallpaper mode")
    if not isinstance(source, AnimationView) and (
        options.get("motion") is not None or options.get("action") is not None
    ):
        options.setdefault("loop", True)
    async with AsyncExitStack() as stack:
        pet = await stack.enter_async_context(await summon(source, **options))
        pets = [pet]
        for other in companions:
            # Prime each companion offscreen. Its logical dimensions may
            # differ from the previous player's, especially for existing views.
            common = {"mode", "backend", "scale", "opacity", "mirror", "timeout"}
            if not isinstance(other, AnimationView):
                common.update(("width", "height", "fps", "pixel_ratio"))
            extra = {key: options[key] for key in common if key in options}
            item = await stack.enter_async_context(await summon(other, visible=False, **extra))
            occupied = []
            for placed in pets:
                px, py = placed.settings.x or 0, placed.settings.y or 0
                occupied.append((px, py, px + placed.size[0], py + placed.size[1]))
            bounds = getattr(pet._surface, "workarea", None)
            if bounds is None:
                bounds = (
                    0,
                    0,
                    (item.settings.x or 0) + item.size[0] + CORNER_MARGIN,
                    (item.settings.y or 0) + item.size[1] + CORNER_MARGIN,
                )
            x, y = beside(bounds, occupied, item.size)
            await item.configure(x=x, y=y, visible=True)
            pets.append(item)
        if tap_action is not None:
            actor = pet.player
            if not isinstance(actor, (Spine, Live2D)):
                raise ValueError("Tap actions apply to Live2D and Spine")
            try:
                actor.on_tap("*", motion=actor.actions.resolve(tap_action))
            except (KeyError, IndexError) as exc:
                raise ValueError(f"Unknown tap action {tap_action!r}") from exc
        if ready is not None:
            for item in pets:
                ready(item)
        waiters = [asyncio.create_task(item.wait_closed()) for item in pets]
        try:
            done, _ = await asyncio.wait(
                waiters, timeout=seconds, return_when=asyncio.FIRST_COMPLETED
            )
            for waiter in done:
                waiter.result()
            for item in pets:
                if item.last_error:
                    raise RuntimeError(item.last_error)
        finally:
            for waiter in waiters:
                waiter.cancel()
            await asyncio.gather(*waiters, return_exceptions=True)


def play_desktop(
    source: AnimationView | str | Path | Model,
    *,
    seconds: float | None = None,
    tap_action: ActionRef | None = None,
    **options: Any,
) -> None:
    """Play directly in a transparent desktop window until dismissed.

    For standalone scripts. The window starts at the bottom right, behind
    other apps when they cover it. Pass topmost=True to keep it in front.
    Options are forwarded to summon(). In an async app, await summon()
    directly to retain the player handle and control its lifetime.
    """
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        pass
    else:
        mode = options.get("mode", PetMode.DESKTOP)
        raise RuntimeError(f'Inside an event loop, use await summon(source, mode="{mode}")')
    try:
        asyncio.run(_play_until_closed(source, seconds=seconds, tap_action=tap_action, **options))
    except KeyboardInterrupt:
        pass


def play_wallpaper(
    source: AnimationView | str | Path | Model,
    *others: AnimationView | str | Path | Model,
    seconds: float | None = None,
    **options: Any,
) -> None:
    """Play one or more local animations behind apps until closed or interrupted.

    Run on the main thread. The original desktop image stays in place. Window
    options such as x, y, scale and opacity follow summon(). Extra players
    prefer the left side, wrapping when needed. In an async desktop application,
    use await summon(source, mode="wallpaper") to manage each handle directly.
    """
    if "mode" in options:
        raise TypeError("play_wallpaper already selects wallpaper mode")
    play_desktop(source, seconds=seconds, mode=PetMode.WALLPAPER, companions=others, **options)
