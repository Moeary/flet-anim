"""Test a freshly built or extracted Studio without borrowing developer libraries."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    exe = (
        Path(sys.argv[1]).resolve()
        if len(sys.argv) > 1
        else ROOT / "build/desktop/build/windows/flet_anim_studio.exe"
    )
    if not exe.is_file():
        raise FileNotFoundError(exe)
    with tempfile.TemporaryDirectory(prefix="fletanim-exe-") as tmp:
        home = Path(tmp).resolve()
        if home.parent != Path(tempfile.gettempdir()).resolve():
            raise RuntimeError("Invalid test path")
        env = {
            k: v
            for k, v in os.environ.items()
            if not k.startswith(("PYTHON", "PIXI_", "CONDA_", "FLET_"))
        }
        env["PATH"] = os.pathsep.join(
            [os.environ["SystemRoot"] + "\\System32", os.environ["SystemRoot"]]
        )
        env.update(FLET_HIDE_WINDOW_ON_START="true", LOCALAPPDATA=str(home), APPDATA=str(home))
        startup = subprocess.STARTUPINFO()
        startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startup.wShowWindow = subprocess.SW_HIDE
        for mode in ("FLET_ANIM_SMOKE", "FLET_ANIM_GALLERY_CHECK"):
            report = home / (mode + ".txt")
            subprocess.run(
                [exe],
                cwd=home,
                env=dict(env, **{mode: str(report)}),
                startupinfo=startup,
                check=True,
                timeout=135,
            )
            if not report.is_file():
                raise RuntimeError(f"No completion report for {mode}")
            result = report.read_text(encoding="utf-8")
            print(mode, result, flush=True)
            if mode == "FLET_ANIM_SMOKE":
                if result != "PASS":
                    raise RuntimeError("Desktop mount test failed")
            else:
                values = json.loads(result)
                expected = (
                    12 + int(bool(env.get("LIVE2D_MODEL"))) + int(bool(env.get("SPINE_MODEL")))
                )
                if "error" in values or len(values) != expected or min(values.values()) < 100:
                    raise RuntimeError("Gallery animation verification failed")


if __name__ == "__main__":
    main()
