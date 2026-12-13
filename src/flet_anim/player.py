"""Conservative source detection. Never assume an arbitrary JSON file is a model."""

import json
from pathlib import Path
from typing import Any, Literal, TypeAlias, overload

from .actions import ActionRef
from .aseprite import Aseprite
from .core import AnimationView
from .dragonbones import DragonBones
from .images import IMAGE_TYPES, AnimatedImage, Gif, ImageSequence, SpriteSheet
from .live2d import Live2D
from .lottie import Lottie
from .rive import Rive
from .spine import Spine

CONTROLS = {
    "live2d": Live2D,
    "spine": Spine,
    "aseprite": Aseprite,
    "dragonbones": DragonBones,
    "lottie": Lottie,
    "rive": Rive,
    "sheet": SpriteSheet,
    "sequence": ImageSequence,
    "gif": Gif,
    "image": AnimatedImage,
    "webp": AnimatedImage,
    "apng": AnimatedImage,
}


def detect(src: str | Path | list | tuple) -> str:
    """Return the source kind without initializing SDKs, decoding pixels or executing actions."""
    if isinstance(src, (list, tuple)):
        if not src:
            raise ValueError("A sequence cannot be empty")
        return "sequence"
    path = Path(src).expanduser()
    if path.is_dir():
        return "sequence"
    suffix = path.suffix.lower()
    with path.open("rb") as f:
        head = f.read(128)
    if head[:4] == b"RIVE":
        return "rive"
    if head[4:6] == b"\xe0\xa5" and suffix not in IMAGE_TYPES:
        return "aseprite"
    if suffix in (".lottie", ".tgs"):
        return "lottie"
    if head[:3] == b"GIF":
        return "gif"
    if head.startswith(b"RIFF") and head[8:12] == b"WEBP":
        return "webp"
    if suffix in IMAGE_TYPES:
        return "apng" if suffix == ".apng" else "image"
    if suffix == ".json" or head.removeprefix(b"\xef\xbb\xbf").lstrip().startswith(b"{"):
        doc = json.loads(path.read_text(encoding="utf-8-sig"))
        if isinstance(doc, dict):
            refs = doc.get("FileReferences") or {}
            if isinstance(refs, dict) and (
                refs.get("Moc") or (doc.get("model") and doc.get("textures"))
            ):
                return "live2d"
            if "bones" in doc or (isinstance(doc.get("skeleton"), str) and doc.get("atlases")):
                return "spine"
            if doc.get("armature"):
                return "dragonbones"
            if doc.get("frames") and "meta" in doc:
                return "sheet"
            if all(k in doc for k in ("layers", "fr", "op")):
                return "lottie"
    elif suffix in (".skel", ".bytes") or not suffix:
        from .spine.source import _binary_version

        if _binary_version(head):
            return "spine"
    raise ValueError(f"Unknown animation format: {path.name}. Specify kind explicitly.")


Source: TypeAlias = str | Path | list[Any] | tuple[str | Path, ...]


@overload
def Player(src: Source, *, kind: Literal["live2d"], **kwargs: Any) -> Live2D: ...


@overload
def Player(src: Source, *, kind: Literal["spine"], **kwargs: Any) -> Spine: ...


@overload
def Player(src: Source, *, kind: Literal["dragonbones"], **kwargs: Any) -> DragonBones: ...


@overload
def Player(src: Source, *, kind: Literal["lottie"], **kwargs: Any) -> Lottie: ...


@overload
def Player(src: Source, *, kind: Literal["rive"], **kwargs: Any) -> Rive: ...


@overload
def Player(src: Source, *, kind: Literal["gif"], **kwargs: Any) -> Gif: ...


@overload
def Player(src: Source, *, kind: Literal["aseprite"], **kwargs: Any) -> Aseprite: ...


@overload
def Player(src: Source, *, kind: Literal["sequence"], **kwargs: Any) -> ImageSequence: ...


@overload
def Player(src: Source, *, kind: Literal["sheet"], **kwargs: Any) -> SpriteSheet: ...


@overload
def Player(
    src: Source, *, kind: Literal["image", "apng", "webp"], **kwargs: Any
) -> AnimatedImage: ...


@overload
def Player(
    src: str | Path, *, action: ActionRef, kind: Literal["auto"] = "auto", **kwargs: Any
) -> Spine | Live2D: ...


@overload
def Player(src: Source, *, kind: str = "auto", **kwargs: Any) -> AnimationView | Rive: ...


def Player(src: Source, *, kind: str = "auto", **kwargs: Any) -> AnimationView | Rive:
    """Build a typed Flet control from a local file, folder or ordered list of files."""
    name = kind.lower()
    if name == "auto":
        name = "sheet" if "frame_size" in kwargs or "metadata" in kwargs else detect(src)
    if "action" in kwargs and name not in {"spine", "live2d"}:
        raise ValueError("action applies to Spine and Live2D only")
    if name not in CONTROLS:
        raise ValueError(f"Unsupported animation kind {kind!r}. Choose from {', '.join(CONTROLS)}")
    return CONTROLS[name](src, **kwargs)
