"""Inspect and stage only the portable sdist and wheel. No uploads or credentials."""

import base64
import csv
import hashlib
import io
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from email.parser import BytesParser
from pathlib import Path

from packaging.requirements import Requirement
from release_files import DIST, MAIN_WHEEL, NATIVE_SOURCES, ROOT, SDIST, VERSION

NAME = f"flet_anim-{VERSION}"
INFO = f"{NAME}.dist-info"
INFO_FILES = ("METADATA", "RECORD", "WHEEL", "entry_points.txt", "licenses/LICENSE")


def check_record(archive: zipfile.ZipFile) -> None:
    """Reject missing files, duplicate destinations and mismatched RECORD checksums."""
    entries = archive.namelist()
    if len(entries) != len(set(entries)):
        raise ValueError("Duplicate wheel member")
    record = f"{INFO}/RECORD"
    rows = csv.reader(io.StringIO(archive.read(record).decode("utf8")))
    seen = set()
    for name, digest, size in rows:
        if name in seen:
            raise ValueError(f"Duplicate RECORD entry: {name}")
        seen.add(name)
        if name == record:
            if digest or size:
                raise ValueError("Unexpected self-hash for RECORD")
            continue
        payload = archive.read(name)
        sha = base64.urlsafe_b64encode(hashlib.sha256(payload).digest()).decode().rstrip("=")
        if digest != f"sha256={sha}" or size != str(len(payload)):
            raise ValueError(f"Invalid RECORD entry: {name}")
    if seen != set(entries):
        raise ValueError("Wheel RECORD does not cover all files")


def check_metadata(data: bytes):
    info = BytesParser().parsebytes(data)
    if info["Name"] != "flet-anim" or info["Version"] != VERSION:
        raise ValueError("Unexpected package name or version")
    extras = {"all", "live2d", "spine", "rive", "lottie", "wallpaper"}
    if set(info.get_all("Provides-Extra", [])) != extras:
        raise ValueError("Unexpected optional feature set")
    if info["License-Expression"] != "Apache-2.0" or info.get_all("License-File") != ["LICENSE"]:
        raise ValueError("Unexpected license metadata")
    requirements = [Requirement(r) for r in info.get_all("Requires-Dist", [])]
    if any(r.url for r in requirements):
        raise ValueError("Direct URL in package requirements")
    for system in ("win32", "linux", "darwin"):
        base = {
            r.name.lower()
            for r in requirements
            if r.marker is None or r.marker.evaluate({"sys_platform": system, "extra": ""})
        }
        if base != {"flet", "pillow"}:
            raise ValueError(f"Unexpected base dependencies on {system}: {base}")
        wallpaper = {
            r.name.lower()
            for r in requirements
            if r.marker is None or r.marker.evaluate({"sys_platform": system, "extra": "wallpaper"})
        }
        expected = {"pyobjc-framework-cocoa"} if system == "darwin" else set()
        if wallpaper - base != expected:
            raise ValueError(f"Unexpected wallpaper requirements on {system}: {wallpaper - base}")
    if info.get_payload(decode=True).strip() != (ROOT / "PYPI.md").read_bytes().strip():
        raise ValueError("Package description is stale")
    return info


def package_sources() -> dict[str, Path]:
    """Common Python and native sources shared by portable and platform wheels."""
    files = {
        p.relative_to(ROOT / "src").as_posix(): p
        for p in (ROOT / "src/flet_anim").rglob("*")
        if p.is_file()
        and (p.suffix == ".py" or p.name == "py.typed")
        and not {"native", "_samples", "_runtimes"}.intersection(p.relative_to(ROOT / "src").parts)
    }
    for name in ("flet_anim/_examples.json", "flet_anim/_pyinstaller/rthooks.dat", *NATIVE_SOURCES):
        files[name] = ROOT / "src" / name
    return files


def check_pair(wheel: Path, sdist: Path) -> None:
    """The installed sources and metadata must reflect the same checkout."""
    files = package_sources()
    expected = {f"src/{n}": p for n, p in files.items()}
    for name in ("THIRD_PARTY.md", "docs/project/distribution.md"):
        files["flet_anim/" + name] = ROOT / name
        expected[name] = ROOT / name
    for name in ("CHANGELOG.md", "LICENSE", "PYPI.md", "pyproject.toml", ".gitignore"):
        expected[name] = ROOT / name
    with zipfile.ZipFile(wheel) as archive:
        check_record(archive)
        metadata = {f"{INFO}/{p}" for p in INFO_FILES}
        if set(archive.namelist()) != set(files) | metadata:
            raise ValueError("Unexpected portable wheel payload")
        tags = BytesParser().parsebytes(archive.read(f"{INFO}/WHEEL"))
        if tags.get_all("Tag") != ["py3-none-any"] or tags["Root-Is-Purelib"] != "true":
            raise ValueError("Wheel must be portable")
        for name, path in files.items():
            if archive.read(name) != path.read_bytes():
                raise ValueError(f"Wheel source does not match {name}")
        if archive.read(f"{INFO}/licenses/LICENSE") != (ROOT / "LICENSE").read_bytes():
            raise ValueError("Wheel license does not match the checkout")
        raw = archive.read(f"{INFO}/METADATA")
        check_metadata(raw)
    with tarfile.open(sdist) as archive:
        entries = archive.getmembers()
        names = {f"{NAME}/{key}" for key in (*expected, "PKG-INFO")}
        if (
            any(not m.isfile() for m in entries)
            or len(entries) != len(names)
            or set(archive.getnames()) != names
        ):
            raise ValueError("Unexpected source distribution payload")
        for name in names:
            rel = name.split("/", 1)[1]
            data = raw if rel == "PKG-INFO" else expected[rel].read_bytes()
            stream = archive.extractfile(name)
            if stream is None or stream.read() != data:
                raise ValueError(f"Source distribution mismatch: {rel}")


def stage() -> None:
    target = DIST / "pypi" / VERSION
    if target.resolve() != DIST.resolve() / "pypi" / VERSION or target.parent.parent != DIST:
        raise ValueError("Unexpected preview destination")
    target.parent.mkdir(parents=True, exist_ok=True)
    allowed = {MAIN_WHEEL.name, SDIST.name}
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        pending = Path(tmp)
        wheel = Path(shutil.copy2(MAIN_WHEEL, pending))
        sdist = Path(shutil.copy2(SDIST, pending))
        check_pair(wheel, sdist)
        subprocess.run(
            [sys.executable, "-m", "twine", "check", "--strict", wheel, sdist], check=True
        )
        target.mkdir(exist_ok=True)
        if any(
            item.name not in allowed or not item.is_file() or item.is_symlink()
            for item in target.iterdir()
        ):
            raise ValueError(f"Unexpected files in {target}. Existing files left untouched.")
        for item in (wheel, sdist):
            item.replace(target / item.name)
    print(f"Checked PyPI files, nothing uploaded: {target}")


if __name__ == "__main__":
    subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "scripts/tools/test_pypi.py"], cwd=ROOT, check=True
    )
    stage()
