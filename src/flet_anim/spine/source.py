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
    sampling: tuple[tuple[str, str, str], ...] = ()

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
        # spine-cpp 3.8 dereferences a null pointer for a skin that only lists
        # bones or constraints. Give the reader the empty table it expects.
        skins = value.get("skins")
        bare = [
            skin
            for skin in (skins if isinstance(skins, list) else ())
            if isinstance(skin, dict) and "attachments" not in skin
        ]
        if bare:
            for skin in bare:
                skin["attachments"] = {}
            data = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()
        return data, value
    return data, None


def _infer_atlas(skeleton: Path):
    stem = re.sub(r"(?i)\.bytes$", "", skeleton.name).rsplit(".", 1)[0]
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

    # Official exports often share hero.atlas between hero-pro and hero-ess.
    # Prefer the plain atlas over its premultiplied twin when both are present.
    def atlas_stem(path: Path) -> str:
        return re.sub(r"\.atlas(?:\.txt|\.bytes)?$", "", path.name.casefold())

    base = re.sub(r"[-_](?:pro|ess)$", "", stem.casefold())
    for name in dict.fromkeys((stem.casefold(), base)):
        plain = [f for f in matches if atlas_stem(f) == name]
        if len(plain) == 1:
            return plain[0]
        if plain:
            break
    else:
        pma = [f for f in matches if atlas_stem(f) in (base + "-pma", base + "_pma")]
        if len(pma) == 1:
            return pma[0]
    raise ValueError("Pass atlas=... when there is no unique matching atlas")


def _atlas_pages(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8-sig").strip()
    if not text:
        raise ValueError(f"Empty Spine atlas: {path.name}")
    return re.split(r"\n[ \t]*\n(?:[ \t]*\n)*", text)


def _sampling(lines: list[str]) -> tuple[str, str, str]:
    """(minification, magnification, repeat axes) from one atlas page header."""
    header = {}
    for line in lines[1:]:
        key, separator, value = line.partition(":")
        if not separator:
            break  # The first region name ends the header.
        header[key.strip().lower()] = value.strip()
    # The current format omits default values, and its default is nearest.
    # Headers without even a size come from other exporters. Keep those smooth.
    default = "Nearest" if "size" in header else "Linear"
    names = [v.strip() for v in header.get("filter", default).split(",")]
    return names[0], names[-1], header.get("repeat", "none").lower()


def _combine(files):
    """Concatenate standard atlas pages in memory while preserving each texture's root."""
    pages = []
    textures = []
    sampling = []
    for path, mapped in files:
        chunks = _atlas_pages(path)
        if mapped and len(chunks) != len(mapped):
            raise ValueError(
                f"Atlas {path.name} has {len(chunks)} pages but {len(mapped)} texture mappings"
            )
        for index, chunk in enumerate(chunks):
            lines = chunk.splitlines()
            sampling.append(_sampling(lines))
            texture = mapped[index] if mapped else (path.parent / lines[0].strip()).resolve()
            # Some exporters omit page dimensions, expecting a texture loader
            # to supply them. Our bridge constructs mesh UVs before GL upload.
            if not any(s.strip().startswith("size:") for s in lines[1:3]) and texture.is_file():
                from PIL import Image

                with Image.open(texture) as bitmap:
                    lines.insert(1, f"size: {bitmap.width},{bitmap.height}")
            pages.append("\n".join(lines))
            textures.append(texture)
    return ("\n\n".join(pages) + "\n").encode(), tuple(textures), tuple(sampling)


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
    atlas_text, textures, sampling = _combine(files)
    return Source(data, doc is None, selected, atlas_text, files[0][0].parent, textures, sampling)
