"""Lightweight playback for raster and software-rendered sources, without OpenGL."""

import asyncio
import bisect
import math
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Self

from PIL import Image

from ._names import unknown
from ._threads import settled
from .session import (
    Command,
    Frame,
    RenderError,
    describe,
    describe_load,
    finish_cleanup,
    frame_size,
    validate_frame,
    wait_awake,
)
from .view import AnimationView


def rate(value):
    if not math.isfinite(value) or not 0 < value <= 1000:
        raise ValueError("frame_rate must be between 0 (exclusive) and 1000")
    return float(value)


class Timeline:
    """Random access to frames with independent durations and optional named clips."""

    def __init__(self, holds, tags=None, tag=None):
        if not holds or any(not math.isfinite(v) or v <= 0 for v in holds):
            raise ValueError("Every frame must have a finite positive duration")
        self.holds = holds
        self.tags = tags or {}
        for name, indices in self.tags.items():
            if not indices or min(indices) < 0 or max(indices) >= len(holds):
                raise ValueError(f"Frame tag outside source: {name!r}")
        self.info: dict[str, Any] = {}
        self.select(tag)

    def select(self, tag):
        if tag is not None and tag not in self.tags:
            raise unknown("animation", tag, self.tags)
        indices = range(len(self.holds)) if tag is None else self.tags[tag]
        self.tag = tag
        self.indices = indices
        self.ends = []
        total = 0.0
        for index in indices:
            total += self.holds[index]
            self.ends.append(total)
        self.duration = total
        self.info.update(
            duration=total,
            frames=len(indices),
            animations={key: sum(self.holds[i] for i in ids) for key, ids in self.tags.items()},
        )

    def index_at(self, seconds):
        i = min(bisect.bisect_right(self.ends, seconds + 1e-10), len(self.ends) - 1)
        return self.indices[i]

    def image(self, index: int) -> Image.Image:
        raise NotImplementedError

    def pose(self, seconds):
        index = self.index_at(seconds)
        return self.image(index), {"frame": index, "animation": self.tag}

    def close(self):
        pass


def tag_frames(start, end, direction="forward"):
    if not 0 <= start <= end < 100000:
        raise ValueError("Invalid frame tag interval")
    seq = list(range(start, end + 1))
    if direction in ("reverse", "pingpong_reverse"):
        seq.reverse()
    if direction in ("pingpong", "pingpong_reverse"):
        seq += seq[-2:0:-1]
    return seq


def _place(image, width, height, view, filtering, mirrored=False):
    zoom, dx, dy = view
    scale = min(width / image.width, height / image.height) * zoom
    x = width * (1 + dx) * 0.5
    y = height * (1 - dy) * 0.5
    if image.mode != "RGBa":
        image = image.convert("RGBA").convert("RGBa")
    if image.size == (width, height) and view == (1, 0, 0):
        return image.transpose(Image.Transpose.FLIP_LEFT_RIGHT) if mirrored else image
    side = -1 if mirrored else 1
    return image.transform(
        (width, height),
        Image.Transform.AFFINE,
        (
            side / scale,
            0,
            image.width * 0.5 - side * x / scale,
            0,
            1 / scale,
            image.height * 0.5 - y / scale,
        ),
        resample=Image.Resampling.NEAREST if filtering == "nearest" else Image.Resampling.BILINEAR,
    )


class RasterSession:
    """Use a private thread on native hosts and the Flet web worker in Pyodide."""

    pid = None

    def __init__(self, source_type, options, width, height, timeout=30):
        self.width, self.height = frame_size(width, height)
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("timeout must be finite and positive")
        self.timeout = timeout
        self.source_type = source_type
        self.options = dict(options)
        self.loop = bool(self.options.pop("loop"))
        self.filter = self.options.pop("filtering")
        self.mirrored = bool(self.options.pop("mirrored", False))
        self.info = {}
        self._source = None
        self._inline = sys.platform == "emscripten"
        self._executor: ThreadPoolExecutor | None = None
        self._closing: asyncio.Future[None] | None = None
        self._used = False
        self._clock = 0.0
        self._iterations = 0
        self._view = (1, 0, 0)
        self._cached = None

    def _open(self):
        self._source = self.source_type(**self.options)
        self.info = self._source.info

    async def __aenter__(self) -> Self:
        if self._used or self._closing is not None:
            raise RuntimeError("Create a new session for each mount")
        self._used = True
        if not self._inline:
            self._executor = ThreadPoolExecutor(1, thread_name_prefix="FletAnim")
        try:
            await self._submit(self._open)
            return self
        except BaseException:
            await self.close()
            raise

    async def _submit(self, fn, *args):
        try:
            if self._inline:
                # Pyodide runs in a browser worker without native Python threads.
                # Yield between frames so local input and cancellation still run.
                await asyncio.sleep(0)
                return fn(*args)
            if self._executor is None:
                raise RenderError("No open renderer")
            call = asyncio.get_running_loop().run_in_executor(self._executor, settled, fn, *args)
            return await wait_awake(call, self.timeout)
        except TimeoutError as exc:
            raise RenderError("Software renderer timed out") from exc
        except RenderError:
            raise
        except Exception as exc:
            if self._source is None:
                raise RenderError(describe_load(exc, self.options.get("src", "the model"))) from exc
            raise RenderError(f"{type(exc).__name__}: {exc}") from exc

    def _draw(self, delta, commands):
        source = self._source
        if source is None:
            raise RenderError("No open renderer")
        events: list[list[Any]] = []
        hits, rejected = [], []
        for index, (name, *values) in enumerate(commands):
            try:
                if name == "view":
                    self._view = tuple(values)
                elif name == "mirror":
                    self.mirrored = bool(values[0])
                elif name == "hit":
                    hits.append(values)
                elif name == "animation":
                    source.select(values[0])
                    self.info = source.info
                    self.loop = bool(values[1])
                    self._clock = 0.0
                    self._iterations = 0
                elif name == "restart":
                    self._clock = 0.0
                    self._iterations = 0
                elif name == "seek":
                    seconds = values[0]
                    if not math.isfinite(seconds) or seconds < 0:
                        raise ValueError("Time must be finite and non-negative")
                    self._clock = seconds
                elif hasattr(source, "command"):
                    source.command(name, *values)
                else:
                    raise ValueError(f"Unsupported command: {name}")
            except Exception as error:
                events.append(["error", describe(error)])
                rejected.append(index)
        duration = source.duration
        value = self._clock + delta
        finished = not self.loop and value >= duration - 1e-10
        crossed = 0
        if self.loop and duration:
            # Count actual playback only. A seek may itself wrap the cursor.
            crossed = max(
                0, int((value + 1e-10) // duration) - int((self._clock + 1e-10) // duration)
            )
            self._iterations += crossed
            value %= duration
            if duration - value < 1e-10:
                value = 0.0
        self._clock = min(value, duration)
        cache_key = None
        if isinstance(source, Timeline):
            cache_key = (source.tag, source.index_at(self._clock), self._view, self.mirrored)
        if cache_key is not None and self._cached and cache_key == self._cached[0]:
            _, result, pixels = self._cached
            state = {"frame": cache_key[1], "animation": cache_key[0]}
        else:
            source.loop = self.loop
            try:
                original, state = source.pose(self._clock)
            except Exception as exc:
                # Some damage shows only when its frame is due.
                action = f"draw frame {cache_key[1]} of" if cache_key else "draw"
                src = self.options.get("src", "the model")
                raise RenderError(describe_load(exc, src, action)) from exc
            result = _place(
                original, self.width, self.height, self._view, self.filter, self.mirrored
            )
            pixels = result.tobytes()
            if cache_key is not None:
                self._cached = (cache_key, result, pixels)
        for x, y in hits:
            alpha = 0
            if 0 <= x < self.width and 0 <= y < self.height:
                alpha = result.getpixel((int(x), int(y)))[3]
            events.append(["hit", {"x": x, "y": y, "alpha": alpha, "inside": alpha > 0}])
        state.update(
            time=self._clock,
            duration=duration,
            completed=finished,
            loop=self.loop,
            iterations=self._iterations,
            loops_crossed=crossed,
        )
        if rejected:
            state["_rejected"] = rejected
        return Frame(self.width, self.height, pixels, state, events)

    async def frame(self, delta: float = 0, *commands: Command) -> Frame:
        validate_frame(delta, commands)
        if self._source is None or self._closing is not None:
            raise RenderError("No open renderer")
        try:
            return await self._submit(self._draw, delta, commands)
        except BaseException:
            await self.close()
            raise

    def _release(self) -> None:
        if self._source is not None:
            self._source.close()
            self._source = None
            self._cached = None

    async def close(self) -> None:
        if self._inline:
            self._release()
            return
        executor, self._executor = self._executor, None
        if executor is not None:
            self._closing = asyncio.get_running_loop().run_in_executor(executor, self._release)
            executor.shutdown(wait=False)
        if self._closing is not None:
            await finish_cleanup(self._closing)

    async def __aexit__(self, *exc: object) -> None:
        await self.close()


class RasterView(AnimationView):
    """Animation with a seekable software timeline."""

    def __init__(
        self, src: str | Path, source_type, *, loop=True, filtering="linear", options=None, **layout
    ):
        if filtering not in ("nearest", "linear"):
            raise ValueError("filtering must be 'nearest' or 'linear'")
        self._source_type = source_type
        super().__init__(
            "software", src, options=dict(options or {}, loop=loop, filtering=filtering), **layout
        )

    def session(self, *, timeout: float = 30, size: tuple[int, int] | None = None) -> RasterSession:
        return RasterSession(
            self._source_type, self._options, *self._session_size(size), timeout=timeout
        )

    def seek(self, seconds: float) -> None:
        if not math.isfinite(seconds) or seconds < 0:
            raise ValueError("Time must be finite and non-negative")
        self._send("seek", seconds)

    def set_animation(self, name: str | None, *, loop: bool = True) -> None:
        self._send("animation", name, loop)
