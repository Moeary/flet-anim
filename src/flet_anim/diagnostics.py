"""Opt-in, non-destructive probes. No user models or network required."""

from .capabilities import available, missing_dependencies
from .core import RenderSession
from .samples import sample


def check_surface(target, sdk=None):
    """Worker-side only. Do not initialize the SDK in the Flet/UI process."""
    from OpenGL import GL

    info = target.describe()
    if sdk is not None:
        from .live2d.runtime import local_package

        info["sdk"] = sdk.__version__
        info["source"] = "local" if local_package() else "installed"
    target.begin()
    GL.glClearColor(0.25, 0.5, 0.75, 1.0)
    GL.glClear(GL.GL_COLOR_BUFFER_BIT)
    buf = bytearray(target.width * target.height * 4)
    target.read(buf)
    if any(abs(x - y) > 1 for x, y in zip(buf[:4], [64, 128, 191, 255], strict=True)):
        raise RuntimeError(f"Unexpected framebuffer color {list(buf[:4])}")
    return info


async def probe():
    from .player import Player

    result = {}
    for kind in ("live2d", "spine", "lottie", "aseprite"):
        missing = missing_dependencies(kind)
        if missing:
            result[kind] = {"status": "missing", "dependencies": list(missing)}
            continue
        entry = {}
        try:
            if kind in {"live2d", "spine"}:
                async with RenderSession(f"flet_anim.{kind}.probe", {}, 16, 16) as s:
                    entry.update(s.info)
            if kind == "live2d":
                entry.update(status="initialized", model_tested=False)
            elif kind == "spine" and not available("spine", family="4.2"):
                entry.update(
                    status="missing", runtime="4.2", hint="python -m flet_anim build-spine 4.2"
                )
            else:
                async with Player(sample(kind), width=160, height=160).session() as s:
                    first = await s.frame()
                    second = await s.frame(0.2)
                    if not first.image().getbbox() or first.pixels == second.pixels:
                        raise RuntimeError("Missing or unchanged pixels")
                entry.update(status="rendered")
        except Exception as exc:
            entry.update(status="error", message=str(exc))
        result[kind] = entry
    return result
