"""Readiness checks without loading native libraries or opening a window."""

import base64
import hashlib
import os
import sys
from dataclasses import dataclass
from importlib import metadata
from importlib.util import find_spec
from typing import Literal

from ._python import mobile_host, remedy

_GRAPHICS = ("glfw", "OpenGL", "numpy")
DEPENDENCIES = {"live2d": _GRAPHICS, "spine": _GRAPHICS, "lottie": ("rlottie_python",)}
RIVE_FILES = (
    "flutter/flet_rive/pubspec.yaml",
    "flutter/flet_rive/lib/flet_rive.dart",
    "flutter/flet_rive/lib/src/extension.dart",
    "flutter/flet_rive/lib/src/rive.dart",
)


@dataclass(frozen=True, slots=True)
class BackendCheck:
    """Static installation status. Run probe() to check the graphics driver."""

    kind: str
    status: Literal["ready", "missing", "incompatible", "broken"]
    code: str
    message: str = ""
    hint: str = ""
    dependencies: tuple[str, ...] = ()
    family: str | None = None

    @property
    def ready(self) -> bool:
        return self.status == "ready"


def missing_dependencies(kind: str) -> tuple[str, ...]:
    """Missing import names for an extra. Does not create a GL context."""
    if sys.platform == "darwin" and kind in {"live2d", "spine"}:
        deps = tuple(name for name in DEPENDENCIES[kind] if name != "glfw")
    else:
        deps = DEPENDENCIES.get(kind, ())
    return tuple(dep for dep in deps if find_spec(dep) is None)


def _rive_check() -> BackendCheck:
    """Check the Flutter build dependency without launching or downloading a client."""
    try:
        dist = metadata.distribution("flet-rive")
    except metadata.PackageNotFoundError:
        return BackendCheck(
            "rive",
            "missing",
            "rive_extension_missing",
            "Building a Rive app needs the official flet-rive Flutter extension. "
            "An existing full desktop client may already include the widget.",
            'python -m pip install "flet-anim[rive]"',
            ("flet-rive",),
        )
    files = {item.as_posix(): item for item in dist.files or ()}
    damaged = []
    for path in RIVE_FILES:
        record = files.get(path)
        if record is None:
            damaged.append(path)
            continue
        try:
            contents = record.read_binary()
        except OSError:
            damaged.append(path)
            continue
        if record.hash and record.hash.mode == "sha256":
            digest = (
                base64.urlsafe_b64encode(hashlib.sha256(contents).digest()).decode().rstrip("=")
            )
            if digest != record.hash.value:
                damaged.append(path)
    if damaged:
        return BackendCheck(
            "rive",
            "broken",
            "rive_extension_damaged",
            "Missing or modified flet-rive files: " + ", ".join(damaged),
            f'python -m pip install --no-deps --force-reinstall "flet-rive=={dist.version}"',
        )
    if os.getenv("FLET_DESKTOP_FLAVOR", "").lower() == "light":
        return BackendCheck(
            "rive",
            "incompatible",
            "rive_light_client",
            "The light desktop client lacks the Rive widget.",
            "Set FLET_DESKTOP_FLAVOR=full before starting Flet. Linux needs Ubuntu 24.04 x64.",
        )
    return BackendCheck("rive", "ready", "extension_installed")


def _live2d_check() -> BackendCheck:
    from .live2d.runtime import bridge_library, core_library, repair_hint
    from .spine.platforms import check_library

    bridge, core = bridge_library(), core_library()
    missing = [] if bridge.is_file() else [f"the Live2D bridge at {bridge}"]
    missing_core = core is None or not core.is_file()
    if missing_core:
        missing.append("the Cubism Core library" + (f" at {core}" if core else ""))
    if missing or core is None:
        return BackendCheck(
            "live2d",
            "missing",
            "live2d_runtime_missing",
            "Missing " + " and ".join(missing),
            repair_hint(core=missing_core),
        )
    for path in (bridge, core):
        try:
            check_library(path)
        except (RuntimeError, OSError) as exc:
            return BackendCheck(
                "live2d",
                "broken",
                "live2d_binary_invalid",
                str(exc),
                repair_hint(core=path == core),
            )
    return BackendCheck("live2d", "ready", "runtime_found")


def _spine_check(family: str | None) -> BackendCheck:
    from .spine.platforms import check_library
    from .spine.runtime import LIBRARY, PINS, repair_hint, runtime_dir

    failures = []
    for version in [family] if family else PINS:
        path = runtime_dir(version) / LIBRARY
        if not path.is_file():
            continue
        try:
            check_library(path)
        except (RuntimeError, OSError) as exc:
            failures.append(str(exc))
            continue
        return BackendCheck("spine", "ready", "runtime_found", family=version)
    version = family or "4.2"
    hint = remedy(repair_hint(version))
    if failures:
        return BackendCheck(
            "spine", "broken", "spine_binary_invalid", " ".join(failures), hint, family=version
        )
    return BackendCheck(
        "spine",
        "missing",
        "spine_runtime_missing",
        f"Missing Spine {version} bridge at {runtime_dir(version) / LIBRARY}.",
        hint,
        family=version,
    )


def check_backend(kind: str, *, family: str | None = None) -> BackendCheck:
    """Explain known missing dependencies and incompatible platform combinations.

    A Spine check without a family accepts any supported bridge. For Rive this
    checks the official extension used for builds, not the connected client.
    """
    from .player import CONTROLS

    if kind not in CONTROLS:
        raise ValueError(f"Unknown animation kind: {kind}")
    if family is not None:
        from .spine.runtime import PINS

        if kind != "spine" or family not in PINS:
            raise ValueError(f"Unsupported family {family!r} for {kind}")
    if sys.platform == "emscripten" and kind in DEPENDENCIES:
        return BackendCheck(
            kind,
            "incompatible",
            "requires_native_host",
            f"The {kind} renderer requires native Python and cannot run in Pyodide.",
            "Use a dynamic Flet web app or export an animation on a native host first.",
            family=family,
        )
    if kind in DEPENDENCIES and (host := mobile_host()):
        return BackendCheck(
            kind,
            "incompatible",
            "requires_desktop_worker",
            f"The {kind} renderer needs a child process unavailable in Flet on {host}.",
            "Run python -m flet_anim play MODEL --web on a computer and connect from the phone.",
            family=family,
        )
    if kind == "rive":
        return _rive_check()
    missing = missing_dependencies(kind)
    if missing:
        return BackendCheck(
            kind,
            "missing",
            "dependencies_missing",
            "Missing " + ", ".join(missing),
            f'python -m pip install "flet-anim[{kind}]"',
            missing,
            family,
        )
    if kind == "live2d":
        return _live2d_check()
    if kind == "spine":
        return _spine_check(family)
    return BackendCheck(kind, "ready", "dependencies_found")


def available(kind: str, *, family: str | None = None) -> bool:
    """Conservative static check. For an actual render test use await probe(kind)."""
    return check_backend(kind, family=family).ready
