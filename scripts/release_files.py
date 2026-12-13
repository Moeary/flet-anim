"""Single source of distribution names shared by the local packaging commands."""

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
        names.extend(
            str(p.relative_to(ROOT))
            for p in (ROOT / "docs").glob("*")
            if p.suffix in (".md", ".png")
        )
    for name in set(names):
        output = target / name
        output.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / name, output)


def wheel_hashes() -> dict[str, str]:
    import hashlib

    return {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (MAIN_WHEEL, runtime_wheel())
    }
