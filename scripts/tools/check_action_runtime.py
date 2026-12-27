"""Check actual action selection for all supported Spine families in the installed wheel."""

import asyncio
import hashlib
import json
import multiprocessing
import os
import tempfile
from pathlib import Path

import flet_anim as anim
from flet_anim._probe_files import probe_file
from flet_anim.spine.runtime import PINS


async def exercise(family: str, escape: bool) -> None:
    with tempfile.TemporaryDirectory(prefix="actions 动作 ") as tmp:
        path = probe_file(Path(tmp), "spine", family)
        doc = json.loads(path.read_text("utf8"))
        names = ["1", "向左 · 动作", "Group[0]", "ゆっくり/右", "Été 🐾"]
        # One translated tile per animation. A wrong selection should change
        # both the state and the raster even when a name looks like a key.
        doc["animations"] = {
            name: {
                "bones": {
                    "root": {
                        "translate": [
                            {"time": 0, "x": i - 2, "y": 0},
                            {"time": 0.35, "x": i - 2, "y": 0.5},
                        ]
                    }
                }
            }
            for i, name in enumerate(names)
        }
        path.write_text(json.dumps(doc, ensure_ascii=escape), encoding="utf8")
        actions = anim.list_actions(path)
        assert list(actions.as_dict()) == names
        actor = anim.Model.load(path).player(action=3, width=128, height=128)
        seen = {}
        async with actor.session(
            timeout=float(os.getenv("FLET_ANIM_TEST_TIMEOUT", "30"))
        ) as session:
            assert session.actions.pairs() == actions.pairs()
            for step in range(200):
                k = (step * 3) % len(names)
                item = session.actions.resolve((k, names[k], actions[k])[step % 3])
                frame = await session.frame(0.05, item.command())
                assert frame.state["animation"] == names[k] and frame.image().getbbox()
                assert not any(event[0] == "error" for event in frame.events)
                digest = hashlib.sha256(frame.pixels).digest()
                assert seen.setdefault(k, digest) == digest
        assert len(set(seen.values())) == len(names)
        assert not multiprocessing.active_children()


async def main() -> None:
    for family in PINS:
        for escape in (False, True):
            await exercise(family, escape)
        print(f"Spine {family} action selection OK, 400 frames", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
