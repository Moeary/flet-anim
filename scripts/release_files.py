"""Single source of distribution names shared by the local packaging commands."""

import re
import runpy
import tomllib
import zipfile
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


def verify_studio_payload(output: Path) -> None:
    """Detect stale Flet build caches, including rebuilds with unchanged versions."""
    site = output / "site-packages"
    for package, wheel in (("flet_anim", MAIN_WHEEL), ("flet_anim_spine_runtime", runtime_wheel())):
        with zipfile.ZipFile(wheel) as archive:
            expected = {
                name
                for name in archive.namelist()
                if name.startswith(package + "/") and not name.endswith("/")
            }
            # Flutter's Python packager strips development files from applications.
            shipped = {
                p.relative_to(site).as_posix()
                for p in (site / package).rglob("*")
                if p.is_file() and "__pycache__" not in p.parts
            }
            missing = {
                name for name in expected - shipped if not name.endswith(("/py.typed", ".cpp"))
            }
            if missing or shipped - expected:
                raise RuntimeError(
                    f"Unexpected Studio package inventory: {sorted(missing | (shipped - expected))}"
                )
            for name in sorted(shipped):
                if (site / name).read_bytes() != archive.read(name):
                    raise RuntimeError(f"Studio payload differs from the checked wheel: {name}")
    for origin in (
        "examples/studio.py",
        "examples/pet_panel.py",
        "examples/gallery_check.py",
        "scripts/check_pet.py",
        "scripts/desktop_smoke.py",
    ):
        if (output / "app" / Path(origin).name).read_bytes() != (ROOT / origin).read_bytes():
            raise RuntimeError(
                f"Studio bundles an outdated copy of {origin}. Rebuild the application."
            )


def wheel_hashes() -> dict[str, str]:
    import hashlib

    return {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (MAIN_WHEEL, runtime_wheel())
    }
