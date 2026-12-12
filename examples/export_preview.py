"""Export one complete loop of the bundled Spine example with a fixed clock."""

import asyncio
from pathlib import Path

from flet_anim import Spine

ROOT = Path(__file__).resolve().parents[1]


async def main():
    model = Spine(
        ROOT / "examples/lumi/lumi.json", animation="idle", fit=0.72, width=320, height=320
    )
    async with model.session() as renderer:
        duration = renderer.info["animations"]["idle"]
        count = round(25 * duration)
        images = []
        for i in range(count):
            frame = await renderer.frame(0 if not i else duration / count)
            images.append(frame.image())
    out = ROOT / "dist/lumi.webp"
    out.parent.mkdir(exist_ok=True)
    images[0].save(out, save_all=True, append_images=images[1:], loop=0, quality=92, duration=40)
    print(out)


if __name__ == "__main__":
    asyncio.run(main())
