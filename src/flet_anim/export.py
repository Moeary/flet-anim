"""Deterministic sampling and file output, independent of the Flet page."""

import asyncio
import math
import os
import struct
import sys
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path

from PIL import Image

from ._sources import is_source


def _gif_frame(image: Image.Image) -> Image.Image:
    """Reserve one transparent color and use the same index in every GIF frame."""
    frame = image.convert("RGB").quantize(
        colors=255, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE
    )
    palette = frame.getpalette()
    if palette is None:
        raise ValueError("Could not quantize GIF palette")
    frame.putpalette(palette + [0] * (768 - len(palette)))
    frame.paste(255, mask=image.getchannel("A").point([255] * 128 + [0] * 128))
    frame.info["transparency"] = 255
    return frame


@contextmanager
def _stage(output: Path, overwrite: bool):
    """Publish only completed files, without racing another create-if-absent."""
    output.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(prefix=".flet-anim-", dir=output.parent) as work:
        tmp = Path(work) / output.name
        yield tmp
        if overwrite:
            os.replace(tmp, output)
        else:
            # Hard links may not be available on removable media.
            try:
                os.link(tmp, output)
            except FileExistsError:
                raise
            except OSError:
                import shutil

                with tmp.open("rb") as src:
                    dest = output.open("xb")
                    try:
                        with dest:
                            shutil.copyfileobj(src, dest)
                    except BaseException:
                        output.unlink(missing_ok=True)
                        raise


def _save(output, frames, timings, overwrite, loop, check_cancel=lambda: None):
    fmt = {".gif": "GIF", ".webp": "WEBP", ".apng": "PNG", ".png": "PNG"}[output.suffix.lower()]
    opts: dict[str, int | bool] = {}
    if fmt == "GIF":
        # Pillow 11 can copy an RGBA palette into an RGB disposal frame.
        # Pre-quantize each owned frame once and preserve index 255.
        for index, image in enumerate(frames):
            check_cancel()
            frames[index] = _gif_frame(image)
        opts.update(disposal=2, optimize=False, transparency=255, background=255)
    elif fmt == "WEBP":
        opts["lossless"] = True
    # GIF omits the Netscape repetition extension for a single play.
    if loop or fmt != "GIF":
        opts["loop"] = 0 if loop else 1
    with _stage(output, overwrite) as tmp:

        def encode():
            check_cancel()
            try:
                frames[0].save(
                    tmp,
                    format=fmt,
                    save_all=True,
                    append_images=frames[1:],
                    duration=timings,
                    **opts,
                )
            except (OverflowError, struct.error) as exc:
                raise ValueError(
                    f"A frame lasts too long for {fmt}. Use a higher fps or speed"
                ) from exc

        encode()
        if fmt == "WEBP" and len(frames) > 1:
            # libwebp may crop away transparent margins on every changed
            # rectangle and omit the alpha flag. Ordinary decoders then fill
            # the canvas with opaque black. Fall back only for affected files.
            with Image.open(tmp) as check:
                lost_alpha = check.mode == "RGB" and any(
                    im.getextrema()[3][0] < 255 for im in frames
                )
            if lost_alpha:
                opts["kmax"] = 1
                encode()
                with Image.open(tmp) as check:
                    if check.mode != "RGBA":
                        raise ValueError("The WebP encoder could not preserve transparency")
        check_cancel()


async def _run(fn, *args):
    if sys.platform == "emscripten":  # No threads in the browser.
        return fn(*args)
    return await asyncio.to_thread(fn, *args)


async def _write(fn, *args):
    """A cancelled asyncio task must not let a background encoder publish later."""
    stopped = threading.Event()

    def check_cancel():
        if stopped.is_set():
            raise InterruptedError("Export cancelled")

    worker = asyncio.create_task(_run(fn, *args, check_cancel))
    try:
        await asyncio.shield(worker)
    except asyncio.CancelledError:
        stopped.set()
        try:
            await worker
        except Exception:
            pass  # Preserve the caller's cancellation after cleanup.
        raise


async def _check_target(player, output: Path, overwrite: bool) -> None:
    if output.exists():
        if not overwrite:
            raise FileExistsError(f"{output} exists. Pass overwrite=True to replace it")
        if await _run(is_source, output, Path(player.src), player._options):
            raise FileExistsError(f"{output} is a source file of this player. Choose another name")


async def save_frame(player, path, image: Image.Image, *, trim=False, overwrite=False) -> Path:
    output = Path(path).expanduser().resolve()
    if output.suffix.lower() != ".png":
        raise ValueError("Use .png for a single frame")
    await _check_target(player, output, overwrite)

    def write(check_cancel):
        frame = image
        if trim:
            frame = image.convert("RGBA") if image.mode != "RGBA" else image
            bounds = frame.getchannel("A").getbbox()
            if bounds is None:
                raise ValueError("Cannot trim an entirely transparent frame")
            frame = frame.crop(bounds)
        with _stage(output, overwrite) as tmp:
            frame.save(tmp, format="PNG")
            check_cancel()

    await _write(write)
    return output


def _number(value):
    if isinstance(value, (str, bytes)):
        raise TypeError("Start, duration, frame rate and speed are numbers")
    try:
        return float(value)
    except OverflowError:
        raise ValueError("Start, duration, frame rate or speed is too large") from None


def export_frame_durations(seconds: float, fps: float = 25, *, gif: bool = False) -> list[int]:
    """Milliseconds per sample before the encoder merges any identical frames.

    Use the output duration after applying playback speed. GIF has 10 ms
    ticks. WebP and APNG use milliseconds. Keep multi-frame samples above
    10 ms so they play at the intended rate in web browsers.
    """
    seconds, fps = _number(seconds), _number(fps)
    if not seconds > 0 or not 1 <= fps <= 120:
        raise ValueError("Invalid output duration or frame rate")
    # A tiny but valid playback speed can make the output length overflow.
    samples = seconds * min(fps, 50 if gif else 90)
    if samples >= 10000.5:
        raise ValueError("Export exceeds frame limit. Reduce duration or fps.")
    # Subtracting two playhead positions can move a half-tick tie by a
    # fraction of a nanosecond. Quantize the clip once, then split its ticks.
    unit = 10 if gif else 1
    ticks = max(1, round(round(seconds * 1000 / unit, 9)))
    count = max(1, min(round(round(samples, 9)), ticks // (2 if gif else 11)))
    ends = [round(i * ticks / count) for i in range(count + 1)]
    return [(b - a) * unit for a, b in zip(ends[:-1], ends[1:], strict=True)]


async def export_animation(
    player,
    path,
    *,
    start=0,
    duration=None,
    fps=25,
    speed=None,
    size=None,
    loop=None,
    commands=(),
    current=False,
    overwrite=False,
    max_bytes=256 * 1024 * 1024,
    on_progress=None,
) -> Path:
    """Sample a fresh timeline. Start and duration are in source seconds. Speed affects output time.

    Faster frame rates than players show are reduced: 50 for GIF and 90 for WebP and APNG.
    """
    output = Path(path).expanduser().resolve()
    if output.suffix.lower() not in (".gif", ".png", ".apng", ".webp"):
        raise ValueError("Use .webp, .gif, .png or .apng")
    if not hasattr(player, "session"):
        raise TypeError("This control is displayed by Flutter and has no offscreen frame API")
    await _check_target(player, output, overwrite)
    speed = player.speed if speed is None else speed
    speed, fps = _number(speed), _number(fps)
    start = _number(start)
    if not math.isfinite(start) or start < 0:
        raise ValueError("Start must be finite and non-negative")
    duration = None if duration is None else _number(duration)
    if not math.isfinite(speed) or not 0 < speed <= 16 or not 1 <= fps <= 120:
        raise ValueError("Invalid frame rate or playback speed")
    if current:
        changes = [c for c in player._changes() if c[0] not in ("highlight", "bones")]
        if hasattr(player, "settle_expression") and (
            player._options.get("expression") or any(c[0] == "expression" for c in changes)
        ):
            changes.append(("settle_expression",))
        if player._view_transform:
            changes.append(("view", *player._view_transform))
        commands = (*changes, *commands)
    if on_progress is not None:
        on_progress(0.0)
    session = player.session() if size is None else player.session(size=size)
    async with session as s:

        async def sample(delta, *changes):
            frame = await s.frame(delta, *changes)
            if any(kind == "error" for kind, _ in frame.events):
                raise ValueError(str(frame.events))
            return frame

        if current:
            await sample(0)  # The original pose decides the framing, as on screen.
        first = await sample(0, *commands)
        track = first.state.get("duration")
        if start and (not track or not math.isfinite(track) or start >= track):
            raise ValueError("Start must be within a seekable animation")
        seconds = duration if duration is not None else (track or 0) - start
        if not seconds or not math.isfinite(seconds) or not 0 < seconds <= 3600:
            raise ValueError("Supply duration in seconds for an unbounded animation")
        timings = export_frame_durations(seconds / speed, fps, gif=output.suffix.lower() == ".gif")
        count = len(timings)
        if len(first.pixels) * count > max_bytes:
            raise ValueError("Export exceeds frame or memory limit. Reduce duration, fps or size.")
        step = seconds / count
        if start:
            first = await sample(0, ("seek", start))
        frames = [first.image()]
        if on_progress is not None:
            on_progress(0.9 / count)
        for index in range(1, count):
            frame = await sample(step)
            frames.append(frame.image())
            if on_progress is not None:
                on_progress(0.9 * (index + 1) / count)
    repeat = first.state.get("loop", player.loop) if loop is None else bool(loop)
    await _write(_save, output, frames, timings, overwrite, repeat)
    if on_progress is not None:
        on_progress(1.0)
    return output
