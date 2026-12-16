"""Location of the local Live2D runtime. Never loads it in the application."""

import os
import platform
import sys
from pathlib import Path

from .._python import remedy
from ..spine.platforms import architecture
from ..spine.runtime import bundled_home
from . import license

ABI = 1
LIBRARY = "flet_cubism" + {"win32": ".dll", "darwin": ".dylib"}.get(sys.platform, ".so")
CORE = {"win32": "Live2DCubismCore.dll", "darwin": "libLive2DCubismCore.dylib"}.get(
    sys.platform, "libLive2DCubismCore.so"
)
HINT = "python -m flet_anim build-live2d"


def runtime_home() -> Path:
    """The runtime is external to the pure Python wheel."""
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
    return base / f"cubism-{sys.platform}-{architecture(platform.machine())}"


def bridge_library() -> Path:
    return runtime_home() / f"abi{ABI}" / LIBRARY


def core_library(core: str | Path | None = None) -> Path | None:
    """An explicit Core, FLET_ANIM_CUBISM_CORE, or the one copied by build-live2d."""
    if value := core or os.environ.get("FLET_ANIM_CUBISM_CORE"):
        return Path(value).expanduser().resolve()
    installed = runtime_home() / CORE
    return installed if installed.is_file() else None


def require_core(core: str | Path | None = None) -> Path:
    """The Core to load. Every path to a native call goes through here."""
    license.require()
    path = core_library(core)
    if path is None:
        raise RuntimeError(f"Live2D needs the Cubism Core library. {remedy(f'Run {HINT}')}")
    return path


def runtime_installed() -> bool:
    return bridge_library().is_file() and core_library() is not None
