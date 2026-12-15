"""Build an application with `flet build` and play models in its window.

It needs the wheels in dist and the desktop toolchain of Flutter. The check opens
a window. Use --build-only to leave that out.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from release_files import MAIN_WHEEL, runtime_wheel

NAME = "player_app"
PROGRAM = """
import asyncio
import json
import os
import traceback
from pathlib import Path

import flet as ft

import flet_anim as anim
from flet_anim._probe_files import probe_file

folder = Path(os.environ["PACKAGING_CHECK"])
runs = folder / "runs"
with runs.open("a") as file:
    file.write("run\\n")
if len(runs.read_text().splitlines()) > 3:
    os._exit(9)  # Do not let a broken build start itself forever.


async def check(page):
    found = await anim.probe("gif", "lottie", "dragonbones", "spine", timeout=60)
    failed = {k: v for k, v in found.items() if v["status"] != "rendered"}
    if failed:
        raise RuntimeError(json.dumps(failed, indent=2))
    errors = []
    players = []
    for kind in ("spine", "gif"):
        source = folder / kind
        source.mkdir()
        players.append(
            anim.Player(
                probe_file(source, kind, "4.2"),
                width=160,
                height=160,
                on_error=lambda event: errors.append(str(event.data)),
            )
        )
    page.add(ft.Row(players))
    for _ in range(5):
        for player in players:
            # Returns once the window confirmed the picture.
            frame = await player.flush(timeout=60)
            if not any(frame.pixels):
                raise RuntimeError(f"{player.src} is empty")
    # The pet opens another Flet window, whose client the application downloads.
    pet = await anim.summon(players[0], timeout=120)
    await pet.close()
    if pet.close_error or errors:
        raise RuntimeError("; ".join([*errors, str(pet.close_error)]))


async def main(page: ft.Page):
    try:
        await asyncio.wait_for(check(page), 240)
        result = "played"
    except BaseException:
        result = traceback.format_exc()
    (folder / "result").write_text(result, encoding="utf-8")
    os._exit(0)


if __name__ == "__main__":
    ft.run(main)
"""


def build(work: Path) -> Path:
    project = work / NAME
    project.mkdir()
    (project / "main.py").write_text(PROGRAM, encoding="utf-8")
    wheels = {"flet-anim[spine,lottie]": MAIN_WHEEL, "flet-anim-spine-runtime": runtime_wheel()}
    needed = [
        "flet[desktop]==1.1.4",
        *(f"{name} @ {path.as_uri()}" for name, path in wheels.items()),
    ]
    (project / "pyproject.toml").write_text(
        f'[project]\nname = "{NAME}"\nversion = "1.0.0"\nrequires-python = ">=3.11"\n'
        f"dependencies = {json.dumps(needed)}\n",
        encoding="utf-8",
    )
    target = {"win32": "windows", "darwin": "macos"}.get(sys.platform, "linux")
    # The runtime wheel holds one architecture. macOS would build two.
    arch = ["--arch", "arm64"] if target == "macos" else []
    flet = [sys.executable, "-c", "from flet.cli import main; main()"]
    subprocess.run(
        [*flet, "build", target, *arch, "--yes", "--skip-flutter-doctor", "-v"],
        cwd=project,
        env=dict(os.environ, FLET_CLI_NO_RICH_OUTPUT="1"),
        check=True,
        timeout=1800,
    )
    output = project / "build" / target
    if target == "macos":
        return output / f"{NAME}.app" / "Contents" / "MacOS" / NAME
    return output / (NAME + ".exe" if target == "windows" else NAME)


def main():
    with tempfile.TemporaryDirectory(prefix="flet-anim-build-") as tmp:
        work = Path(tmp).resolve()
        program = build(work)
        if not program.is_file():
            raise SystemExit(f"Missing {program}: {sorted(program.parent.iterdir())}")
        print("Built", program.name, flush=True)
        if "--build-only" in sys.argv:
            return
        # Hosted Windows machines have no OpenGL driver.
        if library := os.getenv("SOFTWARE_OPENGL"):
            shutil.copy2(library, program.parent)
        env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTHON", "FLET_"))}
        subprocess.run(
            [program], cwd=work, env=dict(env, PACKAGING_CHECK=str(work)), check=True, timeout=400
        )
        result = (work / "result").read_text(encoding="utf-8")
        starts = len((work / "runs").read_text().splitlines())
        if result != "played" or starts != 1:
            raise SystemExit(f"The application ran {starts} times.\n{result}")
        print("Played Spine and GIF, and showed a pet, in the built application")


if __name__ == "__main__":
    main()
