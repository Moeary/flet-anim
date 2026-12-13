"""Measure worker round trips. Client compositing is tested by check_studio.py."""

import argparse
import asyncio
import json
import math
import multiprocessing as mp
import os
import statistics
import time
from contextlib import AsyncExitStack
from pathlib import Path

from flet_anim import Live2D, Spine, sample


async def benchmark(controls, n, pace=0):
    """Time the full set of frames, with at most one in flight for each worker."""
    async with AsyncExitStack() as stack:
        sessions = [await stack.enter_async_context(c.session()) for c in controls]
        workers = {s.pid for s in sessions}
        if len(workers) != len(sessions) or None in workers:
            raise RuntimeError("Expected a distinct process per model")
        names = [type(c).__name__ for c in controls]
        delta = 1 / (pace or 60)

        async def draw(step):
            if len(sessions) == 1:
                return [await sessions[0].frame(step)]
            return await asyncio.gather(*(s.frame(step) for s in sessions))

        def verify(frames):
            for name, frame in zip(names, frames, strict=True):
                if not frame.image().getbbox():
                    raise RuntimeError(f"{name} returned an empty pose")

        verify(await draw(0))
        for _ in range(6):
            await draw(delta)
        latencies = []
        started = time.perf_counter()
        for i in range(n):
            before = time.perf_counter()
            frames = await draw(delta)
            latencies.append((time.perf_counter() - before) * 1000)
            if (i + 1) % 300 == 0 or i == n - 1:
                verify(frames)
            if pace:
                await asyncio.sleep(max(0, started + (i + 1) / pace - time.perf_counter()))
        elapsed = time.perf_counter() - started
        latencies.sort()
        versions = [s.info["version"] for s in sessions]
        result = {
            "renderer": "+".join(names),
            "version": versions if len(versions) > 1 else versions[0],
            "size": [sessions[0].width, sessions[0].height],
            "frames": n,
            "elapsed_s": round(elapsed, 3),
            "median_ms": round(statistics.median(latencies), 3),
            "p95_ms": round(latencies[int(0.95 * (n - 1))], 3),
            "p99_ms": round(latencies[int(0.99 * (n - 1))], 3),
            "max_ms": round(latencies[-1], 3),
            "pace_hz": pace or None,
            "over_budget": sum(ms > 1000 / pace for ms in latencies) if pace else None,
        }
    result["workers_remaining"] = sum(p.pid in workers for p in mp.active_children())
    if result["workers_remaining"]:
        raise RuntimeError("Worker still alive after session close")
    return result


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live2d", type=Path, default=os.getenv("LIVE2D_MODEL"))
    parser.add_argument("--spine", type=Path, default=os.getenv("SPINE_MODEL") or sample("spine"))
    parser.add_argument("--atlas", type=Path, default=os.getenv("SPINE_ATLAS"))
    parser.add_argument("--size", type=int, default=512)
    parser.add_argument("--frames", type=int, default=120)
    parser.add_argument("--parallel", action="store_true", help="Time all models together")
    parser.add_argument("--pace", type=float, default=0, help="Target Hz. Zero runs unthrottled.")
    args = parser.parse_args()
    if args.frames < 1 or not math.isfinite(args.pace) or (args.pace and not 1 <= args.pace <= 120):
        parser.error("Use positive frames and a pace of 0 or 1 to 120 Hz")
    size = {"width": args.size, "height": args.size}
    controls = [Spine(args.spine, atlas=args.atlas, **size)]
    if args.live2d:
        controls.append(Live2D(args.live2d, **size))
    groups = [controls] if args.parallel else [[c] for c in controls]
    for group in groups:
        print(json.dumps(await benchmark(group, args.frames, args.pace)), flush=True)


if __name__ == "__main__":
    asyncio.run(main())
