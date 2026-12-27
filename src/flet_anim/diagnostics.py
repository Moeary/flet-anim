"""Opt-in, non-destructive probes. No user models or network required."""

import asyncio
import math
import os
import sys
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from .capabilities import check_backend
from .core import RenderSession


def check_surface(target, sdk=None):
    """Worker-side only. Do not initialize the SDK in the Flet/UI process."""
    from OpenGL import GL

    info = target.describe()
    if sys.platform.startswith("linux") and os.getenv("PYOPENGL_PLATFORM") == "egl":
        info["context"] = "egl"
        info["egl_platform"] = os.getenv("EGL_PLATFORM")
    if sdk is not None:
        info["cubism_core"] = sdk.version
    target.begin()
    GL.glClearColor(0.25, 0.5, 0.75, 1.0)
    GL.glClear(GL.GL_COLOR_BUFFER_BIT)
    buf = bytearray(target.width * target.height * 4)
    target.read(buf)
    if any(abs(x - y) > 1 for x, y in zip(buf[:4], [64, 128, 191, 255], strict=True)):
        raise RuntimeError(f"Unexpected framebuffer color {list(buf[:4])}")
    return info


DEFAULT_BACKENDS = (
    "live2d",
    "spine",
    "lottie",
    "rive",
    "aseprite",
    "dragonbones",
    "sheet",
    "sequence",
    "gif",
    "apng",
    "webp",
)
PROBE_BACKENDS = (*DEFAULT_BACKENDS, "image", "dotlottie", "tgs")


def _failure_hint(kind, error, family):
    lower = error.lower()
    if any(
        reason in lower
        for reason in (
            "no space left",
            "read-only file system",
            "no usable temporary directory",
            "permission denied",
            "[winerror 5]",
        )
    ):
        return "Check available space and access to the reported path. Render probes need a writable temporary directory (TMPDIR, TEMP or TMP)."
    if (
        sys.platform == "linux"
        and kind in {"spine", "live2d"}
        and "renderer stopped" in lower
        and any(signal in lower for signal in ("sigabrt", "sigill", "sigsegv"))
    ):
        return (
            "The native renderer crashed. Check the graphics driver and virtual CPU. "
            "With Mesa, retry with LIBGL_ALWAYS_SOFTWARE=1 GALLIUM_DRIVER=softpipe."
        )
    if sys.platform == "linux" and "egl" in lower:
        return "Install libEGL and a desktop OpenGL driver. With Mesa, try EGL_PLATFORM=surfaceless or Xvfb with GLX."
    if any(s in lower for s in ("display", "glfw", "glx", "cgl", "pixel format")):
        if sys.platform == "linux":
            return "Check DISPLAY or WAYLAND_DISPLAY. For headless tests use Xvfb with Mesa GLX."
        return "Check the desktop session, graphics driver and supported OpenGL profile."
    if kind == "live2d":
        from .live2d.runtime import repair_hint

        return repair_hint()
    if kind == "spine":
        from ._python import remedy
        from .spine.runtime import repair_hint as spine_hint

        return remedy(spine_hint(family))
    if kind in {"lottie", "dotlottie", "tgs"}:
        return "Check the rlottie-python installation and native library support for this platform."
    if kind == "rive":
        return "Check flet-rive and the Flet desktop client selected by FLET_VIEW_PATH."
    return f"Verify Pillow and its image codecs for {kind}. The probe generates its own test data."


def _rive_probe() -> dict[str, Any]:
    # A package record proves Flutter build support, never playback. A
    # preselected desktop client's AOT snapshot can disprove widget support.
    installed: dict[str, Any] = {
        "status": "installed",
        "code": "extension_installed",
        "client_tested": False,
        "client_has_extension": None,
        "hint": "Run the gallery on a full Flet desktop client to check actual pixels.",
    }
    location = os.environ.get("FLET_VIEW_PATH")
    if not location:
        return installed
    try:
        from flet_desktop.extensions import get_client_extensions
    except ImportError:
        return installed
    directory = Path(location).expanduser()
    if directory.is_file():
        directory = directory.parent
    candidates = (
        directory / "lib/libapp.so",
        directory / "data/app.so",
        directory / "Contents/Frameworks/App.framework/App",
        directory.parent / "Frameworks/App.framework/App",
    )
    for candidate in candidates:
        if not candidate.is_file():
            continue
        extensions = get_client_extensions(str(candidate))
        if extensions is None:
            continue
        supported = "flet_rive" in extensions
        installed["client_has_extension"] = supported
        if not supported:
            installed.update(
                status="incompatible",
                code="rive_client_missing_extension",
                message="The client selected by FLET_VIEW_PATH does not include Rive.",
                hint="Select a Rive-capable full client or build the app with flet-rive.",
            )
        break
    return installed


async def _probe_one(kind: str, family: str, timeout: float) -> dict[str, Any]:
    from .player import Player

    backend = "lottie" if kind in ("dotlottie", "tgs") else kind
    check = check_backend(backend, family=family if kind == "spine" else None)
    if not check.ready:
        result = asdict(check)
        if kind == "spine":
            result["runtime"] = family
        return result
    if kind == "rive":
        return await asyncio.to_thread(_rive_probe)
    entry: dict[str, Any] = {}
    if kind in {"live2d", "spine"}:
        async with RenderSession(
            f"flet_anim.{kind}.probe",
            {"family": family} if kind == "spine" else {},
            16,
            16,
            timeout=timeout,
        ) as session:
            entry.update(session.info)
        if kind == "live2d":
            return {
                **entry,
                "status": "initialized",
                "code": "sdk_initialized",
                "model_tested": False,
            }
    from ._probe_files import probe_file
    from .core import AnimationView

    with TemporaryDirectory(prefix="flet-anim-probe-") as folder:
        source = probe_file(Path(folder), kind, family)
        view = Player(
            source,
            kind=backend,
            width=64,
            height=64,
            **({"frame_rate": 6} if kind == "sequence" else {}),
        )
        if not isinstance(view, AnimationView):
            raise TypeError("Expected an offscreen animation backend")
        async with view.session(timeout=timeout) as renderer:
            first = await renderer.frame()
            second = await renderer.frame(0.2)
            if (
                not first.image().getbbox()
                or not second.image().getbbox()
                or first.pixels == second.pixels
            ):
                raise RuntimeError("Missing or unchanged diagnostic pixels")
    return {**entry, "status": "rendered", "code": "sample_rendered", "source_kind": "generated"}


async def probe(
    *backends: str, family: str = "4.2", timeout: float = 30
) -> dict[str, dict[str, Any]]:
    """Probe selected backends without network access or private models.

    Native SDKs and GL are tested in isolated workers. A runtime failure is
    returned in the corresponding entry so other checks can still finish.
    """
    from .spine.runtime import PINS

    if family not in PINS:
        raise ValueError(f"Unsupported Spine version {family!r}")
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("timeout must be finite and positive")
    selected = tuple(dict.fromkeys(backends or DEFAULT_BACKENDS))
    for name in selected:
        if name not in PROBE_BACKENDS:
            raise ValueError(f"Unknown backend: {name}")
    results = {}
    for kind in selected:
        try:
            results[kind] = await _probe_one(kind, family, timeout)
        except Exception as exc:
            message = str(exc) or type(exc).__name__
            results[kind] = {
                "status": "error",
                "code": "probe_failed",
                "message": message,
                "hint": _failure_hint(kind, message, family),
            }
    return results
