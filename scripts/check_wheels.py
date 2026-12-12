"""Exercise one wheel with no native extras, then all extras, outside the working tree."""

import os
import runpy
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    env = dict(os.environ, PIP_DISABLE_PIP_VERSION_CHECK="1", PYTHONUTF8="1")
    for key in (
        "PYTHONPATH",
        "PYTHONHOME",
        "PIXI_PROJECT_ROOT",
        "FLET_SPINE_HOME",
        "FLET_ANIM_GALLERY_CHECK",
    ):
        env.pop(key, None)
    for name in ("LIVE2D_MODEL", "SPINE_MODEL", "SPINE_ATLAS"):
        if env.get(name):
            env[name] = str(Path(env[name]).resolve())
    base = Path(tempfile.gettempdir()).resolve()
    version = tomllib.loads((ROOT / "pyproject.toml").read_text("utf8"))["project"]["version"]
    tag = (
        "any"
        if "--portable" in sys.argv
        else runpy.run_path(str(ROOT / "src/flet_anim/spine/platforms.py"))["native_tag"]()
    )
    wheel = ROOT / "dist" / f"flet_anim-{version}-py3-none-{tag}.whl"
    with tempfile.TemporaryDirectory(prefix="flet-anim-install-", dir=base) as tmp:
        work = Path(tmp).resolve()
        if work.parent != base or not work.name.startswith("flet-anim-install-"):
            raise RuntimeError("Unexpected temporary directory")
        subprocess.run([sys.executable, "-m", "venv", "env"], cwd=work, check=True, env=env)
        python = work / "env" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")

        def run(*args):
            subprocess.run([python, "-I", *args], cwd=work, env=env, check=True, timeout=360)

        def install(selection):
            options = []
            if os.getenv("FLET_ANIM_WHEELHOUSE"):
                options = ["--no-index", "--find-links", os.environ["FLET_ANIM_WHEELHOUSE"]]
            run(
                "-m",
                "pip",
                "install",
                "--quiet",
                *options,
                f"flet-anim{selection} @ {wheel.as_uri()}",
                "flet[desktop]==1.1.4",
            )

        install("")
        run(
            "-c",
            """import asyncio, sys, pathlib, flet_anim as anim
from importlib.util import find_spec
assert pathlib.Path(anim.__file__).resolve().is_relative_to(pathlib.Path(sys.prefix))
for name in ('numpy','OpenGL','live2d','glfw','rlottie_python','flet_rive','flet_lottie'):
    assert find_spec(name) is None, name
async def main():
    for name in ('aseprite','dragonbones','sheet','sequence','gif','webp','apng'):
        async with anim.Player(anim.sample(name)).session() as s:
            frame=await s.frame(.12)
            assert frame.image().getbbox() and s.pid is None
asyncio.run(main())
print("Base wheel OK without OpenGL, NumPy or platform SDKs.")""",
        )
        install("[all]")
        run("-m", "pip", "check")
        run("-m", "flet_anim", "doctor")
        if tag == "any":
            run(
                "-m",
                "flet_anim",
                "build-spine",
                "all",
                "--offline",
                "--cache",
                ROOT / ".native/cache",
            )
        else:
            run(
                "-c",
                """from flet_anim.spine.runtime import PINS,runtime_dir,LIBRARY
from flet_anim.spine._native import bind
import sys
for k in PINS:
    path=runtime_dir(k)/LIBRARY
    assert path.is_relative_to(sys.prefix) and path.is_file()
    bind(path,k)
print("All four native bridges loaded from the wheel.")""",
            )
        shutil.copytree(
            ROOT / "examples", work / "examples", ignore=shutil.ignore_patterns("__pycache__")
        )
        (work / "scripts").mkdir()
        shutil.copy2(ROOT / "scripts/desktop_smoke.py", work / "scripts/desktop_smoke.py")
        run("scripts/desktop_smoke.py")
        # The gallery uses a sibling script; only this isolated temp directory
        # is added explicitly, not a checkout or editable source.
        run(
            "-c",
            "import sys,runpy; sys.path.insert(0,'examples'); runpy.run_path('examples/gallery_check.py',run_name='__main__')",
        )
        print(f"{wheel.name} passed clean desktop installation and gallery verification.")


if __name__ == "__main__":
    main()
