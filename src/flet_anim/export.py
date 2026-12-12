"""Deterministic sampling and file output, independent of the Flet page."""

import asyncio
import math
import os
import tempfile
from pathlib import Path


def _save(output, frames, timings, overwrite, loop):
    fmt = {".gif": "GIF", ".webp": "WEBP", ".apng": "PNG", ".png": "PNG"}[output.suffix.lower()]
    opts = {"lossless": True} if fmt == "WEBP" else {"disposal": 2} if fmt == "GIF" else {}
    # GIF omits the Netscape repetition extension for a single play.
    if loop or fmt != "GIF":
        opts["loop"] = 0 if loop else 1
    output.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(prefix=".flet-anim-", dir=output.parent) as work:
        tmp = Path(work) / output.name
        frames[0].save(
            tmp,
            format=fmt,
            save_all=True,
            append_images=frames[1:],
            duration=timings,
            **opts,
        )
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


async def export_animation(
    player,
    path,
    *,
    duration=None,
    fps=25,
    speed=None,
    loop=None,
    commands=(),
    overwrite=False,
    max_bytes=256 * 1024 * 1024,
) -> Path:
    """Sample a fresh timeline. Duration is in source seconds; speed affects output time."""
    output = Path(path).expanduser().resolve()
    if output.suffix.lower() not in (".gif", ".png", ".apng", ".webp"):
        raise ValueError("Use .webp, .gif, .png or .apng")
    if not hasattr(player, "session"):
        raise TypeError("This control is displayed by Flutter and has no offscreen frame API")
    if output == Path(player.src) or (output.exists() and not overwrite):
        raise FileExistsError(output)
    speed = player.speed if speed is None else speed
    if not math.isfinite(speed) or not 0 < speed <= 16 or not 1 <= fps <= 120:
        raise ValueError("Invalid frame rate or playback speed")
    if output.suffix.lower() == ".gif" and fps > 100:
        raise ValueError("GIF frame delays are quantized to 10 ms")
    async with player.session() as s:
        first = await s.frame(0, *commands)
        if first.events and any(t == "error" for t, _ in first.events):
            raise ValueError(str(first.events))
        seconds = duration if duration is not None else first.state.get("duration")
        if not seconds or not math.isfinite(seconds) or not 0 < seconds <= 3600:
            raise ValueError("Supply duration in seconds for an unbounded animation")
        length = seconds / speed
        count = max(1, round(length * fps))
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
    await asyncio.to_thread(_save, output, frames, timings, overwrite, repeat)
    return output
