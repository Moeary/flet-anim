"""Single source of distribution names shared by the local packaging commands."""

import re
import runpy
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"


def _version(base):
    return tomllib.loads((base / "pyproject.toml").read_text(encoding="utf-8"))["project"][
        "version"
    ]


VERSION = _version(ROOT)
if VERSION != _version(ROOT / "runtime"):
    raise RuntimeError("Bump the runtime wheel and the Python package together")

STUDIO = ROOT / "build" / f"desktop-{VERSION}"
MAIN_WHEEL = DIST / f"flet_anim-{VERSION}-py3-none-any.whl"
SDIST = DIST / f"flet_anim-{VERSION}.tar.gz"


def runtime_wheel():
    native_tag = runpy.run_path(str(ROOT / "src/flet_anim/spine/platforms.py"))["native_tag"]
    return DIST / f"flet_anim_spine_runtime-{VERSION}-py3-none-{native_tag()}.whl"


def notices(target: Path, *, include_guides: bool = False) -> None:
    """Keep a human-readable inventory next to local distributions."""
    import shutil

    names = ["THIRD_PARTY.md", "docs/distribution.md"]
    if include_guides:
        names.extend(["README.md", "README.zh-CN.md", "CHANGELOG.md"])
        # Only these source examples are part of the guides. Never collect
        # arbitrary local files or the contents of a model directory.
        names.extend(
            "examples/" + name
            for name in (
                "companion.py",
                "studio.py",
                "pet_panel.py",
                "pet.py",
                "web.py",
                "static_web.py",
                "gallery_check.py",
            )
        )
        names.extend(
            str(p.relative_to(ROOT))
            for p in (ROOT / "docs").glob("*")
            if p.suffix in (".md", ".png")
        )
    for name in set(names):
        output = target / name
        output.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / name, output)
    if include_guides:
        for doc in (target / n for n in names if n.endswith(".md")):
            for href in re.findall(r"\]\(([^)]+)\)", doc.read_text(encoding="utf-8")):
                if href.startswith(("https://", "http://", "mailto:", "#")):
                    continue
                item = (doc.parent / href.split("#", 1)[0]).resolve()
                if not item.is_relative_to(target.resolve()) or not item.is_file():
                    raise ValueError(f"Missing local guide link: {doc.name} -> {href}")


def wheel_hashes() -> dict[str, str]:
    import hashlib

    return {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (MAIN_WHEEL, runtime_wheel())
    }
