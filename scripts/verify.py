"""Benchmark the complete worker roundtrip separately from Flet client display."""

import argparse
import asyncio
import json
import os
import statistics
import time
from pathlib import Path

from flet_anim import Live2D, Spine

SAMPLE = Path(__file__).resolve().parents[1] / "examples" / "lumi" / "lumi.json"


async def benchmark(control, n):
    async with control.session() as session:
        first = await session.frame(0)
        if first.image().getbbox() is None:
            raise RuntimeError(f"{type(control).__name__} returned an empty first pose")
        for _ in range(6):
            await session.frame(1 / 60)
        latencies = []
        for _ in range(n):
            start = time.perf_counter()
            await session.frame(1 / 60)
            latencies.append((time.perf_counter() - start) * 1000)
        return {
            "renderer": type(control).__name__,
            "version": session.info["version"],
            "size": [session.width, session.height],
            "frames": n,
            "median_ms": round(statistics.median(latencies), 2),
            "p95_ms": round(sorted(latencies)[int(0.95 * (n - 1))], 2),
        }


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live2d", type=Path, default=os.getenv("LIVE2D_MODEL"))
    parser.add_argument("--spine", type=Path, default=os.getenv("SPINE_MODEL") or SAMPLE)
    parser.add_argument("--atlas", type=Path, default=os.getenv("SPINE_ATLAS"))
    parser.add_argument("--size", type=int, default=512)
    parser.add_argument("--frames", type=int, default=120)
    args = parser.parse_args()
    if args.frames < 1:
        parser.error("frames must be positive")
    size = {"width": args.size, "height": args.size}
    controls = [Spine(args.spine, atlas=args.atlas, **size)]
    if args.live2d:
        controls.append(Live2D(args.live2d, **size))
    for control in controls:
        print(json.dumps(await benchmark(control, args.frames)), flush=True)


if __name__ == "__main__":
    asyncio.run(main())
