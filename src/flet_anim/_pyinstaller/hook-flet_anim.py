"""Collect what the renderer processes import by name, and the native Spine runtimes."""

import sys

from PyInstaller.utils.hooks import (
    collect_data_files,
    collect_dynamic_libs,
    collect_submodules,
    is_module_satisfies,
    logger,
)

from flet_anim.live2d.runtime import runtime_installed
from flet_anim.spine.runtime import PINS, bundled_home, runtime_dir, uses_bundled

hiddenimports = collect_submodules("flet_anim", filter=lambda name: "_pyinstaller" not in name)
datas = collect_data_files(
    "flet_anim", excludes=["_pyinstaller/*", "_runtimes/**", "_samples/**"]
) + collect_data_files("flet")
binaries = []

if uses_bundled():
    # Preserve the notices for the cross-compiled Spine libraries without
    # collecting the SDK, the Live2D runtime or the wheel's sample directory.
    datas += collect_data_files("flet_anim", includes=["_runtimes/licenses/LICENSE.*"])

if is_module_satisfies("rlottie-python"):
    hiddenimports.append("rlottie_python")
    binaries += collect_dynamic_libs("rlottie_python")

# macOS renders without glfw, which loads its library from its own folder elsewhere.
if sys.platform != "darwin" and is_module_satisfies("glfw"):
    binaries += collect_dynamic_libs("glfw")

# The wallpaper presenter imports Cocoa lazily, only on the AppKit thread.
if sys.platform == "darwin" and is_module_satisfies("pyobjc-framework-Cocoa"):
    hiddenimports += ["AppKit", "Foundation", "objc"]

for family in PINS:
    folder = runtime_dir(family)
    target = bundled_home("", "flet-spine") / folder.parent.name / family
    for path in folder.iterdir() if folder.is_dir() else ():
        native = path.suffix in (".dll", ".dylib", ".so")
        (binaries if native else datas).append((str(path), str(target)))

if runtime_installed():
    logger.warning(
        "flet_anim: Live2D is not included. Review the Cubism agreements for your "
        "application, then add the runtime as described in the packaging guide."
    )
