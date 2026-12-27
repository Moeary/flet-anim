"""One GL context per model, created on the worker's main thread."""

import importlib
import json
import os
import sys
from contextlib import ExitStack, closing
from dataclasses import asdict
from importlib.util import find_spec
from multiprocessing.shared_memory import SharedMemory
from pathlib import Path

from .session import describe, describe_load


def redirect_native_logs() -> None:
    # Only a spawned renderer may redirect these descriptors. Python-level
    # redirect_stdout alone misses C/C++ diagnostics (including SDK startup).
    if sys.stdout is not None and sys.stderr is not None:
        try:
            sys.stdout.flush()
            os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
        except (AttributeError, OSError, ValueError):
            pass
        sys.stdout = sys.stderr


def _linux_graphics() -> None:
    """Set GL bindings inside the isolated worker before importing PyOpenGL."""
    if os.getenv("DISPLAY"):
        os.environ.setdefault("PYGLFW_LIBRARY_VARIANT", "x11")
    variant = os.getenv("PYGLFW_LIBRARY_VARIANT", "").lower()
    # Native Wayland compositors can lack the input seat expected by GLFW.
    # The model renderer uses only an FBO and never needs pointer or window state.
    egl = not os.getenv("DISPLAY") or variant == "wayland"
    binding = os.environ.setdefault("PYOPENGL_PLATFORM", "egl" if egl else "glx")
    if binding == "egl":
        os.environ.setdefault("EGL_PLATFORM", "surfaceless")
    elif egl:
        raise RuntimeError(
            "Linux without X11 requires EGL. Unset PYOPENGL_PLATFORM or set it to egl."
        )
    if binding != "egl" and "PYGLFW_LIBRARY" not in os.environ:
        # glfw otherwise starts sys.executable to ask every candidate for its version.
        # That is slow, and in an embedded Python it can be the application.
        spec = find_spec("glfw")
        if spec and spec.origin:
            library = Path(spec.origin).parent / (variant or "x11") / "libglfw.so"
            if library.is_file():
                os.environ["PYGLFW_LIBRARY"] = str(library)


def serve(connection, name: str, module: str, options: dict, width: int, height: int):
    redirect_native_logs()
    src = options.get("src", "the model")
    loading = True

    # The renderer protocol uses its own connection, never stdout.
    def reply(**data):
        connection.send_bytes(json.dumps(data, allow_nan=False).encode())

    with connection:
        try:
            if module == "flet_anim.lottie":
                from ..lottie import LottieSource
                from .raster import RasterSession

                raster = RasterSession(
                    LottieSource, dict(options, render_size=(width, height)), width, height
                )
                with closing(SharedMemory(name=name)) as memory:
                    try:
                        raster._open()
                        reply(info=raster.info)
                        loading = False
                        while True:
                            message = json.loads(connection.recv_bytes())
                            frame = raster._draw(message["delta"], message["commands"])
                            if memory.buf is None:
                                raise RuntimeError("The shared frame buffer was closed")
                            memory.buf[: len(frame.pixels)] = frame.pixels
                            reply(state=frame.state, events=frame.events)
                    finally:
                        raster._release()
            if sys.platform.startswith("linux"):
                _linux_graphics()
            engine = module.split(".")[1]
            with ExitStack() as stack:
                memory = stack.enter_context(closing(SharedMemory(name=name)))
                sdk = None
                if engine == "live2d" and not module.endswith(".probe"):
                    from ..live2d.resources import validate_source

                    options["src"] = validate_source(options["src"])
                from .surface import open_surface, proc_address

                target = stack.enter_context(open_surface(width, height, engine))
                if engine == "live2d":
                    from ..live2d._native import open_cubism

                    sdk = stack.enter_context(open_cubism(options.pop("core", None), proc_address))
                    options["sdk"] = sdk
                if module.endswith(".probe"):
                    from ..diagnostics import check_surface

                    info = check_surface(target, sdk)
                    if engine == "spine":
                        from ..spine._native import bind
                        from ..spine.runtime import LIBRARY, runtime_dir

                        family = options.get("family", "4.2")
                        library = bind(runtime_dir(family) / LIBRARY, family)
                        info["family"] = family
                        info["structure_queries"] = (
                            hasattr(library, "fs_inspect_version")
                            and library.fs_inspect_version() == 1
                        )
                    reply(info=info)
                    return
                from .tint import apply as apply_tint
                from .tint import mirror

                backend = importlib.import_module(module)
                with closing(backend.Renderer(width, height, **options)) as renderer:
                    reply(info=renderer.info)
                    loading = False
                    while True:
                        message = json.loads(connection.recv_bytes())
                        if message is None:
                            break
                        if "query" in message:
                            try:
                                if message["query"] == "hit":
                                    reply(value=renderer.command("hit", message["x"], message["y"]))
                                elif message["query"] == "pose":
                                    reply(value=asdict(renderer.get_pose()))
                                elif message["query"] == "mesh":
                                    reply(value=asdict(renderer.get_mesh(message["layer"])))
                                elif message["query"] == "local_pose" and engine == "spine":
                                    reply(
                                        value=asdict(
                                            renderer.get_local_pose(
                                                deform=message.get("deform", False)
                                            )
                                        )
                                    )
                                elif message["query"] == "shapes" and engine == "spine":
                                    reply(value=[asdict(s) for s in renderer.get_shapes()])
                                elif message["query"] == "parameters" and engine == "live2d":
                                    reply(value=renderer.get_parameters())
                                else:
                                    raise ValueError("Unknown model query")
                            except Exception as exc:
                                reply(invalid=describe(exc))
                            continue
                        events, rejected = [], []
                        for index, (command, *args) in enumerate(message["commands"]):
                            try:
                                event = renderer.command(command, *args)
                                if event is not None:
                                    events.append([command, event])
                            except Exception as exc:
                                # One rejected command does not end playback.
                                events.append(["error", describe(exc)])
                                rejected.append(index)
                        target.begin()
                        state = renderer.draw(message["delta"])
                        # Windows rounds an attached mapping to a page boundary.
                        if memory.buf is None:
                            raise RuntimeError("The shared frame buffer was closed")
                        target.read(memory.buf[: width * height * 4])
                        if engine == "live2d" and renderer.mirrored:
                            mirror(memory.buf[: width * height * 4], width)
                        if tint := getattr(renderer, "tint", None):
                            apply_tint(memory.buf[: width * height * 4], *tint)
                        if renderer.highlight is not None or getattr(
                            renderer, "bones_visible", False
                        ):
                            renderer.paint_overlay(memory.buf[: width * height * 4])
                        events.extend(state.pop("_events", ()))
                        if rejected:
                            state["_rejected"] = rejected
                        reply(state=state, events=events)
        except (EOFError, BrokenPipeError):
            return
        except Exception as error:
            try:
                text = f"{type(error).__name__}: {error}"
                reply(error=describe_load(error, src) if loading else text)
            except OSError:
                pass
