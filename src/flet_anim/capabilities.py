"""Optional backend checks without loading graphics modules or opening a window."""

from importlib.util import find_spec

_GRAPHICS = ("glfw", "OpenGL", "numpy")
DEPENDENCIES = {"live2d": (*_GRAPHICS, "live2d"), "spine": _GRAPHICS, "lottie": ("rlottie_python",)}


def missing_dependencies(kind: str) -> tuple[str, ...]:
    """Missing import names for an extra. Does not create a GL context."""

    def installed(name):
        if name == "live2d":
            from .live2d.runtime import sdk_installed

            return sdk_installed()
        return find_spec(name) is not None

    return tuple(dep for dep in DEPENDENCIES.get(kind, ()) if not installed(dep))


def available(kind: str, *, family: str | None = None) -> bool:
    """Check Python dependencies and any required Spine library.

    This doesn't test drivers, model contents or the client's native Rive support.
    """
    from .player import CONTROLS

    if kind not in CONTROLS:
        raise ValueError(f"Unknown animation kind: {kind}")
    if missing_dependencies(kind):
        return False
    if kind == "spine":
        from .spine.runtime import LIBRARY, PINS, runtime_dir

        return any((runtime_dir(v) / LIBRARY).is_file() for v in ([family] if family else PINS))
    return True
