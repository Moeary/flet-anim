"""Flet scripts commonly end with a bare ft.run(main). Workers must not run them again."""

import os
import subprocess
import sys

import pytest

import flet_anim as anim

SCRIPT = """
import asyncio, sys
import flet_anim as anim

print("application started", flush=True)

async def main():
    async with anim.Spine(sys.argv[1], width=32, height=32).session() as session:
        assert (await session.frame()).image().getbbox()
    if len(sys.argv) > 2:
        assert anim.inspect_model(sys.argv[2]).bones
    print("rendered", flush=True)

asyncio.run(main())
"""


@pytest.mark.skipif(not anim.available("spine", family="4.2"), reason="Needs Spine 4.2")
def test_script_without_main_guard_runs_once(tmp_path):
    script = tmp_path / "app.py"
    script.write_text(SCRIPT, "utf-8")
    arguments = [str(anim.sample("spine"))]
    if binary := os.getenv("SPINE_MODEL"):
        arguments.append(binary)
    result = subprocess.run(
        [sys.executable, script, *arguments], capture_output=True, text=True, timeout=90
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.split("\n")[:2] == ["application started", "rendered"]


def test_other_processes_keep_their_main_module(monkeypatch):
    from multiprocessing import spawn
    from types import SimpleNamespace

    from flet_anim.core._spawn import start

    original = spawn.get_preparation_data
    seen = {}

    def fake():
        seen.update(spawn.get_preparation_data("worker"))
        raise OSError("no more processes")

    with pytest.raises(OSError, match="no more"):
        start(SimpleNamespace(start=fake))
    assert seen["name"] == "worker" and not any(key.startswith("init_main") for key in seen)
    assert spawn.get_preparation_data is original
