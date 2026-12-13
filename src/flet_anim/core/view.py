"""Flet control lifecycle, input coalescing and frame pacing."""

import asyncio
import inspect
import logging
import math
import sys
import threading
import time
from collections.abc import Awaitable, Callable
from concurrent.futures import Future
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Generic, TypeAlias, TypeVar

import flet as ft
from PIL import Image

from .session import Command, Frame, RenderSession, Session, frame_size

log = logging.getLogger(__name__)


Data = TypeVar("Data")


@dataclass(frozen=True, slots=True)
class AnimationEvent(Generic[Data]):
    """Event data is a snapshot and can be kept after playback advances."""

    control: "AnimationView"
    data: Data
    name: str = "event"


Callback: TypeAlias = Callable[[AnimationEvent[Data]], None | Awaitable[None]]


async def _emit(
    callback: Callback[Data] | None, control: "AnimationView", data: Data, name: str = "event"
) -> None:
    if callback is None:
        return
    try:
        result = callback(AnimationEvent(control, deepcopy(data), name))
        if inspect.isawaitable(result):
            await result
    except Exception as exc:
        if name == "error":
            log.exception("Error in %s.on_error", type(control).__name__)
        else:
            await control._report(f"on_{name}: {type(exc).__name__}: {exc}")


class AnimationView(ft.Container):
    """Fixed-resolution RawImage. Native resources are acquired only while mounted."""

    def __init__(
        self,
        module: str,
        src: str | Path,
        *,
        options: dict,
        width: int = 480,
        height: int = 540,
        fps: float = 30,
        autoplay: bool = True,
        speed: float = 1,
        pixel_ratio: float = 1,
        transparent: bool = True,
        on_ready: Callback[dict[str, Any]] | None = None,
        on_error: Callback[str] | None = None,
        on_hit: Callback[dict[str, Any]] | None = None,
        on_complete: Callback[dict[str, Any]] | None = None,
        on_loop: Callback[dict[str, Any]] | None = None,
        mouse_tracking: bool = False,
        **layout,
    ):
        frame_size(width, height)
        if not math.isfinite(pixel_ratio) or pixel_ratio <= 0:
            raise ValueError("pixel_ratio must be positive")
        self._size = frame_size(round(width * pixel_ratio), round(height * pixel_ratio))
        self._logical = width, height
        self._module = module
        self._options = dict(options, src=str(Path(src).expanduser().resolve()))
        self._on_ready = on_ready
        self._on_error = on_error
        self._on_hit = on_hit
        self._on_complete = on_complete
        self._on_loop = on_loop
        self._iterations = 0
        self._latest: Frame | None = None
        self._completed = False
        self._loop = bool(options.get("loop", False))
        self._task: Future[Any] | None = None
        self._generation = 0
        self._mounted = False
        self._signal: tuple[asyncio.AbstractEventLoop, asyncio.Event] | None = None
        self._guard = threading.Lock()
        # A cancelled spawn can still be reaping its worker. Serialize generations
        # of one control without preventing two distinct models from running.
        self._lifecycle = asyncio.Lock()
        self._active_session: Session | None = None
        self._commands: list[Command] = []
        self._coalesced: dict[object, Command] = {}
        self._waiters: list[Future[Frame]] = []
        self._render_task: asyncio.Task[Any] | None = None
        self._paused = not autoplay
        self._reset_clock = False
        self._info: dict[str, Any] = {}
        self._state: dict[str, Any] = {}
        self._error: str | None = None
        self._count = 0
        self._pid: int | None = None
        self._view_transform: tuple[float, float, float] | None = None
        self.fps = fps
        self.speed = speed
        self._image = ft.RawImage(
            width=width, height=height, fit=ft.BoxFit.CONTAIN, ready_timeout=20
        )
        # The Flet desktop client doesn't build the gesture child if there
        # are no listeners. A passive player needs only the RawImage.
        child: ft.Control = self._image
        if mouse_tracking or on_hit:
            child = ft.GestureDetector(
                content=child,
                on_size_change=self._size_changed,
                on_hover=self._hover if mouse_tracking else None,
                on_pan_update=self._hover if mouse_tracking else None,
                on_tap_up=self._tap if on_hit else None,
                hover_interval=15,
                drag_interval=15,
            )
        if not transparent:
            layout.setdefault("bgcolor", "#101820")
        super().__init__(content=child, width=width, height=height, **layout)

    @property
    def mounted(self) -> bool:
        return self._mounted

    @property
    def src(self) -> str:
        return self._options["src"]

    @property
    def info(self) -> dict[str, Any]:
        return deepcopy(self._info)

    @property
    def state(self) -> dict[str, Any]:
        return deepcopy(self._state)

    @property
    def last_error(self) -> str | None:
        return self._error

    @property
    def frames_rendered(self) -> int:
        """Count of frames acknowledged by the Flet client on this mount."""
        return self._count

    @property
    def renderer_pid(self) -> int | None:
        return self._pid

    @property
    def fps(self) -> float:
        return self._fps

    @fps.setter
    def fps(self, value: float) -> None:
        if not math.isfinite(value) or not 1 <= value <= 120:
            raise ValueError("fps must be between 1 and 120")
        self._fps = float(value)

    @property
    def speed(self) -> float:
        return self._speed

    @speed.setter
    def speed(self, value: float) -> None:
        if not math.isfinite(value) or not 0 < value <= 16:
            raise ValueError("speed must be in (0, 16]")
        self._speed = float(value)

    @property
    def paused(self) -> bool:
        return self._paused

    @property
    def duration(self) -> float | None:
        return self._state.get("duration", self._info.get("duration"))

    @property
    def current_time(self) -> float:
        return self._state.get("time", 0.0)

    @property
    def loop(self) -> bool:
        return self._loop

    @property
    def progress(self) -> float | None:
        """Normalized position, or None for an unbounded animation."""
        return min(1.0, self.current_time / self.duration) if self.duration else None

    @property
    def iterations(self) -> int:
        """Completed loops of the current timeline since its last restart."""
        return self._iterations

    def snapshot(self) -> Image.Image:
        """Copy the most recent acknowledged pose as a Pillow RGBA image."""
        if self._latest is None:
            raise RuntimeError("Wait for on_ready before taking a snapshot")
        return self._latest.image()

    async def capture(self) -> Image.Image:
        """Return the current pose as a straight-alpha Pillow image."""
        return self.snapshot()

    async def flush(self, *, timeout: float = 30) -> Frame:
        """Wait for a frame acknowledging preceding commands, even while paused.

        Use from a Flet event or a separate task. Player callbacks run inside
        the rendering task and cannot wait for that same task to advance.
        """
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("timeout must be finite and positive")
        if asyncio.current_task() is self._render_task:
            raise RuntimeError("Call flush() from outside this player's callback")
        future: Future[Frame] = Future()
        with self._guard:
            if self._signal is None and (self._task is None or self._task.done()):
                raise RuntimeError(self._error or "Mount the player before calling flush()")
            self._waiters.append(future)
        self._wake()
        try:
            return await asyncio.wait_for(asyncio.wrap_future(future), timeout)
        finally:
            with self._guard:
                if future in self._waiters:
                    self._waiters.remove(future)

    @staticmethod
    def _finish_frame_waiters(waiters, frame=None, error=None):
        for future in waiters:
            if future.set_running_or_notify_cancel():
                if frame is None:
                    future.set_exception(
                        RuntimeError(error or "Playback ended before frame acknowledgment")
                    )
                else:
                    future.set_result(deepcopy(frame))

    async def export(
        self,
        path: str | Path,
        *,
        duration: float | None = None,
        fps: float = 25,
        speed: float | None = None,
        loop: bool | None = None,
        commands: tuple[Command, ...] | list[Command] = (),
        overwrite: bool = False,
        max_bytes: int = 256 * 1024 * 1024,
    ) -> Path:
        """Encode a new offscreen session. Never advances the mounted player's clock."""
        from ..export import export_animation

        return await export_animation(
            self,
            path,
            duration=duration,
            fps=fps,
            speed=speed,
            loop=loop,
            commands=commands,
            overwrite=overwrite,
            max_bytes=max_bytes,
        )

    def play(self) -> None:
        """Play from the current position, restarting a completed track."""
        if self._completed:
            self.restart()
        else:
            self.resume()

    def stop(self) -> None:
        """Return to the first pose without advancing again until resumed."""
        self.pause()
        self._completed = False
        self._send("restart")

    def restart(self) -> None:
        self._completed = False
        self._send("restart")
        self.resume()

    def pause(self) -> None:
        self._paused = True

    def resume(self) -> None:
        self._reset_clock = True
        self._paused = False
        self._wake()

    def _wake(self):
        signal = self._signal
        if signal:
            loop, wake = signal
            if not loop.is_closed():
                loop.call_soon_threadsafe(wake.set)

    def _send(self, name, *args, key=None):
        with self._guard:
            if key is not None:
                self._coalesced[key] = (name, *args)
            else:
                self._commands.append((name, *args))
        self._wake()

    def _take_commands(self):
        with self._guard:
            return self._drain_commands()

    def _drain_commands(self):
        commands = self._commands + list(self._coalesced.values())
        self._commands.clear()
        self._coalesced.clear()
        return commands

    def set_view(self, zoom: float = 1, x: float = 0, y: float = 0) -> None:
        """Change scale and translation in normalized view units."""
        if not all(map(math.isfinite, (zoom, x, y))) or not 0 < zoom <= 100:
            raise ValueError("Use a positive zoom up to 100 and finite offsets")
        self._view_transform = (zoom, x, y)
        self._send("view", zoom, x, y, key="view")

    def _size_changed(self, e):
        if e.width > 0 and e.height > 0:
            self._logical = e.width, e.height

    def _coords(self, pos):
        # CONTAIN leaves a letterbox when the parent constrains our initial size.
        w, h = self._size
        lw, lh = self._logical
        scale = min(lw / w, lh / h)
        return ((pos.x - (lw - w * scale) / 2) / scale, (pos.y - (lh - h * scale) / 2) / scale)

    def _hover(self, e):
        if e.local_position is not None:
            self._send("drag", *self._coords(e.local_position), key="drag")

    def _tap(self, e):
        if e.local_position is not None:
            x, y = self._coords(e.local_position)
            if 0 <= x < self._size[0] and 0 <= y < self._size[1]:
                self._send("hit", x, y)

    def session(self, *, timeout: float = 30) -> Session:
        """Create a separate session for testing or offscreen rendering."""
        return RenderSession(self._module, self._options, *self._size, timeout=timeout)

    def did_mount(self) -> None:
        super().did_mount()
        self._mounted = True
        self._start()

    def will_unmount(self) -> None:
        self._mounted = False
        self._stop()
        self._take_commands()
        self._state = {}
        self._info = {}
        self._count = 0
        # RawImage retains the last uploaded packet for channel reconnects.
        # A detached player no longer needs that buffer or its old channel.
        previous = self._image
        self._image = ft.RawImage(
            width=previous.width,
            height=previous.height,
            fit=previous.fit,
            ready_timeout=previous.ready_timeout,
            ack_timeout=previous.ack_timeout,
        )
        if self.content is previous:
            self.content = self._image
        elif isinstance(self.content, ft.GestureDetector) and self.content.content is previous:
            self.content.content = self._image
        super().will_unmount()

    async def wait_closed(self, *, timeout: float = 30) -> None:
        """After removal from a page, await the release of this view's renderer."""
        if self._mounted:
            raise RuntimeError("Remove the player from its page before waiting for close")
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("timeout must be finite and positive")
        if self._render_task is asyncio.current_task():
            raise RuntimeError("Call wait_closed() outside the player's callbacks")
        async with asyncio.timeout(timeout):
            async with self._lifecycle:
                return

    def _stop(self):
        self._generation += 1
        self._pid = None
        self._active_session = None
        self._latest = None
        self._signal = None
        with self._guard:
            waiters, self._waiters = self._waiters, []
        self._finish_frame_waiters(waiters)
        if self._task is not None:
            self._task.cancel()
            self._task = None

    def _start(self):
        self._generation += 1
        self._reset_clock = True
        self._count = 0
        self._iterations = 0
        self._loop = bool(self._options.get("loop", False))
        self._completed = False
        self._error = None
        self._info = {}
        self._state = {}
        if self._view_transform:
            self.set_view(*self._view_transform)
        self._task = self.page.run_task(self._run, self._generation)

    def reload(self, src: str | Path | None = None) -> None:
        """Retry or replace the source. Creation options are reused."""
        self._stop()
        self._take_commands()
        if src is not None:
            self._options["src"] = str(Path(src).expanduser().resolve())
        if self._mounted:
            self._start()

    async def _dispatch(self, kind, data):
        if kind == "error":
            await self._report(data)
        elif kind == "hit":
            await _emit(self._on_hit, self, data, "hit")

    async def _report(self, message):
        self._error = message
        if self._on_error is None:
            log.error("%s: %s", type(self).__name__, message)
        else:
            await _emit(self._on_error, self, message, "error")

    async def _run(self, generation: int) -> None:
        async with self._lifecycle:
            await self._playback(generation)

    async def _playback(self, generation: int) -> None:
        if generation != self._generation:
            return
        loop = asyncio.get_running_loop()
        wake = asyncio.Event()
        self._signal = (loop, wake)
        self._render_task = asyncio.current_task()
        pending = []
        try:
            async with self.session() as session:
                if generation != self._generation:
                    return
                self._active_session = session
                self._pid = session.pid
                self._info = session.info
                last = None
                deadline = None
                while generation == self._generation:
                    wake.clear()
                    # RawImage loses its data channel while a control is hidden.
                    if not self.visible:
                        self._reset_clock = True
                        await asyncio.sleep(0.08)
                        continue
                    if self._mounted and not self.page.app_visible:
                        self._reset_clock = True
                        await self.page.wait_until_visible()
                        continue
                    with self._guard:
                        commands = self._drain_commands()
                        pending, self._waiters = self._waiters, []
                    if self._paused and self._count and not commands and not pending:
                        await wake.wait()
                        continue
                    start = time.perf_counter()
                    if deadline is None or self._paused or self._reset_clock:
                        deadline = start
                    dt = (
                        0
                        if self._paused or self._reset_clock or last is None
                        else min(60.0 / self._speed, max(0.0, start - last))
                    )
                    last = start
                    self._reset_clock = False
                    frame = await session.frame(dt * self._speed, *commands)
                    if generation != self._generation:
                        break
                    changed = (
                        bool(commands)
                        or self._latest is None
                        or frame.pixels is not self._latest.pixels
                    )
                    if changed:
                        await self._image.render_rgba(*self._size, frame.pixels, premultiplied=True)
                    if generation != self._generation:
                        break
                    self._latest = frame
                    self._state = frame.state
                    if commands and not any(name == "error" for name, _ in frame.events):
                        self._error = None
                    self._loop = self._state.get("loop", self._loop)
                    self._iterations = self._state.get("iterations", self._iterations)
                    was_completed = self._completed
                    self._completed = bool(frame.state.get("completed"))
                    if self._completed:
                        self.pause()
                    self._count += int(changed)
                    self._finish_frame_waiters(pending, frame)
                    pending = []
                    if self._count == 1 and changed:
                        await _emit(self._on_ready, self, self._info, "ready")
                    if generation != self._generation:
                        return
                    if self._completed and not was_completed:
                        await _emit(self._on_complete, self, self._state, "complete")
                    if generation != self._generation:
                        return
                    if self._state.get("loops_crossed", 0):
                        await _emit(self._on_loop, self, self._state, "loop")
                    for kind, data in frame.events:
                        if generation != self._generation:
                            return
                        await self._dispatch(kind, data)
                    # Flet already waits for an ACK. Never queue a backlog of frames.
                    period = 1 / self._fps
                    deadline += period
                    now = time.perf_counter()
                    if deadline < now - period:
                        deadline = now
                    delay = deadline - now
                    if delay > 0.04:
                        # Control commands must wake low-FPS playback promptly.
                        try:
                            await asyncio.wait_for(wake.wait(), delay)
                            deadline = None
                        except TimeoutError:
                            pass
                    elif delay > 0 and sys.platform == "win32":
                        # asyncio timers may be quantized to 15.6 ms on Windows.
                        # Python 3.11+ uses a high resolution waitable timer for
                        # sleep. Never change the timer resolution system-wide.
                        await asyncio.to_thread(time.sleep, delay)
                    else:
                        await asyncio.sleep(max(0, delay))
        except Exception as exc:
            if generation == self._generation:
                # An invalid replacement must not be mistaken for its predecessor.
                if self._count == 0 and self._mounted:
                    try:
                        await asyncio.wait_for(self._image.clear(), timeout=0.75)
                    except (OSError, RuntimeError, TimeoutError):
                        pass
                await self._report(str(exc) or type(exc).__name__)
        finally:
            if self._render_task is asyncio.current_task():
                self._render_task = None
            if generation == self._generation:
                self._active_session = None
                self._signal = self._pid = None
                with self._guard:
                    pending.extend(self._waiters)
                    self._waiters = []
            self._finish_frame_waiters(pending, error=self._error)
