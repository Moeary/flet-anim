"""Find local Live2D and Spine entry points without opening a native renderer."""

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from .spine.source import _binary_version


@dataclass(frozen=True, slots=True)
class ModelFile:
    """A settings or skeleton file. Availability of textures and runtimes is checked on load."""

    path: Path
    kind: Literal["spine", "live2d"]
    format: Literal["model", "model3", "spine-json", "spine-binary", "viewerex"]

    @property
    def name(self) -> str:
        name = self.path.stem
        if self.path.name.lower().endswith((".model3.json", ".model.json", ".skel.bytes")):
            name = Path(name).stem
        if name.lower() in {"model", "model0", "skeleton"} and self.path.parent.name:
            return self.path.parent.name
        return name


def _entry(path: Path, wrapped: set[Path]) -> ModelFile | None:
    suffix = path.suffix.lower()
    if suffix not in ("", ".json", ".skel", ".bytes") or path.name.lower().endswith(
        (
            ".atlas.bytes",
            ".motion3.json",
            ".physics3.json",
            ".exp3.json",
            ".pose3.json",
            ".cdi3.json",
        )
    ):
        return None
    with path.open("rb") as source:
        head = source.read(128)
        if suffix != ".json" and not head.removeprefix(b"\xef\xbb\xbf").lstrip().startswith(b"{"):
            if _binary_version(head):
                return ModelFile(path, "spine", "spine-binary")
            return None
        source.seek(0)
        data = json.load(source)
    if not isinstance(data, dict):
        return None
    refs = data.get("FileReferences")
    if isinstance(refs, dict):
        moc = refs.get("Moc")
        textures = refs.get("Textures")
    else:
        moc = data.get("model")
        textures = data.get("textures")
    if (
        isinstance(moc, str)
        and moc.lower().endswith((".moc", ".moc3"))
        and isinstance(textures, list)
        and textures
    ):
        return ModelFile(path, "live2d", "model3" if moc.lower().endswith(".moc3") else "model")
    skeleton = data.get("skeleton")
    if isinstance(skeleton, str) and isinstance(data.get("atlases"), list) and data["atlases"]:
        # Compare local entry names only. Do not follow any referenced files while scanning.
        wrapped.add(Path(os.path.normpath(path.parent / skeleton)))
        return ModelFile(path, "spine", "viewerex")
    bones = data.get("bones")
    if isinstance(bones, list) and bones and isinstance(bones[0], dict) and "name" in bones[0]:
        return ModelFile(path, "spine", "spine-json")
    return None


def find_models(folder: str | Path, *, recursive: bool = True) -> tuple[ModelFile, ...]:
    """List model entry points in deterministic order, skipping symlinks and bad JSON.

    A ViewerEX wrapper takes precedence over its referenced raw skeleton.
    This is a synchronous directory scan. Use asyncio.to_thread from a UI.
    """
    root = Path(folder).expanduser().resolve(strict=True)
    if not root.is_dir():
        raise NotADirectoryError(root)
    matches = []
    wrapped: set[Path] = set()
    for base, dirs, files in os.walk(root, followlinks=False):
        directory = Path(base)
        dirs[:] = (
            [
                d
                for d in dirs
                if not d.startswith(".")
                and not (directory / d).is_symlink()
                and not getattr(directory / d, "is_junction", lambda: False)()
            ]
            if recursive
            else []
        )
        for name in files:
            path = directory / name
            if name.startswith(".") or path.is_symlink() or not path.is_file():
                continue
            try:
                item = _entry(path, wrapped)
            except (OSError, ValueError, RecursionError):
                continue
            if item is not None:
                matches.append(item)
    return tuple(
        sorted(
            (m for m in matches if m.format == "viewerex" or m.path not in wrapped),
            key=lambda m: (str(m.path).casefold(), str(m.path)),
        )
    )
