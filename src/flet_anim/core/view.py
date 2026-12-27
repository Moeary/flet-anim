"""Flet control lifecycle, input coalescing and frame pacing."""

import asyncio
import inspect
import io
import logging
import math
import sys
import threading
import time
import weakref
from collections.abc import Awaitable, Callable, Iterable
from concurrent.futures import Future
from contextlib import suppress
from copy import deepcopy
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any, Generic, Literal, Protocol, TypeAlias, TypeVar

import flet as ft
from PIL import Image

from .._python import mobile_host
from ._paths import local_path
from ._standalone import Standalone, fresh_key
from ._threads import in_thread
from .session import (
    Command,
    Frame,
    RendererLost,
    RenderSession,
    Session,
    frame_size,
    validate_command,
)

log = logging.getLogger(__name__)
_BACKDROP = "#101820"

# A renderer that ran for this long and then fails is replaced once per interval.
_STABLE = 10.0
_RECOVERY_INTERVAL = 600.0


def _encode_web_frame(frame: Frame, codec: Literal["png", "webp"]) -> bytes:
    """Encoded frames need straight alpha, including at antialiased edges."""
    stream = io.BytesIO()
    if codec == "webp":
        try:
            frame.image().save(stream, format="WEBP", quality=85, method=1)
        except KeyError as exc:
            raise RuntimeError("Pillow is missing WebP support. Use web_format='png'.") from exc
    else:
        frame.image().save(stream, format="PNG", compress_level=3)
    return stream.getvalue()


Data = TypeVar("Data")


@dataclass(frozen=True, slots=True)
class AnimationEvent(Generic[Data]):
    """Event data is a snapshot and can be kept after playback advances."""

    control: "AnimationView"
    data: Data
    name: str = "event"


Callback: TypeAlias = Callable[[AnimationEvent[Data]], None | Awaitable[None]]


class EventName(StrEnum):
    READY = "ready"
    ERROR = "error"
    HIT = "hit"
    COMPLETE = "complete"
    LOOP = "loop"
    ANIMATION_CHANGE = "animation_change"
    MOTION_START = "motion_start"
    MOTION_END = "motion_end"
    ANIMATION_EVENT = "animation_event"
    TRACK_EVENT = "track_event"
    SPEECH_END = "speech_end"


_EventKey: TypeAlias = Literal[
    "ready",
    "error",
    "hit",
    "complete",
    "loop",
    "animation_change",
    "motion_start",
    "motion_end",
    "animation_event",
    "track_event",
    "speech_end",
]


async def _emit(
    callback: Callback[Data] | None, control: "AnimationView", data: Data, name: str = "event"
) -> None:
    listeners = control._listeners.get(name, {})
    if not listeners and callback is None:
        return
    generation = control._generation
    # Snapshot keys, not callable objects: a handler may remove a later
    # subscription or replace the player while an earlier callback awaits.
    for token in (None, *listeners):
        if generation != control._generation:
            break
        handler = callback if token is None else listeners.get(token)
        if handler is None:
            continue
        try:
            result = handler(AnimationEvent(control, deepcopy(data), name))
            if inspect.isawaitable(result):
                await result
        except (Exception, asyncio.CancelledError) as exc:
            task = asyncio.current_task()
            if isinstance(exc, asyncio.CancelledError) and task is not None and task.cancelling():
                raise  # The player itself is stopping.
            # Otherwise the handler awaited something that was cancelled. Playback goes on.
            log.exception("Error in %s.on_%s", type(control).__name__, name)
            if name != "error":
                control._error = f"on_{name}: {type(exc).__name__}: {exc}"
                if control._handles_errors:
                    await control._report(control._error)


class _FrameImage(ft.RawImage):
    """Release Flet's cached channel and its bound image callback on detach."""

    _bound: ft.DataChannel | None = None

    def get_data_channel(self, channel_id: int) -> ft.DataChannel:
        current = super().get_data_channel(channel_id)
        if current is not self._bound:
            self.release_channel()
            self._bound = current
        return current

    def release_channel(self) -> None:
        channel, self._bound = self._bound, None
        if channel is not None:
            channel.close()

    def will_unmount(self) -> None:
        self.release_channel()
        super().will_unmount()


class _FrameOutput(Protocol):
    """An independent local window can own the same player and playback loop."""

    loop: asyncio.AbstractEventLoop
    showing: asyncio.Event

    async def present(self, frame: Frame) -> None: ...
    def playback_ended(self, error: str | None) -> None: ...


Held: TypeAlias = dict[Any, Command]


def hold(held: Held, key: object, command: Command | None = None) -> None:
    """Replace what is held for one target. Later commands come last."""
    held.pop(key, None)
    if command is not None:
        held[key] = command


class AnimationView(Standalone, ft.Container):
    """Fixed-resolution RawImage. Native resources are acquired only while mounted."""

    # Lasting commands without a creation option of their own. Copies keep them too.
    _LOOK: frozenset[str] = frozenset()
    # Positions of names in the arguments of a command, and whether None is allowed.
    _NAMES: dict[str, tuple[tuple[int, bool], ...]] = {"animation": ((0, True),)}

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
        web_format: Literal["png", "webp"] = "png",
        on_ready: Callback[dict[str, Any]] | None = None,
        on_error: Callback[str] | None = None,
        on_hit: Callback[dict[str, Any]] | None = None,
        on_complete: Callback[dict[str, Any]] | None = None,
        on_loop: Callback[dict[str, Any]] | None = None,
        mouse_tracking: bool = False,
        mirrored: bool = False,
        **layout,
    ):
        frame_size(width, height)
        if not math.isfinite(pixel_ratio) or pixel_ratio <= 0:
            raise ValueError("pixel_ratio must be positive")
        self._size = frame_size(round(width * pixel_ratio), round(height * pixel_ratio))
        self._pixel_ratio = pixel_ratio
        if web_format not in ("png", "webp"):
            raise ValueError("web_format must be 'png' or 'webp'")
        self._web_format = web_format
        self._logical = width, height
        self._module = module
        self._options = dict(options, src=str(local_path(src).resolve()))
        if mirrored:
            self._options["mirrored"] = True
        self._listeners: dict[str, dict[object, Callback[Any]]] = {}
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
        self._output: _FrameOutput | None = None
        self._tracking = mouse_tracking
        self._tap_rules = False
        self._remote = False
        self._web_connection: object | None = None
        self._suspended = False
        self._signal: tuple[asyncio.AbstractEventLoop, asyncio.Event] | None = None
        self._guard = threading.Lock()
        # A cancelled spawn can still be reaping its worker. Serialize generations
        # of one control without preventing two distinct models from running.
        self._lifecycle = asyncio.Lock()
        self._active_session: Session | None = None
        # In call order. A keyed command replaces its pending predecessor.
        self._commands: dict[object, Command] = {}
        # What a new renderer needs to continue when the player returns to a page.
        self._held: Held = {}
        self._finished = False
        self._recovered: float | None = None
        self._waiters: list[Future[Frame]] = []
        self._render_task: asyncio.Task[Any] | None = None
        self._paused = not autoplay
        self._reset_clock = False
        self._info: dict[str, Any] = {}
        self._state: dict[str, Any] = {}
        self._error: str | None = None
        self._close_failure: Exception | None = None
        self._count = 0
        self._pid: int | None = None
        self._view_transform: tuple[float, float, float] | None = None
        self.fps = fps
        self.speed = speed
        # The client opens the image channel when it builds the control and closes it
        # when the control leaves the screen: a list scrolled on, another tab, a
        # hidden parent or window. None of these is an error, so wait without a limit.
        # A new channel replays the last frame and completes the pending upload.
        # Removing or reloading the player cancels the wait.
        self._image = _FrameImage(
            width=width,
            height=height,
            fit=ft.BoxFit.CONTAIN,
            ready_timeout=None,
            ack_timeout=None,
            key=fresh_key("frame"),
        )
        # What a failure notice has replaced.
        self._behind_notice: ft.Control | None = None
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
            layout.setdefault("bgcolor", _BACKDROP)
        try:
            super().__init__(content=child, width=width, height=height, **layout)
        except TypeError as exc:  # Name the control that the application created.
            message = str(exc).replace("Container.__init__()", f"{type(self).__name__}()")
            raise TypeError(message) from None

    @property
    def mounted(self) -> bool:
        return self._mounted or self._output is not None

    @property
    def web_format(self) -> Literal["png", "webp"]:
        """Remote frame codec. Desktop and Pyodide use the local RGBA transport."""
        return self._web_format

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
    def render_size(self) -> tuple[int, int]:
        """Actual frame width and height in pixels, including the pixel ratio."""
        return self._size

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

    async def save_frame(
        self,
        path: str | Path,
        *,
        snapshot: Image.Image | None = None,
        trim: bool = False,
        overwrite: bool = False,
    ) -> Path:
        """Save the displayed frame as PNG without rerendering or changing playback.

        Pass a previously captured snapshot to keep the exact frame from before
        a file picker opened. With trim, discard only fully transparent margins.
        Empty trimmed frames are rejected. The player's own source files are protected.
        """
        from ..export import save_frame

        frame = self.snapshot() if snapshot is None else snapshot
        return await save_frame(self, path, frame, trim=trim, overwrite=overwrite)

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
        except TimeoutError:
            raise TimeoutError(
                f"No frame was shown within {timeout:g}s. A player that is hidden, "
                "scrolled out of view or on another tab continues once it is visible."
            ) from None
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
        start: float = 0,
        duration: float | None = None,
        fps: float = 25,
        speed: float | None = None,
        size: tuple[int, int] | None = None,
        loop: bool | None = None,
        commands: tuple[Command, ...] | list[Command] = (),
        current: bool = False,
        overwrite: bool = False,
        max_bytes: int = 256 * 1024 * 1024,
        on_progress: Callable[[float], None] | None = None,
    ) -> Path:
        """Encode a new offscreen session. Never advances the mounted player's clock.

        Start and duration are in animation seconds. A nonzero start seeks into
        the selected track, with the rest of the track as the default duration.
        With current, also apply the skin, animation, colors and other lasting changes.
        Pass size=(width, height) in output pixels to render at another resolution.
        on_progress receives fractions from 0 to 1. Cancelling the task before
        publication discards the staged image, including during encoding.
        """
        from ..export import export_animation

        return await export_animation(
            self,
            path,
            start=start,
            duration=duration,
            fps=fps,
            speed=speed,
            size=size,
            loop=loop,
            commands=commands,
            current=current,
            overwrite=overwrite,
            max_bytes=max_bytes,
            on_progress=on_progress,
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
        self._paused = self._finished = False
        self._wake()

    def _wake(self):
        signal = self._signal
        if signal:
            loop, wake = signal
            if not loop.is_closed():
                loop.call_soon_threadsafe(wake.set)

    def _send(self, name, *args, key=None):
        # A bad value must fail in the caller, not end playback on the next frame.
        self._check((name, *args))
        with self._guard:
            self._enqueue((name, *args), key)
        self._wake()

    def _check(self, command: Command) -> None:
        validate_command(command)
        for index, optional in self._NAMES.get(command[0], ()):
            value = command[index + 1] if len(command) > index + 1 else None
            if value is None and optional:
                continue
            if not isinstance(value, str) or not value:
                allowed = "a non-empty name or None" if optional else "a non-empty name"
                raise ValueError(f"{command[0]} expects {allowed}, not {value!r}")

    def _refuse(self, command: Command, state: dict[str, Any]) -> None:
        """The renderer rejected a command. Forget what was noted about it."""

    def _enqueue(self, command, key=None):
        # Consecutive seeks before one frame have only one visible result.
        # A motion switch or another command in between must keep its order.
        if command[0] == "seek" and self._commands:
            recent = next(reversed(self._commands))
            if self._commands[recent][0] == "seek":
                self._commands.pop(recent)
        if key is None:
            key = object()
        else:
            self._commands.pop(key, None)
        self._commands[key] = command

    def _remember(self, held: Held, command: Command) -> None:
        """Hold a command with a lasting effect until another one replaces it."""
        if command[0] == "animation":
            hold(held, "animation", command)

    def _changes(self) -> list[Command]:
        """What turns a new renderer with the creation options into the present look."""
        with self._guard:
            held, pending = dict(self._held), list(self._commands.values())
        for command in pending:
            self._remember(held, command)
        return list(held.values())

    def _look(self) -> list[Command]:
        return [command for command in self._changes() if command[0] in self._LOOK]

    def _adopt(self, commands: Iterable[Command]) -> None:
        for command in commands:
            self._check(command)
            if command[0] not in self._LOOK:
                raise ValueError(f"Unsupported change: {command[0]}")
            self._remember(self._held, command)

    def _restore_held(self) -> None:
        with self._guard:
            later = self._commands
            self._commands = {object(): command for command in self._held.values()}
            for key, command in later.items():
                self._enqueue(command, key)

    def _take_commands(self):
        with self._guard:
            return self._drain_commands()

    def _drain_commands(self):
        commands = list(self._commands.values())
        self._commands.clear()
        return commands

    def set_view(self, zoom: float = 1, x: float = 0, y: float = 0) -> None:
        """Change scale and translation in normalized view units."""
        if not all(map(math.isfinite, (zoom, x, y))) or not 0 < zoom <= 100:
            raise ValueError("Use a positive zoom up to 100 and finite offsets")
        self._view_transform = (zoom, x, y)
        self._send("view", zoom, x, y, key="view")

    @property
    def mirrored(self) -> bool:
        return bool(self._options.get("mirrored"))

    def set_mirrored(self, enabled: bool = True) -> None:
        """Flip the picture horizontally. Pointer positions and queries follow it."""
        self._options["mirrored"] = bool(enabled)
        self._send("mirror", bool(enabled), key="mirror")

    def _size_changed(self, e):
        if e.width > 0 and e.height > 0:
            self._logical = e.width, e.height

    def _coords(self, pos):
        # CONTAIN leaves a letterbox when the parent constrains our initial size.
        w, h = self._size
        lw, lh = self._logical
        scale = min(lw / w, lh / h)
        return ((pos.x - (lw - w * scale) / 2) / scale, (pos.y - (lh - h * scale) / 2) / scale)

    def subscribe(self, name: EventName | _EventKey, callback: Callback[Any]) -> Callable[[], None]:
        """Receive events in registration order, after the constructor callback.

        The returned function removes just this subscription and is safe to call twice.
        Configure UI subscriptions on the owning page's event loop.
        """
        try:
            event = EventName(name)
        except ValueError as exc:
            raise ValueError(f"Unknown animation event: {name!r}") from exc
        if not callable(callback):
            raise TypeError("An event listener must be callable")
        token = object()
        self._listeners.setdefault(event, {})[token] = callback
        if event == "hit":
            self._pointers()
        owner = weakref.ref(self)

        def remove() -> None:
            actor = owner()
            if (
                actor is not None
                and actor._listeners[event].pop(token, None) is not None
                and event == "hit"
            ):
                actor._pointers()

        return remove

    @property
    def on_hit(self) -> Callback[dict[str, Any]] | None:
        """Hit observer. Replacing it leaves the model's behavior rules intact."""
        return self._on_hit

    @on_hit.setter
    def on_hit(self, callback: Callback[dict[str, Any]] | None) -> None:
        if callback is not None and not callable(callback):
            raise TypeError("on_hit must be a callable or None")
        self._on_hit = callback
        self._pointers()

    def _pointers(self, *, tracking: bool | None = None, taps: bool | None = None) -> None:
        """Change model input bindings without restarting its renderer."""
        if tracking is not None:
            self._tracking = tracking
        if taps is not None:
            self._tap_rules = taps
        if self._behind_notice is not None:
            return  # Applied when the picture returns.
        self._own()
        watch_tap = self._tap_rules or self._on_hit is not None or bool(self._listeners.get("hit"))
        active = watch_tap or self._tracking
        if not active and not self._mounted:
            self.content = self._image
            return
        if not isinstance(self.content, ft.GestureDetector):
            if not active:
                return
            self.content = ft.GestureDetector(
                content=self._image,
                on_size_change=self._size_changed,
                hover_interval=15,
                drag_interval=15,
            )
        detector = self.content
        detector.on_hover = self._hover if self._tracking else None
        detector.on_pan_update = self._hover if self._tracking else None
        # A listener-less detector can stop building its RawImage on desktop.
        detector.on_tap_up = self._tap if watch_tap or not active else None
        if self._mounted:
            self.update()
            self._wake()

    def _hover(self, e):
        if e.local_position is not None:
            self._send("drag", *self._coords(e.local_position), key="drag")

    def _tap(self, e):
        if e.local_position is not None and (
            self._on_hit is not None or self._tap_rules or self._listeners.get("hit")
        ):
            x, y = self._coords(e.local_position)
            if 0 <= x < self._size[0] and 0 <= y < self._size[1]:
                self._send("hit", x, y)

    def _session_size(self, size: tuple[int, int] | None) -> tuple[int, int]:
        if size is None:
            return self._size
        if not isinstance(size, tuple) or len(size) != 2:
            raise ValueError("Use size=(width, height) in pixels")
        return frame_size(*size)

    def session(self, *, timeout: float = 30, size: tuple[int, int] | None = None) -> Session:
        """Create a separate renderer, optionally at a different size in pixels."""
        return RenderSession(
            self._module, self._options, *self._session_size(size), timeout=timeout
        )

    def _attach_output(self, output: _FrameOutput, *, timeout: float = 30) -> None:
        if self.mounted:
            raise RuntimeError(
                "This player already has a host. Pass a new player or the file path."
            )
        self._output = output
        self._output_timeout = timeout
        self._start()

    def _detach_output(self, output: _FrameOutput) -> None:
        if self._output is output:
            self._output = None
            self._release_view()

    def did_mount(self) -> None:
        if self._output is not None:
            raise RuntimeError("Close the desktop pet before adding its player to a page")
        super().did_mount()
        self._mounted = True
        self._remote = self.page.web and not getattr(
            self.page.session.connection, "local_data_transport", False
        )
        if self._remote:
            self._web_connection = self.page.session.connection
            self._listen_for_reconnect()
        self._start()

    def _listen_for_reconnect(self) -> None:
        # Flet may retain the page for an hour after a WebSocket disconnect.
        # A fresh data channel signals that this particular image can render
        # again. Leave the application's page event handlers untouched.
        image = self._image
        capture: Callable[..., Any] | None = image.on_data_channel_open

        async def opened(event):
            if not self._mounted or self._image is not image:
                return
            page = self.page
            connection = page.session.connection
            if connection is None:
                return
            if connection is not self._web_connection and not page.app_visible:
                # Flet 1.1.4 can retain HIDE from the old document when a
                # browser reloads. Complete that client's DETACH only on an
                # actual new connection, never on a hidden tab's own channel.
                detach: ft.Event[Any] = ft.AppLifecycleStateChangeEvent(
                    "app_lifecycle_state_change", page, ft.AppLifecycleState.DETACH
                )
                page.before_event(detach)
            self._web_connection = connection
            if capture is not None:
                result = capture(event)
                if inspect.isawaitable(result):
                    await result
            if self._suspended and self.page.session.connection is not None:
                self._start()

        image.on_data_channel_open = opened

    async def _watch_connection(self, generation: int) -> None:
        # Paused players and hidden tabs can wait forever without another
        # render or ACK. Poll only while a renderer is actually in use.
        while generation == self._generation:
            try:
                connection = self.page.session.connection
            except RuntimeError:  # Flet already expired the disconnected session.
                self._release_view()
                return
            if connection is not self._web_connection:
                self._suspended = True
                self._release_view()
                self._listen_for_reconnect()
                self.update()
                return
            await asyncio.sleep(0.5)

    def will_unmount(self) -> None:
        self._mounted = False
        self._remote = self._suspended = False
        self._release_view()
        super().will_unmount()

    def _show_notice(self) -> None:
        """Say why the player stays empty when the application does not handle errors."""
        if not self._mounted or self._behind_notice is not None or self._handles_errors:
            return
        # Messages may contain paths of the server. Its log has the details.
        self._own()
        text = "This animation is unavailable." if self._remote else str(self._error)
        self._behind_notice = self.content
        color = ft.Colors.RED_200 if self.bgcolor == _BACKDROP else ft.Colors.ERROR
        self.content = ft.Text(text, size=12, color=color)
        with suppress(RuntimeError, OSError):  # The client may be the one that failed.
            self.update()

    def _hide_notice(self) -> bool:
        if self._behind_notice is None:
            return False
        self._own()
        self.content, self._behind_notice = self._behind_notice, None
        self._pointers()
        return True

    def _release_view(self) -> None:
        self._hide_notice()
        self._web_connection = None
        self._stop()
        for command in self._take_commands():
            self._remember(self._held, command)
        self._state = {}
        self._info = {}
        self._count = 0
        # RawImage retains the last uploaded packet for channel reconnects.
        # A detached player no longer needs that buffer or its old channel.
        self._renew_image()

    def _renew_image(self) -> None:
        self._own()
        previous = self._image
        previous.release_channel()
        self._image = _FrameImage(
            width=previous.width,
            height=previous.height,
            fit=previous.fit,
            ready_timeout=previous.ready_timeout,
            ack_timeout=previous.ack_timeout,
            # The client may keep the widget of the old image. Another key makes it
            # build a new one, which opens a new data channel.
            key=fresh_key("frame"),
        )
        if self.content is previous:
            self.content = self._image
        elif isinstance(self.content, ft.GestureDetector) and self.content.content is previous:
            self.content.content = self._image

    async def wait_closed(self, *, timeout: float = 30) -> None:
        """After removal from a page, await the release of this view's renderer."""
        if self.mounted:
            raise RuntimeError(
                "Remove the player from its page or close its pet before waiting for close"
            )
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("timeout must be finite and positive")
        if self._render_task is asyncio.current_task():
            raise RuntimeError("Call wait_closed() outside the player's callbacks")
        async with asyncio.timeout(timeout):
            async with self._lifecycle:
                if self._close_failure is not None:
                    raise self._close_failure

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
        self._suspended = self._remote and self.page.session.connection is None
        if self._suspended:
            return
        if self._hide_notice():
            # The client discarded the picture along with its channel.
            self._renew_image()
            self.update()
        self._generation += 1
        self._reset_clock = True
        self._count = 0
        self._iterations = 0
        self._loop = bool(self._options.get("loop", False))
        self._completed = False
        if self._finished:
            # Completion paused the player, not the application. Play it again.
            self._finished = self._paused = False
        self._error = None
        self._close_failure = None
        self._info = {}
        self._state = {}
        self._restore_held()
        if self._view_transform:
            self.set_view(*self._view_transform)
        if self._output is not None:
            self._task = asyncio.run_coroutine_threadsafe(
                self._run(self._generation), self._output.loop
            )
        else:
            self._task = self.page.run_task(self._run, self._generation)

    def reload(self, src: str | Path | None = None) -> None:
        """Retry or replace the source with the creation options.

        Later changes, such as another skin, are dropped. A player that only
        leaves the page and returns keeps them.
        """
        self._stop()
        self._take_commands()
        self._held = {}
        if src is not None:
            self._options["src"] = str(local_path(src).resolve())
        if self.mounted:
            self._start()

    async def _dispatch(self, kind, data):
        if kind == "error":
            await self._report(data)
        elif kind == "hit":
            await _emit(self._on_hit, self, data, "hit")

    @property
    def _handles_errors(self) -> bool:
        return self._on_error is not None or bool(self._listeners.get("error"))

    async def _report(self, message):
        self._error = message
        if not self._handles_errors:
            log.error("%s: %s", type(self).__name__, message)
        else:
            await _emit(self._on_error, self, message, "error")

    async def _run(self, generation: int) -> None:
        async with self._lifecycle:
            if not self._remote:
                try:
                    await self._playback(generation)
                finally:
                    if self._output is not None and generation == self._generation:
                        self._output.playback_ended(self._error)
                return
            watcher = asyncio.create_task(self._watch_connection(generation))
            try:
                await self._playback(generation)
            finally:
                watcher.cancel()
                await asyncio.gather(watcher, return_exceptions=True)

    async def _present(self, frame: Frame) -> None:
        if self._output is not None:
            await self._output.present(frame)
            return
        image, channel = self._image, self._image._bound
        notice = None
        if not self._count:
            notice = asyncio.get_running_loop().call_later(
                20,
                log.info,
                "%s has waited 20 s for the page to show it. It starts once it is visible.",
                type(self).__name__,
            )
        try:
            if self._remote:
                # Flet sends premultiplied translucent RGBA uncompressed over
                # WebSocket. Keep one encoded packet in flight and await its ACK.
                packet = await in_thread(_encode_web_frame, frame, self._web_format)
                await image.render_encoded(packet)
            else:
                await image.render_rgba(*self._size, frame.pixels, premultiplied=True)
        finally:
            if notice is not None:
                notice.cancel()
        if image._bound is not channel:
            # Continue from this pose instead of skipping the time spent out of view.
            self._reset_clock = True

    def _can_recover(self, exc: Exception, loaded: float) -> bool:
        """A driver reset must not end a player that has been running for hours."""
        now = time.monotonic()
        if (
            not isinstance(exc, RendererLost)
            or not self.mounted
            or now - loaded < _STABLE
            or (self._recovered is not None and now - self._recovered < _RECOVERY_INTERVAL)
        ):
            return False
        self._recovered = now
        return True

    def _check_info(self) -> None:
        """Log what will not work with the file that was just loaded."""
        if missing := self._info.get("unsupported"):
            name = type(self).__name__
            log.warning("%s leaves out parts of the file: %s", name, ", ".join(missing))

    def _advance_behavior(self, delta: float, frame: Frame, commands: list) -> None:
        """Model players can schedule interactions without a separate background task."""

    async def _playback(self, generation: int) -> None:
        if generation != self._generation:
            return
        loop = asyncio.get_running_loop()
        wake = asyncio.Event()
        self._signal = (loop, wake)
        self._render_task = asyncio.current_task()
        pending = []
        restoring = bool(self._held)
        loaded = math.inf
        try:
            renderer = self.session()
            # A desktop host can allow extra time to load a large model. Keep the
            # normal lost-renderer deadline for every request after the first frame.
            frame_timeout = None
            if self._output is not None and isinstance(renderer, RenderSession):
                frame_timeout = renderer.timeout
                renderer.timeout = max(frame_timeout, self._output_timeout)
            async with renderer as session:
                if generation != self._generation:
                    return
                self._active_session = session
                self._pid = session.pid
                self._info = session.info
                self._check_info()
                loaded = time.monotonic()
                if restoring:
                    # The first pose decides the framing. Keep it as it was before
                    # the held changes, which follow with the first visible frame.
                    await session.frame(0)
                last = None
                deadline = None
                while generation == self._generation:
                    wake.clear()
                    # RawImage loses its data channel while a control is hidden.
                    if not self.visible:
                        self._reset_clock = True
                        await asyncio.sleep(0.08)
                        continue
                    # Even a hidden pet needs its first frame to confirm a successful open.
                    if (
                        self._output is not None
                        and self._count
                        and not self._output.showing.is_set()
                    ):
                        self._reset_clock = True
                        await self._output.showing.wait()
                        continue
                    # A minimized desktop can still report app_visible=True.
                    # Only the page's own preview should park. An external pet
                    # has a separate window and its own visibility event.
                    if (
                        self._mounted
                        and not self.page.web
                        and not mobile_host()
                        and self.page.window.minimized
                    ):
                        self._reset_clock = True
                        await asyncio.sleep(0.15)
                        continue
                    if self._mounted and not self.page.app_visible:
                        self._reset_clock = True
                        await self.page.wait_until_visible()
                        continue
                    with self._guard:
                        commands = self._drain_commands()
                        pending, self._waiters = self._waiters, []
                    held = dict(self._held)
                    for command in commands:
                        self._remember(self._held, command)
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
                    if frame_timeout is not None and isinstance(renderer, RenderSession):
                        renderer.timeout = frame_timeout
                        frame_timeout = None
                    if generation != self._generation:
                        break
                    changed = (
                        bool(commands)
                        or self._latest is None
                        or frame.pixels is not self._latest.pixels
                    )
                    if changed:
                        await self._present(frame)
                    if generation != self._generation:
                        break
                    self._latest = frame
                    if rejected := frame.state.pop("_rejected", None):
                        # Do not repeat an unknown name for the next renderer.
                        self._held = held
                        for index, command in enumerate(commands):
                            if index not in rejected:
                                self._remember(self._held, command)
                            else:
                                self._refuse(command, frame.state)
                    self._state = frame.state
                    if commands and not any(name == "error" for name, _ in frame.events):
                        self._error = None
                    self._loop = self._state.get("loop", self._loop)
                    self._iterations = self._state.get("iterations", self._iterations)
                    was_completed = self._completed
                    self._completed = bool(frame.state.get("completed"))
                    if self._completed and not self._paused:
                        self._finished = True
                        self.pause()
                    self._advance_behavior(dt, frame, commands)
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
                        await in_thread(time.sleep, delay)
                    else:
                        await asyncio.sleep(max(0, delay))
        except Exception as exc:
            if generation == self._generation and self._can_recover(exc, loaded):
                log.warning("%s restarts once by itself: %s", type(self).__name__, exc)
                with self._guard:
                    self._waiters = pending + self._waiters
                    pending = []
                self._start()  # Waits until this run has released its resources.
            elif generation == self._generation:
                # An invalid replacement must not be mistaken for its predecessor.
                if self._count == 0 and self._mounted:
                    try:
                        await asyncio.wait_for(self._image.clear(), timeout=0.75)
                    except (OSError, RuntimeError, TimeoutError):
                        pass
                await self._report(str(exc) or type(exc).__name__)
                if generation == self._generation:
                    self._show_notice()
            elif not self.mounted:
                # A session's __aexit__ can fail after _stop changed generation.
                # A replacement must never inherit its predecessor's error.
                self._close_failure = exc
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
