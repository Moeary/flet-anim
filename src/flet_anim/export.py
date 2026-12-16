"""Deterministic sampling and file output, independent of the Flet page."""

import asyncio
import math
import os
import struct
import sys
import tempfile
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


def _save(output, frames, timings, overwrite, loop):
    fmt = {".gif": "GIF", ".webp": "WEBP", ".apng": "PNG", ".png": "PNG"}[output.suffix.lower()]
    opts: dict[str, int | bool] = {}
    if fmt == "GIF":
        # Pillow 11 can copy an RGBA palette into an RGB disposal frame.
        # Pre-quantize each owned frame once and preserve index 255.
        for index, image in enumerate(frames):
            frames[index] = _gif_frame(image)
        opts.update(disposal=2, optimize=False, transparency=255, background=255)
    elif fmt == "WEBP":
        opts["lossless"] = True
    # GIF omits the Netscape repetition extension for a single play.
    if loop or fmt != "GIF":
        opts["loop"] = 0 if loop else 1
    output.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(prefix=".flet-anim-", dir=output.parent) as work:
        tmp = Path(work) / output.name

        def encode():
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
        if overwrite:
            os.replace(tmp, output)
        else:
            # Atomic create-if-absent. Hard links may not be available on removable media.
            try:
                os.link(tmp, output)
            except FileExistsError:
                raise
            except OSError:
                import shutil

                with tmp.open("rb") as src, output.open("xb") as dest:
                    shutil.copyfileobj(src, dest)


async def _run(fn, *args):
    if sys.platform == "emscripten":  # No threads in the browser.
        return fn(*args)
    return await asyncio.to_thread(fn, *args)


def _number(value):
    if isinstance(value, (str, bytes)):
        raise TypeError("Duration, frame rate and speed are numbers")
    try:
        return float(value)
    except OverflowError:
        raise ValueError("Duration, frame rate or speed is too large") from None


async def export_animation(
    player,
    path,
    *,
    duration=None,
    fps=25,
    speed=None,
    loop=None,
    commands=(),
    current=False,
    overwrite=False,
    max_bytes=256 * 1024 * 1024,
) -> Path:
    """Sample a fresh timeline. Duration is in source seconds; speed affects output time.

    Faster frame rates than players show are reduced: 50 for GIF and 90 for WebP and APNG.
    """
    output = Path(path).expanduser().resolve()
    if output.suffix.lower() not in (".gif", ".png", ".apng", ".webp"):
        raise ValueError("Use .webp, .gif, .png or .apng")
    if not hasattr(player, "session"):
        raise TypeError("This control is displayed by Flutter and has no offscreen frame API")
    if output.exists():
        if not overwrite:
            raise FileExistsError(f"{output} exists. Pass overwrite=True to replace it")
        if await _run(is_source, output, Path(player.src), player._options):
            raise FileExistsError(f"{output} is a source file of this player. Choose another name")
    speed = player.speed if speed is None else speed
    speed, fps = _number(speed), _number(fps)
    duration = None if duration is None else _number(duration)
    if not math.isfinite(speed) or not 0 < speed <= 16 or not 1 <= fps <= 120:
        raise ValueError("Invalid frame rate or playback speed")
    if current:
        changes = [c for c in player._changes() if c[0] not in ("highlight", "bones")]
        if player._view_transform:
            changes.append(("view", *player._view_transform))
        commands = (*changes, *commands)
    async with player.session() as s:
        if current:
            await s.frame(0)  # The original pose decides the framing, as on screen.
        first = await s.frame(0, *commands)
        if first.events and any(t == "error" for t, _ in first.events):
            raise ValueError(str(first.events))
        seconds = duration if duration is not None else first.state.get("duration")
        if not seconds or not math.isfinite(seconds) or not 0 < seconds <= 3600:
            raise ValueError("Supply duration in seconds for an unbounded animation")
        length = seconds / speed
        if not math.isfinite(length * fps) or length * fps >= 10000.5:
            raise ValueError("Export exceeds frame or memory limit. Reduce duration, fps or size.")
        # Browsers show frames of 10 ms or less for 100 ms. GIF counts in steps of 10 ms.
        shortest = 0.02 if output.suffix.lower() == ".gif" else 0.011
        count = max(1, min(round(length * fps), int(length / shortest + 1e-9)))
        if count > 10000 or len(first.pixels) * count > max_bytes:
            raise ValueError("Export exceeds frame or memory limit. Reduce duration, fps or size.")
        step = seconds / count
        frames = [first.image()]
        for _ in range(1, count):
            frame = await s.frame(step)
            frames.append(frame.image())
    unit = 10 if output.suffix.lower() == ".gif" else 1
    ends = [round(i * length * 1000 / count / unit) * unit for i in range(count + 1)]
    timings = [max(unit, b - a) for a, b in zip(ends[:-1], ends[1:], strict=True)]
    repeat = first.state.get("loop", player.loop) if loop is None else bool(loop)
    await _run(_save, output, frames, timings, overwrite, repeat)
    return output
