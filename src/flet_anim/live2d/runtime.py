"""Locate a matching bridge and Core without loading either library."""

import os
import sys
from pathlib import Path

from .._python import remedy
from ..spine.platforms import architecture
from ..spine.runtime import REINSTALL, bundled_home


def core_filename(system: str) -> str:
    return {"win32": "Live2DCubismCore.dll", "darwin": "libLive2DCubismCore.dylib"}.get(
        system, "libLive2DCubismCore.so"
    )


ABI = 1
LIBRARY = "flet_cubism" + {"win32": ".dll", "darwin": ".dylib"}.get(sys.platform, ".so")
CORE = core_filename(sys.platform)
HINT = "python -m flet_anim build-live2d"
RUNTIME_NAME = f"cubism-{sys.platform}-{architecture()}"
_BUNDLED = Path(__file__).resolve().parents[1] / "_runtimes" / RUNTIME_NAME


def runtime_home() -> Path:
    """Writable target for local builds. Never write into an installed wheel."""
    if path := os.environ.get("FLET_ANIM_LIVE2D_HOME"):
        return Path(path).expanduser().resolve()
    if root := getattr(sys, "_MEIPASS", None):
        base = bundled_home(root, "flet-anim")
    elif project := os.environ.get("PIXI_PROJECT_ROOT"):
        base = Path(project) / ".native"
    elif sys.prefix != sys.base_prefix:
        base = Path(sys.prefix) / "share" / "flet-anim"
    else:
        base = Path.home() / ".cache" / "flet-anim"
    return base / RUNTIME_NAME


def uses_bundled() -> bool:
    """Select one installation, including when it is incomplete or damaged."""
    return (
        not os.getenv("FLET_ANIM_LIVE2D_HOME")
        and not getattr(sys, "_MEIPASS", None)
        and _BUNDLED.parent.is_dir()
    )


def repair_hint(*, core: bool = False) -> str:
    if core and os.getenv("FLET_ANIM_CUBISM_CORE"):
        return "Check FLET_ANIM_CUBISM_CORE or unset it to use the installed Core."
    return remedy(REINSTALL if uses_bundled() else HINT)


def runtime_dir() -> Path:
    return _BUNDLED if uses_bundled() else runtime_home()


def bridge_library() -> Path:
    return runtime_dir() / f"abi{ABI}" / LIBRARY


def core_library(core: str | Path | None = None) -> Path | None:
    """An explicit Core, FLET_ANIM_CUBISM_CORE, or the one beside the selected bridge."""
    if value := core or os.environ.get("FLET_ANIM_CUBISM_CORE"):
        return Path(value).expanduser().resolve()
    installed = runtime_dir() / CORE
    return installed if installed.is_file() else None


def require_core(core: str | Path | None = None) -> Path:
    """The Core to load. Every path to a native call goes through here."""
    path = core_library(core)
    if path is None or not path.is_file():
        hint = f"Check the core= path ({path})." if core else repair_hint(core=True)
        raise RuntimeError(f"Live2D needs the Cubism Core library. {hint}")
    return path


def runtime_installed() -> bool:
    core = core_library()
    return bridge_library().is_file() and core is not None and core.is_file()
