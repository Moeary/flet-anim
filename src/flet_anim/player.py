"""Conservative source detection. Never assume an arbitrary JSON file is a model."""

import errno
import json
import re
from pathlib import Path
from typing import Any, Literal, TypeAlias, overload

from .actions import ActionRef
from .aseprite import Aseprite
from .core import AnimationView
from .core._paths import local_path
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
    path = local_path(src)
    if path.is_dir():
        models = (p.name for pattern in _MODELS for p in path.glob(pattern))
        if model := next(models, None):
            raise ValueError(
                f"{path.name} contains a model ({model}). Open its skeleton or .model3.json "
                'file, or pass kind="sequence" to play the pictures in the folder'
            )
        return "sequence"
    if not path.exists():
        raise FileNotFoundError(
            errno.ENOENT,
            f"No such file. Relative paths start at the current folder, {Path.cwd()}, "
            "the folder of the main script or an assets folder in one of them",
            str(path.absolute()),
        )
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
            pages = doc.get("textures")
            if (
                isinstance(pages, list)
                and pages
                and all(isinstance(page, dict) and page.get("frames") for page in pages)
            ):
                return "sheet"
            if all(k in doc for k in ("layers", "fr", "op")):
                return "lottie"
    elif suffix in (".skel", ".bytes") or not suffix:
        from .spine.source import _binary_version

        if _binary_version(head):
            return "spine"
    raise ValueError(f"Unknown animation format: {path.name}. {_advice(path.name.lower())}")


# Folders with these files hold a model. Their pictures are textures, not frames.
_MODELS = ("*.model3.json", "*_ske.json", "*.skel", "*.atlas", "*.atlas.txt")


# Files that editors save or export, and what they can export for this library.
_PROJECTS = {
    ".spine": "JSON or binary with an atlas",
    ".cmo3": "a .moc3 file with its .model3.json",
    ".can3": "a .moc3 file with its .model3.json",
    ".dbproj": "DragonBones JSON",
    ".dbbin": "DragonBones JSON",
    ".plist": "a JSON sprite sheet",
    ".psd": "PNG frames or a GIF",
    ".kra": "PNG frames or a GIF",
    ".fla": "PNG frames or a JSON sprite sheet",
    ".swf": "PNG frames or a JSON sprite sheet",
    ".aep": "Lottie JSON",
    ".svg": "PNG frames or Lottie JSON",
}


def _advice(name: str) -> str:
    if name.endswith(".moc3"):
        return "Open the .model3.json file next to it"
    if name.endswith(".moc"):
        return "Cubism 2 models are not supported"
    if name.endswith((".atlas", ".atlas.txt")):
        return "Open the skeleton next to it, a .json or .skel file"
    if re.search(r"[._]tex(_\d+)?\.json$", name):
        return "Open the skeleton next to it, a _ske.json file"
    for suffix, export in _PROJECTS.items():
        if name.endswith(suffix):
            return f"This is a project or export for another program. Export {export} instead"
    if name.endswith((".mp4", ".webm", ".mov", ".mkv", ".avi", ".m4v")):
        return "Videos need a video control, such as flet-video"
    return f"If it is one of these, pass kind: {', '.join(CONTROLS)}"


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
