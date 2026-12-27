"""Offline model inventories. Native parsing runs separately, without a GL surface."""

import json
import math
import sys
from contextlib import closing
from pathlib import Path

from ._python import mobile_host
from .core import RenderError
from .core.session import _reap
from .structure import ModelStructure


def _read_native(kind, src, atlas, family, core):
    if kind == "live2d":
        from .live2d.inspection import read_live

        return read_live(Path(src), core)
    from .spine._native import Skeleton, inspect_source
    from .spine.source import resolve_source

    if isinstance(src, bytes):
        return inspect_source(src, family)

    with closing(Skeleton(resolve_source(src, atlas, family), load_textures=False)) as skeleton:
        return skeleton.structure()


def _serve_scan(pipe, *args):
    from .core._worker import redirect_native_logs

    redirect_native_logs()
    with pipe:
        try:
            model = _read_native(*args)
            output = json.dumps({"structure": model.to_dict()}, allow_nan=False).encode()
        except Exception as exc:
            output = json.dumps({"error": f"{type(exc).__name__}: {exc}"}).encode()
        pipe.send_bytes(output)


def _scan_native(timeout, *args) -> ModelStructure:
    if host := mobile_host():
        raise RenderError(
            f"Binary model inspection needs a desktop worker unavailable on {host}. "
            "Open Spine JSON, Cubism display info or a saved inventory with ModelStructure.from_dict()."
        )
    if sys.platform == "emscripten":
        raise RenderError(
            "Binary model inspection requires a native host. In Pyodide, open Spine JSON, "
            "Cubism display info or a saved inventory with ModelStructure.from_dict()."
        )
    import multiprocessing as mp

    from .core._spawn import start

    ctx = mp.get_context("spawn")
    read, write = ctx.Pipe(duplex=False)
    with read:
        with write:
            proc = ctx.Process(
                target=_serve_scan, name="FletAnim-inventory", args=(write, *args), daemon=True
            )
            start(proc)
        try:
            if not read.poll(timeout):
                raise RenderError(f"Model inspection timed out after {timeout:g}s")
            result = json.loads(read.recv_bytes())
        except (EOFError, OSError, json.JSONDecodeError) as exc:
            raise RenderError("Model inspection worker exited without a valid response") from exc
        finally:
            _reap(proc)
    if "error" in result:
        raise RenderError(result["error"])
    return ModelStructure.from_dict(result["structure"])


def inspect_model(
    src: str | Path,
    *,
    kind: str = "auto",
    atlas: str | Path | list[str | Path] | None = None,
    family: str | None = None,
    core: str | Path | None = None,
    timeout: float = 30,
) -> ModelStructure:
    """List layers, bones and parts without creating a page or OpenGL context.

    Spine JSON and Cubism display-info JSON are read with Python alone.
    Binary Spine requires a matching inspection-capable bridge. An atlas
    is optional. Supplying one also resolves the atlas and its page mapping.
    Live2D needs the bundled Cubism Core, a local build or another trusted Core.
    Native reads use a separate process. Use asyncio.to_thread if calling this
    synchronous function from a running Flet application.
    """
    from .live2d.inspection import from_display
    from .spine.inspection import read_json
    from .spine.source import _get_skeleton

    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("timeout must be finite and positive")
    path = Path(src).expanduser().resolve(strict=True)
    if not path.is_file():
        raise ValueError("Select a Live2D or Spine model file")
    kind = kind.lower()
    if kind not in ("auto", "spine", "live2d"):
        raise ValueError("Model inspection requires Spine or Live2D")
    if path.suffix.lower() == ".moc3" and kind != "spine":
        kind = "live2d"
        data, doc = b"", None
    else:
        data, doc = _get_skeleton(path)
    if doc is not None and kind != "spine":
        if path.name.lower().endswith(".cdi3.json"):
            return from_display(doc)
        if "FileReferences" in doc or ("model" in doc and "textures" in doc):
            kind = "live2d"
    if kind == "live2d":
        if atlas is not None or family is not None:
            raise ValueError("atlas and family apply to Spine only")
        return _scan_native(timeout, kind, str(path), None, None, str(core) if core else None)
    if core is not None:
        raise ValueError("core applies to Live2D only")
    if doc and isinstance(doc.get("skeleton"), str) and doc.get("atlases"):
        data, doc = _get_skeleton((path.parent / doc["skeleton"]).resolve(strict=True))
    if doc is not None:
        return read_json(doc, family)
    return _inspect_binary(path, data, family, timeout, atlas)


def _inspect_binary(
    path: Path, data: bytes, family: str | None, timeout: float, atlas=None
) -> ModelStructure:
    from .spine.runtime import PINS
    from .spine.source import _binary_version

    detected = ".".join(_binary_version(data).split(".")[:2])
    if detected not in PINS:
        raise ValueError(f"No supported Spine binary header found in {path.name}")
    if family and detected != family:
        raise ValueError(f"Skeleton version {detected} does not match requested runtime {family}")
    if not atlas:
        return _scan_native(timeout, "spine", data, None, detected, None)
    paths = atlas if isinstance(atlas, (list, tuple)) else [atlas]
    return _scan_native(
        timeout,
        "spine",
        str(path),
        [str(Path(p).expanduser().resolve()) for p in paths],
        family,
        None,
    )
