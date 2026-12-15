"""Package a program without a window with PyInstaller and render in it.

Renderer processes of a packaged application are copies of the application. They
must never reach its main script, which would open one window after another.
Run it with an interpreter that has PyInstaller and the installed wheels.
"""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

# The library is imported late, so that only the runtime hook can protect this script.
PROGRAM = """
import os
import sys
from pathlib import Path

folder = Path(os.environ["PACKAGING_CHECK"])
runs = folder / "runs"
with runs.open("a") as file:
    file.write(repr(sys.argv) + "\\n")
if len(runs.read_text().splitlines()) > 3:
    os._exit(9)  # Do not let a broken build start itself forever.

if __name__ == "__main__":
    import asyncio
    import json

    import flet_anim as anim

    found = asyncio.run(anim.probe("gif", "lottie", "dragonbones", "spine", timeout=60))
    (folder / "result.json").write_text(json.dumps(found))
"""


def main():
    with tempfile.TemporaryDirectory(prefix="flet-anim-packaging-") as tmp:
        work = Path(tmp).resolve()
        script = work / "player_app.py"
        script.write_text(PROGRAM, encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "FLET_SPINE_HOME")}
        env["PACKAGING_CHECK"] = str(work)
        for mode in ("--onedir", "--onefile"):
            # Windows programs usually have no console, and then no output streams.
            options = ["--windowed"] if sys.platform == "win32" else []
            # Hosted Windows machines have no OpenGL driver.
            if library := os.getenv("SOFTWARE_OPENGL"):
                options += ["--add-binary", f"{library}:."]
            subprocess.run(
                [sys.executable, "-I", "-m", "PyInstaller", "-y", "--log-level", "WARN"]
                + [mode, *options, str(script)],
                cwd=work,
                env=env,
                check=True,
                timeout=600,
            )
            program = work / "dist" / script.stem
            if mode == "--onedir":
                program = program / script.stem
            (work / "runs").unlink(missing_ok=True)
            (work / "result.json").unlink(missing_ok=True)
            if sys.platform == "win32":
                program = program.with_suffix(".exe")
            subprocess.run([program], cwd=work, env=env, check=True, timeout=300)
            starts = (work / "runs").read_text().splitlines()
            if len(starts) != 1:
                raise SystemExit(f"{mode}: the program ran {len(starts)} times: {starts}")
            found = json.loads((work / "result.json").read_text())
            failed = {k: v for k, v in found.items() if v["status"] != "rendered"}
            if failed:
                raise SystemExit(f"{mode}: {json.dumps(failed, indent=2)}")
            print(mode, "rendered", ", ".join(found), flush=True)
            # The next build uses the same name for a file instead of a folder.
            if mode == "--onedir":
                (work / "dist").rename(work / "folder")


if __name__ == "__main__":
    main()
