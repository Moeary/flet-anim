"""Resolve a local SDK without importing graphics code in the application."""

import contextlib
import importlib.util
import io
import os
import platform
import sys
from pathlib import Path

VERSION = "1.1.1"


def sdk_home():
    """Local builds live outside the wheel and the installed PyPI package."""
    if path := os.environ.get("FLET_ANIM_LIVE2D_HOME"):
        return Path(path).expanduser().resolve()
    if project := os.environ.get("PIXI_PROJECT_ROOT"):
        base = Path(project) / ".native"
    elif sys.prefix != sys.base_prefix:
        base = Path(sys.prefix) / "share" / "flet-anim"
    else:
        base = Path.home() / ".cache" / "flet-anim"
    return base / f"live2d-{VERSION}-{sys.platform}-{platform.machine().lower()}"


def local_package():
    if sys.platform not in ("darwin", "linux") or os.getenv("FLET_ANIM_LIVE2D_STOCK") == "1":
        return None
    package = sdk_home() / "live2d"
    if (package / "__init__.py").is_file() and (package / "_live2d.so").is_file():
        return package
    return None


def sdk_installed():
    if local_package():
        return True
    if sys.platform == "darwin" and platform.machine().lower() != "arm64":
        # The 1.1.1 universal2 wheel only contains an arm64 Mach-O.
        return False
    return importlib.util.find_spec("live2d") is not None


def compatibility_issue() -> str | None:
    """Report the known Apple GL limit without importing live2d or creating a window."""
    if sys.platform != "darwin" or local_package():
        return None
    from importlib.metadata import PackageNotFoundError, version

    if not sdk_installed():
        return "macOS requires a local Live2D compatibility build (CMake 3.26+ and Xcode tools)."
    try:
        installed = version("live2d-py")
    except PackageNotFoundError:
        installed = None
    if installed == VERSION:
        return (
            f"The stock live2d-py {VERSION} binding calls an OpenGL 4.3 debug entry point. "
            "macOS supplies only OpenGL 2.1 for these compatibility shaders."
        )
    return None


def _import_sdk():
    package = local_package()
    if package is None:
        import live2d

        return live2d
    # Import only this package. Never prepend the cache directory to sys.path.
    spec = importlib.util.spec_from_file_location("live2d", package / "__init__.py")
    if spec is None or spec.loader is None:
        raise ImportError(f"Invalid local SDK at {package}")
    module = importlib.util.module_from_spec(spec)
    sys.modules["live2d"] = module
    spec.loader.exec_module(module)
    return module


@contextlib.contextmanager
def open_sdk():
    # Initialize before loading a GL driver, including Mesa's LLVM dependencies.
    with contextlib.redirect_stdout(io.StringIO()):
        sdk = _import_sdk()
    sdk.enableLog(False)
    sdk.init()
    try:
        yield sdk
    finally:
        sdk.dispose()


@contextlib.contextmanager
def open_graphics(sdk, surface):
    if sys.platform in ("linux", "darwin") and sdk.__version__ == VERSION and not local_package():
        gl = surface.describe()["opengl"]
        major, minor = (int(part) for part in gl.split()[0].split(".")[:2])
        if (major, minor) < (4, 3):
            raise RuntimeError(
                f"live2d-py {VERSION} calls an OpenGL 4.3 debug callback on GL {gl}. "
                "Run python -m flet_anim build-live2d for a local compatibility build."
            )
    sdk.glInit()
    try:
        yield
    finally:
        sdk.glRelease()
