"""Render an indexed animation to a local image without opening a Flet page."""

import argparse
import asyncio
from pathlib import Path

import flet_anim as anim


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path, nargs="?")
    parser.add_argument("--atlas", type=Path)
    parser.add_argument("--index", type=int)
    parser.add_argument("--start", type=float, default=0, help="Start in animation seconds")
    parser.add_argument("--fps", type=float, default=25)
    parser.add_argument("--speed", type=float, default=1)
    parser.add_argument(
        "--size", nargs=2, type=int, metavar=("WIDTH", "HEIGHT"), default=(320, 320)
    )
    parser.add_argument("--seconds", type=float, default=3.2)
    parser.add_argument("--output", type=Path, default=Path("preview.webp"))
    args = parser.parse_args()
    source = args.model or anim.sample(root=Path(__file__).parent)
    model = await asyncio.to_thread(anim.Model.load, source, atlas=args.atlas)
    table = await asyncio.to_thread(anim.list_actions, model)
    choice = args.index if args.index is not None else (0 if table else None)
    if choice is not None and not 0 <= choice < len(table):
        parser.error(f"No action {choice}. Available keys: {table.as_dict()}")
    if any(not 1 <= value <= 4096 for value in args.size):
        parser.error("Both sides must be between 1 and 4096 pixels")
    player = model.player(action=choice, loop=True, width=args.size[0], height=args.size[1])
    print(
        await player.export(
            args.output, start=args.start, duration=args.seconds, fps=args.fps, speed=args.speed
        )
    )


if __name__ == "__main__":
    asyncio.run(main())
