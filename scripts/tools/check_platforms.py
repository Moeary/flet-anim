"""Check platform packages and actual pip selection, optionally stage the verified wheels."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from urllib.parse import unquote, urlsplit

from build_desktop import audit_linux, check_wheel, install_notes, payload, wheel_path
from build_platforms import TARGETS, layout, targets
from check_pypi import INFO, check_metadata, check_record
from hatchling.builders.wheel import WheelBuilder
from release_files import MAIN_WHEEL, ROOT

from flet_anim.spine.platforms import digest


def verify(name: str) -> tuple[str, Path]:
    build = layout(name)
    path = wheel_path(build)
    platform = build.tag.removeprefix("py3-none-")
    if platform.startswith("linux_"):
        raise ValueError("Local Linux builds cannot be staged for PyPI")
    if not path.is_file() or path.is_symlink():
        raise ValueError(f"Missing platform wheel: {path}")
    if path.with_suffix(".whl.sha256").read_text("ascii") != f"{digest(path)}  {path.name}\n":
        raise ValueError(f"Checksum mismatch: {path.name}")
    if path.with_suffix(".md").read_text("utf8") != install_notes(path):
        raise ValueError(f"Outdated install guide: {path.name}")
    check_wheel(path, payload(build.tag, build), build)
    if platform.startswith("manylinux_"):
        audit_linux(path)
    return platform, path


def resolve(directory: Path, platform: str, python: str, expected: Path) -> None:
    """Exercise pip itself, including the preference over the same-version portable wheel."""
    result = subprocess.run(
        [
            sys.executable,
            "-I",
            "-m",
            "pip",
            "--isolated",
            "install",
            "--dry-run",
            "--ignore-installed",
            "--no-index",
            "--no-deps",
            "--only-binary=:all:",
            "--find-links",
            str(directory),
            "--platform",
            platform,
            "--python-version",
            python,
            "--report",
            "-",
            "-q",
            "flet-anim",
        ],
        capture_output=True,
        encoding="utf8",
        env=dict(os.environ, PIP_CONFIG_FILE=os.devnull),
    )
    if result.returncode:
        raise ValueError(f"pip could not resolve flet-anim on {platform}: {result.stderr}")
    (item,) = json.loads(result.stdout)["install"]
    selected = Path(unquote(urlsplit(item["download_info"]["url"]).path)).name
    if selected != expected.name:
        raise ValueError(f"Python {python} on {platform}: expected {expected.name}, got {selected}")


def bundle(path: Path, wheels: list[Path]) -> None:
    """One movable directory of wheels. No SDK, dependency cache or personal models."""
    guide = path.with_suffix(".md")
    checksum = path.with_suffix(".zip.sha256")
    if path.suffix != ".zip" or any(
        item.exists() or item.is_symlink() for item in (path, guide, checksum)
    ):
        raise ValueError(f"Choose a new .zip path: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    files = {name: (ROOT / name).read_bytes() for name in ("LICENSE", "THIRD_PARTY.md")}
    files["README.md"] = install_notes().encode("utf8")
    for wheel in wheels:
        files[wheel.name] = wheel.read_bytes()
    files["SHA256SUMS"] = "".join(
        f"{hashlib.sha256(data).hexdigest()}  {name}\n" for name, data in sorted(files.items())
    ).encode("ascii")
    with tempfile.TemporaryDirectory(dir=path.parent) as folder:
        output = Path(folder) / path.name
        with zipfile.ZipFile(output, "w") as archive:
            for name, data in sorted(files.items()):
                info = zipfile.ZipInfo(name)
                info.create_system = 3
                info.external_attr = 0o100644 << 16
                archive.writestr(info, data)
        with zipfile.ZipFile(output) as archive:
            if archive.testzip() or set(archive.namelist()) != set(files):
                raise ValueError(f"Invalid desktop archive: {path}")
        sha = digest(output)
        # The pre-download notice must also be available outside the ZIP.
        (output.parent / guide.name).write_bytes(files["README.md"])
        (output.parent / checksum.name).write_bytes(f"{sha}  {path.name}\n".encode())
        for target in (guide, checksum, path):
            (output.parent / target.name).replace(target)
    print(f"Local wheel directory: {path} (SHA256 {sha})")


def check(names: list[str], stage: Path | None = None, archive_path: Path | None = None) -> None:
    if stage is not None and stage.exists():
        raise ValueError(f"Choose a new staging directory: {stage}")
    if stage and archive_path and archive_path.resolve().is_relative_to(stage.resolve()):
        raise ValueError("Keep the local ZIP outside the wheel staging directory")
    with tempfile.TemporaryDirectory(prefix="flet-anim-candidates-") as tmp:
        directory = Path(tmp)
        (built,) = WheelBuilder(str(ROOT)).build(directory=tmp)
        portable = Path(built)
        if portable.name != MAIN_WHEEL.name:
            raise ValueError(f"Unexpected portable wheel: {portable.name}")
        with zipfile.ZipFile(portable) as archive:
            check_record(archive)
            check_metadata(archive.read(f"{INFO}/METADATA"))
        wheels = dict(verify(name) for name in names)
        if len(wheels) != len(names):
            raise ValueError("Different targets produced the same platform tag")
        for wheel in wheels.values():
            shutil.copyfile(wheel, directory / wheel.name)
        for platform, wheel in wheels.items():
            for python in ("3.11", "3.12", "3.13", "3.14"):
                resolve(directory, platform, python, wheel)
            print(f"pip chose {wheel.name} on Python 3.11–3.14", flush=True)
        for platform in (
            "win32",
            "win_arm64",
            "manylinux_2_27_x86_64",
            "manylinux_2_27_aarch64",
            "musllinux_1_2_x86_64",
            "musllinux_1_2_aarch64",
            "linux_armv7l",
        ):
            resolve(directory, platform, "3.13", portable)
        print("Unsupported targets selected the portable wheel.")
        if archive_path is not None:
            bundle(archive_path, [directory / item.name for item in wheels.values()])
        if stage is not None:
            stage.mkdir(parents=True)
            for wheel in wheels.values():
                shutil.copyfile(directory / wheel.name, stage / wheel.name)
            print(f"Staged {len(wheels)} checked platform wheels in {stage}. No upload.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", action="append", choices=TARGETS)
    parser.add_argument("--stage", type=Path, help="Copy only checked wheels to a new directory.")
    parser.add_argument("--bundle", type=Path, help="Zip the checked wheels for a local install.")
    args = parser.parse_args()
    try:
        check(targets(args.target), args.stage, args.bundle)
    except (ValueError, RuntimeError, OSError, zipfile.BadZipFile) as exc:
        raise SystemExit(str(exc)) from exc


if __name__ == "__main__":
    main()
