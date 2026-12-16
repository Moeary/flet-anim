"""Applications end without closing every player. Nothing may stay behind."""

import gc
import json
import subprocess
import sys
import time
from multiprocessing.shared_memory import SharedMemory

import pytest

import flet_anim as anim

pytest.importorskip("rlottie_python")

SHAPES = {
    "v": "5.5.2",
    "fr": 30,
    "ip": 0,
    "op": 30,
    "w": 32,
    "h": 32,
    "layers": [
        {"ty": 1, "ip": 0, "op": 30, "st": 0, "sw": 32, "sh": 32, "sc": "#ff0000", "ks": {}}
    ],
}
APP = """
import asyncio, os, sys
import flet_anim as anim
async def main():
    session = await anim.Lottie(sys.argv[1], width=32, height=32).session().__aenter__()
    await session.frame(0)
    print(session._pixels.name, flush=True)
    if sys.argv[2] == "error":
        raise ValueError("app")
if __name__ == "__main__":
    asyncio.run(main())
"""


def wait_until_freed(name):
    # Windows frees a mapping when the renderer, which ends on its own, let go as well.
    for _ in range(100):
        try:
            SharedMemory(name=name).close()
        except FileNotFoundError:
            return
        time.sleep(0.05)
    pytest.fail(f"{name} was not freed")


@pytest.fixture
def source(tmp_path):
    path = tmp_path / "a.json"
    path.write_text(json.dumps(SHAPES))
    return path


@pytest.mark.parametrize("ending", ["return", "error"])
def test_exit_with_an_open_session_is_quiet(tmp_path, source, ending):
    app = tmp_path / "app.py"
    app.write_text(APP)
    run = subprocess.run(
        [sys.executable, app, source, ending], capture_output=True, text=True, timeout=60
    )
    assert run.returncode == (ending == "error") and "leaked" not in run.stderr, run.stderr
    wait_until_freed(run.stdout.strip())


async def test_dropped_session_frees_its_memory(source):
    session = await anim.Lottie(source, width=32, height=32).session().__aenter__()
    await session.frame(0)
    name = session._pixels.name
    del session
    gc.collect()
    wait_until_freed(name)
