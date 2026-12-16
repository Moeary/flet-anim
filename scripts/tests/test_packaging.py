"""Packaged applications start their renderer processes as copies of themselves."""

import ast
import subprocess
import sys
from importlib.metadata import entry_points
from pathlib import Path

import pytest

import flet_anim
from flet_anim._pyinstaller import get_hook_dirs
from flet_anim.live2d import runtime as live2d
from flet_anim.spine import runtime as spine

HOOKS = Path(flet_anim.__file__).parent / "_pyinstaller"


def test_pyinstaller_finds_the_hooks():
    (entry,) = [e for e in entry_points(group="pyinstaller40") if "flet_anim" in e.value]
    assert entry.name == "hook-dirs" and entry.load()() == get_hook_dirs() == [str(HOOKS)]
    names = ast.literal_eval((HOOKS / "rthooks.dat").read_text())
    assert all((HOOKS / "rthooks" / name).is_file() for name in names["flet_anim"])


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no resource tracker")
def test_helper_processes_do_not_reach_the_application(tmp_path):
    script = tmp_path / "app.py"
    hook = HOOKS / "rthooks" / "rthook_flet_anim.py"
    script.write_text(f"import runpy\nrunpy.run_path({str(hook)!r})\nprint('application')\n")
    flags = ["-B", "-S", "-I", "-c"]
    for args, reached in (
        ([], True),
        (["-c", "print(1)"], True),
        ([*flags, "from multiprocessing.resource_tracker import main;main(0)"], False),
    ):
        run = subprocess.run(
            [sys.executable, script, *args],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert run.returncode == 0, run.stderr
        assert ("application" in run.stdout) is reached


def test_packaged_runtimes_are_found_next_to_the_application(monkeypatch, tmp_path):
    for name in ("FLET_SPINE_HOME", "FLET_ANIM_LIVE2D_HOME", "PIXI_PROJECT_ROOT"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    assert spine.runtime_home() == tmp_path / "share" / "flet-spine"
    assert live2d.runtime_home().parent == tmp_path / "share" / "flet-anim"


@pytest.mark.parametrize(
    ("name", "frozen", "python"),
    [
        ("python", False, True),
        ("python3.14t", False, True),
        ("pythonw.exe", False, True),
        ("PythonPlayer.exe", False, False),
        ("python-pet", False, False),
        ("player", False, False),
        ("python", True, False),
    ],
)
def test_live2d_setup_never_starts_the_application(monkeypatch, name, frozen, python):
    from flet_anim import _python
    from flet_anim.live2d import license
    from flet_anim.spine import _native

    monkeypatch.setattr(sys, "executable", f"/somewhere/{name}")
    monkeypatch.setattr(sys, "frozen", frozen, raising=False)
    assert _python.has_python() is python
    # People who use the application cannot run commands.
    assert ("build-live2d" in license.hint()) is python and "setup_live2d" in license.hint()
    with pytest.raises(FileNotFoundError) as missing:
        _native.bind(Path("missing"), "4.2")
    assert ("build-spine" in str(missing.value)) is python
    assert ("packaging.md" in str(missing.value)) is not python


@pytest.mark.parametrize("packaged", [False, True])
async def test_pet_names_the_missing_desktop_client(monkeypatch, packaged):
    from flet_anim import PetSettings, _python
    from flet_anim.pet._flet import FletWindow

    monkeypatch.setenv("DISPLAY", ":0")
    monkeypatch.setitem(sys.modules, "flet_desktop", None)
    monkeypatch.setattr(_python, "has_python", lambda: not packaged)
    with pytest.raises(RuntimeError, match=r"flet\[desktop\]") as error:
        await FletWindow((8, 8), lambda *_: None).open(PetSettings())
    assert ("dependencies of the application" in str(error.value)) is packaged
