"""Install one platform wheel by name in a fresh venv, then render with no setup."""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import venv
from pathlib import Path
from urllib.parse import unquote, urlsplit

from build_desktop import OUTPUT, install_notes
from packaging.tags import sys_tags
from release_files import MAIN_WHEEL, ROOT, VERSION

from flet_anim.spine.runtime import PINS


def compatible_wheel(directory: Path) -> Path:
    """Choose the expected artifact without relying on a local SDK or build cache."""
    for tag in sys_tags():
        if tag.interpreter == "py3" and tag.abi == "none" and tag.platform != "any":
            wheel = directory / f"flet_anim-{VERSION}-{tag}.whl"
            if wheel.is_file():
                return wheel.resolve()
    raise ValueError(f"No compatible flet-anim {VERSION} platform wheel in {directory}")


def check(work: Path, wheel: Path, *, window: bool = False) -> None:
    env = dict(os.environ, PIP_DISABLE_PIP_VERSION_CHECK="1", PIP_NO_INPUT="1")
    for name in (
        "PIXI_PROJECT_ROOT",
        "PYTHONPATH",
        "PYTHONHOME",
        "FLET_ANIM_LIVE2D_HOME",
        "FLET_ANIM_CUBISM_CORE",
        "CUBISM_SDK",
        "FLET_SPINE_HOME",
        "FLET_ANIM_EXAMPLES",
        "FLET_DESKTOP_FLAVOR",
        "FLET_VIEW_PATH",
    ):
        env.pop(name, None)
    env["FLET_ANIM_CONFIG_DIR"] = str(work / "config")
    env["FLET_ANIM_CACHE_DIR"] = str(work / "cache")
    venv.EnvBuilder(with_pip=True).create(work / "env")
    python = work / "env" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")

    def run(*args):
        result = subprocess.run(
            [python, "-I", "-X", "utf8", *args],
            cwd=work,
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            encoding="utf8",
            timeout=300,
        )
        if result.returncode:
            raise RuntimeError(f"{args!r}\n{result.stdout}\n{result.stderr}")
        return result.stdout

    def cli(*args):
        return json.loads(run("-m", "flet_anim", *args))

    options = []
    if wheelhouse := env.get("FLET_ANIM_WHEELHOUSE"):
        options += ["--no-index", "--find-links", str(Path(wheelhouse).resolve())]
    # Cache dependencies first so a newer public release cannot win over the
    # candidates under test. The actual install only names the project.
    candidates = work / "candidates"
    run("-m", "pip", "download", "-q", *options, "--only-binary=:all:", "-d", candidates, wheel)
    for other in wheel.parent.glob(f"flet_anim-{VERSION}-py3-none-*.whl"):
        if other.name != wheel.name:
            shutil.copyfile(other, candidates / other.name)
    if MAIN_WHEEL.is_file():
        shutil.copyfile(MAIN_WHEEL, candidates / MAIN_WHEEL.name)
    env.update(PIP_FIND_LINKS=candidates.as_uri(), PIP_NO_INDEX="1")
    report_file = work / "install.json"
    run("-m", "pip", "install", "-q", "--report", report_file, "flet-anim")
    installs = json.loads(report_file.read_text("utf8"))["install"]
    (entry,) = (item for item in installs if item["metadata"]["name"] == "flet-anim")
    selected = Path(unquote(urlsplit(entry["download_info"]["url"]).path)).name
    assert selected == wheel.name, (selected, wheel.name)
    print(f"pip install flet-anim selected {selected}", flush=True)
    run("-m", "pip", "check")
    run(
        "-c",
        """
import asyncio, sys, pathlib, flet_anim as anim
from importlib.util import find_spec
from flet_anim.samples import SAMPLES
assert find_spec("flet_desktop") and find_spec("flet_anim_spine_runtime") is None
assert not set(sys.modules).intersection({"OpenGL.GL", "numpy", "glfw"})
assert asyncio.run(anim.setup_live2d(None))
status = anim.example_status()["components"]
for key in SAMPLES:
    assert anim.sample(key).is_relative_to(pathlib.Path(anim.__file__).parent / "_samples")
    assert status[key]["ready"] and status[key]["bundled"]
""",
    )
    report = cli("doctor", "--strict")
    assert report["desktop_wheel"]
    assert report["wheel_tag"] == wheel.stem.removeprefix(f"flet_anim-{VERSION}-")
    assert report["probes"]["live2d"]["status"] == "initialized"
    assert report["probes"]["spine"]["status"] == "rendered"
    assert set(report["spine"]) == set(PINS)
    paths = [Path(lib) for lib in (*report["spine"].values(), *report["live2d"].values())]
    for path in paths:
        assert path.resolve(strict=True).is_relative_to(work / "env") and "_runtimes" in path.parts
    assert cli("validate", "--sample", "spine", "--runtime", "--render")["ok"]
    terms = run("-m", "flet_anim", "licenses")
    notes = install_notes(wheel)
    assert "python -m pip install flet-anim" in notes
    assert f"python -m pip install ./{wheel.name}" in notes
    for name in (
        "spine-editor-license",
        "spine-runtimes-license",
        "live2d-open-software-license-agreement",
        "live2d-proprietary-software-license-agreement",
    ):
        assert name in terms and name in notes
    if model := os.getenv("LIVE2D_MODEL"):
        assert cli("validate", Path(model).resolve(), "--runtime", "--render")["ok"]
    if model := os.getenv("SPINE_MODEL"):
        assert cli("validate", Path(model).resolve(), "--runtime", "--render")["ok"]
    print(run(ROOT / "scripts/tools/check_action_runtime.py").strip(), flush=True)
    # Only disturb this disposable venv. A broken desktop install must never try to
    # repair itself by fetching an SDK or silently taking a library from a cache.
    core = Path(report["live2d"]["core"])
    backup = core.rename(work / core.name)
    try:
        checks = cli("doctor", "--backend", "live2d", "--backend", "spine")["checks"]
        assert checks["live2d"]["status"] == "missing"
        assert "force-reinstall" in checks["live2d"]["hint"]
        assert checks["spine"]["status"] == "ready"
        run(
            "-c",
            """
import asyncio, flet_anim as anim
try:
    asyncio.run(anim.setup_live2d(None))
except RuntimeError as exc:
    assert "force-reinstall" in str(exc)
else:
    raise AssertionError("Missing Core accepted")
""",
        )
    finally:
        backup.rename(core)
    assert not (work / "config").exists() and not (work / "cache").exists()
    if window:
        # Flet also searches the script's ancestors for pyproject.toml. Keep
        # the repository's full-client preference out of this consumer test.
        for name in ("desktop_smoke.py", "run_example.py"):
            shutil.copyfile(ROOT / "scripts/tools" / name, work / name)
        print(run(work / "desktop_smoke.py").strip(), flush=True)
        desktop = run(
            "-m",
            "flet_anim",
            "play",
            "--desktop",
            "--sample",
            "spine",
            "--tap-action",
            "1",
            "--seconds",
            "1",
        )
        assert ", desktop)" in desktop, desktop
        print(desktop.strip(), flush=True)
        if sys.platform == "darwin":
            wallpaper = run(
                "-m", "flet_anim", "play", "--wallpaper", "--sample", "spine", "--seconds", "1"
            )
            assert "Wallpaper ready (appkit-wallpaper)" in wallpaper, wallpaper
            print(wallpaper.strip(), flush=True)
    # Exercise a real same-version upgrade. When both local artifacts are
    # available, a name-based install must select the platform wheel.
    reinstall = ["-m", "pip", "install", "-q", "--force-reinstall", "--no-index", "--no-deps"]
    portable = candidates / MAIN_WHEEL.name
    if portable.is_file():
        run(*reinstall, portable)
        assert not any(path.exists() for path in paths)
    run(*reinstall, "flet-anim")
    assert cli("doctor")["desktop_wheel"] and all(path.is_file() for path in paths)
    assert cli("validate", "--sample", "spine", "--runtime", "--render")["ok"]
    run("-m", "pip", "uninstall", "-y", "flet-anim")
    assert not any(path.exists() for path in paths)
    run("-m", "pip", "check")
    print(f"{wheel.name} passed clean installation, rendering and removal.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=OUTPUT)
    parser.add_argument("--window", action="store_true", help="Also exercise a Flet window.")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="flet-anim-desktop-") as folder:
        check(Path(folder).resolve(), compatible_wheel(args.directory), window=args.window)
