"""Exercise one wheel with no native extras, then all extras, outside the working tree."""

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from release_files import MAIN_WHEEL, ROOT, runtime_wheel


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
    portable = "--portable" in sys.argv
    wheel = MAIN_WHEEL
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

        env.pop("FLET_ANIM_EXAMPLES", None)
        env["FLET_ANIM_CACHE_DIR"] = str(work / "cache")
        install("")
        run("-c", "import flet_anim as a; assert not a.examples_dir().exists()")
        run(
            "-m",
            "flet_anim",
            "examples",
            "fetch",
            "all",
            "--source",
            ROOT,
            "--dest",
            work / "examples",
        )
        env["FLET_ANIM_EXAMPLES"] = str(work / "examples")
        run(
            "-c",
            """import asyncio, sys, pathlib, flet_anim as anim
from importlib.util import find_spec
assert pathlib.Path(anim.__file__).resolve().is_relative_to(pathlib.Path(sys.prefix))
model = anim.Model.load(anim.sample())
assert len(model.bones) == 19 and set(model.animations) == {"wave","idle"}
report = model.validate(check_runtime=True)
assert report.valid and not report.ok and report.runtime.hint
for name in ('numpy','OpenGL','glfw','rlottie_python','flet_rive','flet_lottie','flet_anim_spine_runtime'):
    assert find_spec(name) is None, name
async def main():
    for name in ('aseprite','dragonbones','sheet','sequence','gif','webp','apng'):
        async with anim.Player(anim.sample(name)).session() as s:
            frame=await s.frame(.12)
            later=await s.frame(.21)
            assert frame.image().getbbox() and later.image().getbbox() and s.pid is None
            assert frame.pixels != later.pixels, name
asyncio.run(main())
print("Base wheel OK without OpenGL, NumPy or platform SDKs.")""",
        )
        install("[all]")
        run("-m", "pip", "check")
        run("-m", "flet_anim", "doctor")
        if portable:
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
            run("-m", "pip", "install", "--no-index", "--no-deps", runtime_wheel())
            run(
                "-c",
                """from flet_anim.spine.runtime import PINS,runtime_dir,LIBRARY
from flet_anim.spine._native import bind
import sys
for k in PINS:
    path=runtime_dir(k)/LIBRARY
    assert path.is_relative_to(sys.prefix) and path.is_file()
    assert bind(path,k).fs_inspect_version() == bind(path,k).fs_control_version() == 1
print("All five bridges with inspection and controls loaded from the wheel.")""",
            )
        (work / "scripts/tools").mkdir(parents=True)
        for name in ("desktop_smoke.py", "run_example.py"):
            shutil.copy2(ROOT / "scripts/tools" / name, work / "scripts/tools" / name)
        run("scripts/tools/desktop_smoke.py")
        # The gallery uses a sibling script; only this isolated temp directory
        # is added explicitly, not a checkout or editable source.
        run(
            "-c",
            "import sys,runpy; sys.path.insert(0,'examples'); runpy.run_path('examples/gallery_check.py',run_name='__main__')",
        )
        print(f"{wheel.name} passed clean desktop installation and gallery verification.")


if __name__ == "__main__":
    main()
