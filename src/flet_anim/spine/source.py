"""Resolve standard Spine exports or Live2DViewerEX wrappers without rewriting assets."""

import json
import re
from dataclasses import dataclass
from pathlib import Path

from .runtime import PINS


@dataclass(frozen=True)
class Source:
    skeleton: bytes
    binary: bool
    version: str
    atlas: bytes
    directory: Path
    textures: tuple[Path, ...]

    def page(self, index: int, name: str) -> Path:
        if self.textures:
            if index >= len(self.textures):
                raise ValueError(f"No texture mapping for atlas page {index}: {name}")
            path = self.textures[index]
        else:
            path = (self.directory / name).resolve()
        if not path.is_file():
            raise FileNotFoundError(f"Missing atlas page {name}: {path}")
        return path


def _binary_version(data: bytes) -> str:
    match = re.search(rb"(?<![0-9.])([34]\.[0-9]+\.[0-9]+)", data[:96])
    return match.group(1).decode() if match and len(data) >= 32 else ""


def _get_skeleton(path: Path):
    data = path.read_bytes()
    if data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]
    if data.lstrip().startswith(b"{"):
        value = json.loads(data)
        if not isinstance(value, dict):
            raise ValueError("Expected a Spine object")
        return data, value
    return data, None


def _infer_atlas(skeleton: Path):
    stem = skeleton.name.removesuffix(".bytes").rsplit(".", 1)[0]
    for ext in (".atlas", ".atlas.txt", ".atlas.bytes"):
        candidate = skeleton.with_name(stem + ext)
        if candidate.is_file():
            return candidate
    matches = [
        f
        for f in skeleton.parent.iterdir()
        if f.is_file() and f.name.lower().endswith((".atlas", ".atlas.txt", ".atlas.bytes"))
    ]
    if len(matches) == 1:
        return matches[0]
    raise ValueError("Pass atlas=... when there is no unique matching atlas")


def _atlas_pages(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8-sig").strip()
    if not text:
        raise ValueError(f"Empty Spine atlas: {path.name}")
    return re.split(r"\n[ \t]*\n(?:[ \t]*\n)*", text)


def _combine(files):
    """Concatenate standard atlas pages in memory while preserving each texture's root."""
    pages = []
    textures = []
    for path, mapped in files:
        chunks = _atlas_pages(path)
        if mapped and len(chunks) != len(mapped):
            raise ValueError(
                f"Atlas {path.name} has {len(chunks)} pages but {len(mapped)} texture mappings"
            )
        for index, chunk in enumerate(chunks):
            lines = chunk.splitlines()
            texture = mapped[index] if mapped else (path.parent / lines[0].strip()).resolve()
            # Some exporters omit page dimensions, expecting a texture loader
            # to supply them. Our bridge constructs mesh UVs before GL upload.
            if not any(s.strip().startswith("size:") for s in lines[1:3]) and texture.is_file():
                from PIL import Image

                with Image.open(texture) as bitmap:
                    lines.insert(1, f"size: {bitmap.width},{bitmap.height}")
            pages.append("\n".join(lines))
            textures.append(texture)
    return ("\n\n".join(pages) + "\n").encode(), tuple(textures)


def resolve_source(
    src: str, atlas: str | list[str] | None = None, family: str | None = None
) -> Source:
    skeleton = Path(src).resolve(strict=True)
    data, doc = _get_skeleton(skeleton)
    paths = atlas if isinstance(atlas, (tuple, list)) else [atlas] if atlas else []
    files = [(Path(item).resolve(strict=True), ()) for item in paths]
    if doc and isinstance(doc.get("skeleton"), str) and doc.get("atlases"):
        base = skeleton.parent
        entries = doc["atlases"]
        if not isinstance(entries, list):
            raise ValueError("Expected an array of ViewerEX atlases")
        if not files:
            for desc in entries:
                atlas_file = (base / desc["atlas"]).resolve(strict=True)
                textures = tuple((base / name).resolve() for name in desc.get("textures", []))
                files.append((atlas_file, textures))
        skeleton = (base / doc["skeleton"]).resolve(strict=True)
        data, doc = _get_skeleton(skeleton)
    if doc is not None:
        if not isinstance(doc.get("skeleton", {}), dict) or not doc.get("bones"):
            raise ValueError("Expected Spine JSON with bones or a ViewerEX skeleton wrapper")
        version = str(doc.get("skeleton", {}).get("spine", ""))
    else:
        version = _binary_version(data)
        if not version:
            raise ValueError("Cannot detect a Spine binary version in the skeleton header")
    detected = ".".join(version.split(".")[:2])
    if detected and family and detected != family:
        raise ValueError(f"Skeleton version {version} does not match requested runtime {family}")
    selected = detected or family
    if selected not in PINS:
        raise ValueError(f"Unsupported Spine version {version!r}. Supported: {', '.join(PINS)}")
    if not files:
        files = [(_infer_atlas(skeleton), ())]
    atlas_text, textures = _combine(files)
    return Source(data, doc is None, selected, atlas_text, files[0][0].parent, textures)
