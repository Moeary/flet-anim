"""Lightweight playback for raster and software-rendered sources, without OpenGL."""

import asyncio
import bisect
import math
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image

from .session import Frame, RenderError, frame_size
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
        self.select(tag)

    def select(self, tag):
        indices = range(len(self.holds)) if tag is None else self.tags.get(tag)
        if not indices or any(i < 0 or i >= len(self.holds) for i in indices):
            raise ValueError(f"Unknown or invalid animation: {tag}")
        self.tag = tag
        self.indices = indices
        self.ends = []
        total = 0.0
        for index in indices:
            total += self.holds[index]
            self.ends.append(total)
        self.duration = total
        self.info = {
            "duration": total,
            "frames": len(indices),
            "animations": {key: sum(self.holds[i] for i in ids) for key, ids in self.tags.items()},
        }

    def index_at(self, seconds):
        i = min(bisect.bisect_right(self.ends, seconds + 1e-10), len(self.ends) - 1)
        return self.indices[i]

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


def _place(image, width, height, view, filtering):
    zoom, dx, dy = view
    scale = min(width / image.width, height / image.height) * zoom
    x = width * (1 + dx) * 0.5
    y = height * (1 - dy) * 0.5
    if image.mode != "RGBa":
        image = image.convert("RGBA").convert("RGBa")
    if image.size == (width, height) and view == (1, 0, 0):
        return image
    return image.transform(
        (width, height),
        Image.Transform.AFFINE,
        (1 / scale, 0, image.width * 0.5 - x / scale, 0, 1 / scale, image.height * 0.5 - y / scale),
        resample=Image.Resampling.NEAREST if filtering == "nearest" else Image.Resampling.BILINEAR,
    )


class RasterSession:
    """Sequential access on a private thread keeps file I/O out of the UI loop."""

    pid = None

    def __init__(self, source_type, options, width, height, timeout=30):
        self.width, self.height = frame_size(width, height)
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("timeout must be finite and positive")
        self.timeout = timeout
        self.source_type = source_type
        self.options = dict(options)
        self.loop = self.options.pop("loop")
        self.filter = self.options.pop("filtering")
        self.info = {}
        self._source = None
        self._executor = None
        self._used = False
        self._clock = 0.0
        self._iterations = 0
        self._view = (1, 0, 0)
        self._cached = None

    def _open(self):
        self._source = self.source_type(**self.options)
        self.info = self._source.info

    async def __aenter__(self):
        if self._used:
            raise RuntimeError("Create a new session for each mount")
        self._used = True
        self._executor = ThreadPoolExecutor(1, thread_name_prefix="FletAnim")
        try:
            await self._submit(self._open)
            return self
        except BaseException:
            await self.close()
            raise

    async def _submit(self, fn, *args):
        if self._executor is None:
            raise RenderError("No open renderer")
        try:
            async with asyncio.timeout(self.timeout):
                return await asyncio.get_running_loop().run_in_executor(self._executor, fn, *args)
        except TimeoutError as exc:
            raise RenderError("Software renderer timed out") from exc
        except Exception as exc:
            raise RenderError(f"{type(exc).__name__}: {exc}") from exc

    def _draw(self, delta, commands):
        source = self._source
        events = []
        hits = []
        for name, *values in commands:
            try:
                if name == "view":
                    self._view = tuple(values)
                elif name == "hit":
                    hits.append(values)
                elif name == "animation":
                    source.select(values[0])
                    self.info = source.info
                    self.loop = values[1]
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
            except (ValueError, IndexError, KeyError, TypeError) as error:
                events.append(["error", str(error)])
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
            cache_key = (source.tag, source.index_at(self._clock), self._view)
        if cache_key is not None and self._cached and cache_key == self._cached[0]:
            _, result, pixels = self._cached
            state = {"frame": cache_key[1], "animation": cache_key[0]}
        else:
            source.loop = self.loop
            original, state = source.pose(self._clock)
            result = _place(original, self.width, self.height, self._view, self.filter)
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
        return Frame(self.width, self.height, pixels, state, events)

    async def frame(self, delta=0, *commands):
        if not math.isfinite(delta) or not 0 <= delta <= 60:
            raise ValueError("delta must be in the range 0..60 seconds")
        return await self._submit(self._draw, delta, commands)

    def _release(self):
        if self._source is not None:
            self._source.close()
            self._source = None
            self._cached = None

    async def close(self):
        executor, self._executor = self._executor, None
        if executor is not None:
            future = asyncio.get_running_loop().run_in_executor(executor, self._release)
            executor.shutdown(wait=False)
            await asyncio.shield(future)

    async def __aexit__(self, *exc):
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

    def session(self, *, timeout=30):
        return RasterSession(self._source_type, self._options, *self._size, timeout=timeout)

    def seek(self, seconds: float):
        if not math.isfinite(seconds) or seconds < 0:
            raise ValueError("Time must be finite and non-negative")
        self._send("seek", seconds)

    def set_animation(self, name: str | None, *, loop=True):
        self._send("animation", name, loop)
