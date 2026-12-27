"""Isolated native renderer and frame protocol."""

from __future__ import annotations

import asyncio
import json
import math
import signal
import sys
import weakref
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol, Self, TypeAlias, TypeVar

from PIL import Image

from .._python import mobile_host, remedy
from ..capabilities import check_backend, missing_dependencies
from ._threads import in_thread

if TYPE_CHECKING:
    from multiprocessing.process import BaseProcess
    from multiprocessing.shared_memory import SharedMemory

    if sys.platform == "win32":
        from multiprocessing.connection import PipeConnection as _Connection
    else:
        from multiprocessing.connection import Connection as _Connection

Command: TypeAlias = tuple[Any, ...] | list[Any]
Result = TypeVar("Result")


class RenderError(RuntimeError):
    """A model failed to load, render, or respond."""


class RendererLost(RenderError):
    """A renderer that had loaded its model crashed, failed or stopped responding."""


def describe(exc: Exception) -> str:
    """Own messages are complete. Name the type of everything else."""
    if type(exc) in (ValueError, RuntimeError) and str(exc):
        return str(exc)
    return f"{type(exc).__name__}: {exc}"


def describe_load(exc: Exception, src: str | Path, action: str = "load") -> str:
    """Parsers stumble over damaged files in many ways. Say which model it was."""
    name = Path(src).name
    if str(exc) and (
        type(exc) in (ValueError, RuntimeError, RenderError)
        or isinstance(exc, (OSError, ImportError))
    ):
        return f"Could not {action} {name}: {exc}"
    return (
        f"Could not {action} {name}. The model or one of its files is damaged "
        f"or has an unexpected structure ({type(exc).__name__}: {exc})"
    )


def frame_size(width: int, height: int) -> tuple[int, int]:
    if not all(type(x) is int and 1 <= x <= 4096 for x in (width, height)):
        raise ValueError("Width and height must be integers in the range 1..4096")
    return width, height


def validate_command(command: Command) -> None:
    """Commands travel to the renderer as JSON. Reject anything else by name."""
    try:
        json.dumps(command, allow_nan=False)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(
            f"{command[0]} accepts only finite numbers, text, booleans, lists and None: {exc}"
        ) from exc


def validate_frame(delta: float, commands: tuple[Command, ...]) -> None:
    """Reject malformed client requests before touching a stream or its clock."""
    if not math.isfinite(delta) or not 0 <= delta <= 60:
        raise ValueError("delta must be in the range 0..60 seconds")
    for command in commands:
        if (
            not isinstance(command, (list, tuple))
            or not command
            or not isinstance(command[0], str)
            or not command[0]
        ):
            raise ValueError("Each command needs a non-empty string name")
        name = command[0]
        if name in ("view", "hit", "drag"):
            count = 3 if name == "view" else 2
            if len(command) != count + 1 or not all(
                isinstance(v, (int, float)) and math.isfinite(v) for v in command[1:]
            ):
                raise ValueError(f"{name} requires {count} finite numbers")
            if name == "view" and not 0 < command[1] <= 100:
                raise ValueError("Zoom must be between 0 (exclusive) and 100")
        validate_command(command)


@dataclass(frozen=True, slots=True)
class Frame:
    """Owned RGBA bytes and a state/event snapshot for one acknowledged pose."""

    width: int
    height: int
    pixels: bytes
    state: dict[str, Any]
    events: list[list[Any]]

    def image(self) -> Image.Image:
        """Return a straight-alpha Pillow image suitable for PNG output."""
        return Image.frombytes("RGBa", (self.width, self.height), self.pixels).convert("RGBA")


class Session(Protocol):
    """A single-use renderer, usable with async with on the initiating loop."""

    info: dict[str, Any]
    width: int
    height: int

    @property
    def pid(self) -> int | None: ...
    async def __aenter__(self) -> Self: ...
    async def __aexit__(self, *exc: object) -> None: ...
    async def frame(self, delta: float = 0, *commands: Command) -> Frame: ...
    async def close(self) -> None: ...


async def wait_awake(future: asyncio.Future[Result], timeout: float) -> Result:
    """Wait for a result without counting the time that the computer sleeps.

    The clock of Windows continues through a suspend. One long timer would expire on
    wakeup, before the pending answer can arrive. A short step loses a second at most.
    """
    remaining = timeout
    try:
        while True:
            step = min(1.0, remaining)
            done, _ = await asyncio.wait({future}, timeout=step)
            if done:
                return future.result()
            remaining -= step
            if remaining <= 0:
                raise TimeoutError
    finally:
        future.cancel()


async def finish_cleanup(future: asyncio.Future[None]) -> None:
    """Do not let cancellation release the view lifecycle lock before cleanup."""
    cancellation = None
    while not future.done():
        try:
            await asyncio.shield(future)
        except asyncio.CancelledError as exc:
            cancellation = exc
    future.result()
    if cancellation is not None:
        raise cancellation


class RenderSession:
    """One isolated process and one in-flight frame per renderer."""

    def __init__(
        self, module: str, options: dict[str, Any], width: int, height: int, *, timeout: float = 30
    ) -> None:
        self.width, self.height = frame_size(width, height)
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("timeout must be finite and positive")
        self.module = module
        self.options = dict(options)
        self.timeout = timeout
        self.info: dict[str, Any] = {}
        self._process: BaseProcess | None = None
        self._connection: _Connection | None = None
        self._pixels: SharedMemory | None = None
        self._free: weakref.finalize | None = None
        self._started = False
        self._lock = asyncio.Lock()
        self._closing: asyncio.Task[None] | None = None

    @property
    def pid(self) -> int | None:
        return self._process.pid if self._process else None

    async def __aenter__(self) -> Self:
        if self._started or self._closing is not None:
            raise RuntimeError("Create a new session for each mount")
        self._started = True
        extra = self.module.split(".")[1]
        if sys.platform == "emscripten" or mobile_host():
            check = check_backend(extra)
            raise RenderError(f"{check.message} {check.hint}")

        import multiprocessing as mp
        from multiprocessing.shared_memory import SharedMemory

        from ._spawn import start
        from ._worker import serve

        if extra == "live2d":
            check = check_backend(extra)
            if not check.ready:
                raise RenderError(f"{check.message} {check.hint}")
        elif missing := missing_dependencies(extra):
            raise RenderError(
                f"Missing {', '.join(missing)}. {remedy(f'Install flet-anim[{extra}]')}"
            )
        context = mp.get_context("spawn")
        try:
            self._pixels = SharedMemory(create=True, size=self.width * self.height * 4)
            # An application can exit, or drop the session, without closing it.
            self._free = weakref.finalize(self, _free, self._pixels)
            self._connection, child = context.Pipe()
            with child:
                proc = context.Process(
                    target=serve,
                    name="FletAnim-" + extra,
                    args=(
                        child,
                        self._pixels.name,
                        self.module,
                        self.options,
                        self.width,
                        self.height,
                    ),
                    daemon=True,
                )
                start(proc)
                self._process = proc
            self.info = (await self._request(None))["info"]
            return self
        except BaseException:
            await self.close()
            raise

    async def _request(self, request: bytes | None) -> dict[str, Any]:
        conn = self._connection
        if conn is None:
            raise RenderError("No open renderer")
        failure = RendererLost if self.info else RenderError

        def exchange():
            if request is not None:
                conn.send_bytes(request)
            remaining = self.timeout
            while not conn.poll(min(1.0, remaining)):
                remaining -= 1
                if remaining <= 0:
                    raise failure(f"Renderer timed out after {self.timeout:g}s")
            return json.loads(conn.recv_bytes())

        try:
            call = in_thread(exchange)
            reply = await wait_awake(call, self.timeout + 1)
        except TimeoutError as exc:
            raise failure(f"Renderer timed out after {self.timeout:g}s") from exc
        except (OSError, EOFError, json.JSONDecodeError) as exc:
            raise failure(await self._describe_exit()) from exc
        if "error" in reply:
            raise failure(reply["error"])
        return reply

    async def _describe_exit(self) -> str:
        proc = self._process
        if proc is not None:
            # The pipe closes shortly before the exit code is available.
            await in_thread(proc.join, 1)
        code = proc.exitcode if proc else None
        reason = f"exit {code}"
        if code is not None and code < 0:
            try:
                reason = signal.Signals(-code).name
            except ValueError:
                pass
        name = Path(self.options.get("src", "the model")).name
        if not self.info:
            return (
                f"Renderer stopped while loading {name} ({reason}). The model is probably "
                "damaged or was exported for another version. Otherwise check the graphics driver."
            )
        return f"Renderer stopped while playing {name} ({reason}). reload() starts it again."

    async def frame(self, delta: float = 0, *commands: Command) -> Frame:
        validate_frame(delta, commands)
        request = json.dumps(
            {"commands": commands, "delta": float(delta)}, allow_nan=False
        ).encode()
        async with self._lock:
            if self._connection is None or self._closing is not None:
                raise RenderError("No open renderer")
            try:
                result = await self._request(request)
                if self._pixels is None or self._pixels.buf is None:
                    raise RenderError("Renderer closed during frame transfer")
                return Frame(
                    self.width,
                    self.height,
                    bytes(self._pixels.buf[: self.width * self.height * 4]),
                    result["state"],
                    result["events"],
                )
            except BaseException:
                # An interrupted request can leave an unread reply on the pipe.
                await self.close()
                raise

    async def close(self) -> None:
        """Wait for the same cleanup on repeated, concurrent or cancelled closes."""
        if self._closing is None:
            self._closing = asyncio.create_task(self._release())
        await finish_cleanup(self._closing)

    async def _release(self) -> None:
        proc, self._process = self._process, None
        conn, self._connection = self._connection, None
        self._pixels = None
        try:
            if conn:
                conn.close()
        finally:
            try:
                if self._free:
                    self._free()
            finally:
                if proc:
                    await in_thread(_reap, proc)

    async def __aexit__(self, *exc: object) -> None:
        await self.close()


def _free(pixels: SharedMemory) -> None:
    pixels.close()
    pixels.unlink()


def _reap(proc: BaseProcess) -> None:
    proc.join(1.5)
    if proc.is_alive():
        proc.kill()
        proc.join()
    proc.close()
