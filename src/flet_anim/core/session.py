"""Isolated native renderer and immutable frame protocol."""

import asyncio
import json
import math
import multiprocessing as mp
from dataclasses import dataclass
from multiprocessing.shared_memory import SharedMemory
from typing import Protocol

from ..capabilities import missing_dependencies


class RenderError(RuntimeError):
    """A model failed to load, render, or respond."""


def frame_size(width, height):
    if not all(type(x) is int and 1 <= x <= 4096 for x in (width, height)):
        raise ValueError("Width and height must be integers in the range 1..4096")
    return width, height


@dataclass(frozen=True, slots=True)
class Frame:
    width: int
    height: int
    pixels: bytes
    state: dict
    events: list

    def image(self):
        """Return a straight-alpha Pillow image suitable for PNG output."""
        from PIL import Image

        return Image.frombytes("RGBa", (self.width, self.height), self.pixels).convert("RGBA")


class Session(Protocol):
    info: dict

    @property
    def pid(self) -> int | None: ...
    async def __aenter__(self): ...
    async def __aexit__(self, *exc): ...
    async def frame(self, delta: float = 0, *commands) -> Frame: ...
    async def close(self): ...


class RenderSession:
    """A single in-flight frame per renderer. Flet's embedded executable
    supports multiprocessing spawn, including a packaged Windows app.
    """

    def __init__(self, module: str, options: dict, width: int, height: int, *, timeout: float = 30):
        self.width, self.height = frame_size(width, height)
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("timeout must be finite and positive")
        self.module = module
        self.options = dict(options)
        self.timeout = timeout
        self.info = {}
        self._process = None
        self._connection = None
        self._pixels = None
        self._started = False
        self._lock = asyncio.Lock()

    @property
    def pid(self):
        return self._process.pid if self._process else None

    async def __aenter__(self):
        if self._started:
            raise RuntimeError("Create a new session for each mount")
        self._started = True
        from ._worker import serve

        extra = self.module.split(".")[1]
        if missing := missing_dependencies(extra):
            raise RenderError(f"Missing {', '.join(missing)}. Install flet-anim[{extra}]")
        context = mp.get_context("spawn")
        try:
            self._pixels = SharedMemory(create=True, size=self.width * self.height * 4)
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
                proc.start()
                self._process = proc
            self.info = (await self._request(None))["info"]
            return self
        except BaseException:
            await self.close()
            raise

    async def _request(self, request):
        conn = self._connection
        if conn is None:
            raise RenderError("No open renderer")

        def exchange():
            if request is not None:
                conn.send_bytes(json.dumps(request, allow_nan=False).encode())
            if not conn.poll(self.timeout):
                raise RenderError(f"Renderer timed out after {self.timeout:g}s")
            return json.loads(conn.recv_bytes())

        try:
            async with asyncio.timeout(self.timeout + 1):
                reply = await asyncio.to_thread(exchange)
        except TimeoutError as exc:
            raise RenderError(f"Renderer timed out after {self.timeout:g}s") from exc
        except (OSError, EOFError, json.JSONDecodeError) as exc:
            code = self._process.exitcode if self._process else None
            raise RenderError(
                f"Renderer stopped (exit {code}). Check the model and graphics driver."
            ) from exc
        if "error" in reply:
            raise RenderError(reply["error"])
        return reply

    async def frame(self, delta: float = 0, *commands) -> Frame:
        if not math.isfinite(delta) or not 0 <= delta <= 60:
            raise ValueError("delta must be in the range 0..60 seconds")
        async with self._lock:
            try:
                result = await self._request({"commands": commands, "delta": delta})
                if self._pixels is None:
                    raise RenderError("Renderer closed during frame transfer")
                return Frame(
                    self.width,
                    self.height,
                    bytes(self._pixels.buf[: self.width * self.height * 4]),
                    result["state"],
                    result["events"],
                )
            except BaseException:
                await self.close()
                raise

    async def close(self):
        proc, self._process = self._process, None
        conn, self._connection = self._connection, None
        pixels, self._pixels = self._pixels, None
        if conn:
            conn.close()
        if pixels:
            pixels.close()
            pixels.unlink()
        if proc:

            def reap():
                proc.join(1.5)
                if proc.is_alive():
                    proc.kill()
                    proc.join()
                proc.close()

            await asyncio.shield(asyncio.to_thread(reap))

    async def __aexit__(self, *exc):
        await self.close()
