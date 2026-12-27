"""Opt-in, hash-checked local build. Neither importing nor mounting downloads code."""

import argparse
import os
import shutil
import sys
import tempfile
import urllib.request
from pathlib import Path, PurePosixPath

from .platforms import (
    BuildTarget,
    bridge_record,
    build_errors,
    digest,
    open_archive,
    require_cmake,
)
from .runtime import ABI, NOTICE, PINS, runtime_home


def fetch(family: str, cache: Path, offline: bool) -> Path:
    commit, expected = PINS[family]
    archive = cache / f"{commit}.zip"
    if not archive.is_file():
        if offline:
            raise FileNotFoundError(f"{archive} has not been downloaded yet")
        cache.mkdir(parents=True, exist_ok=True)
        url = f"https://codeload.github.com/EsotericSoftware/spine-runtimes/zip/{commit}"
        print(f"Downloading {url}", flush=True)
        with tempfile.TemporaryDirectory(dir=cache) as tmp:
            part = Path(tmp) / "source.zip"
            with urllib.request.urlopen(url, timeout=120) as src, part.open("wb") as dst:
                shutil.copyfileobj(src, dst, 1024 * 1024)
            if digest(part) != expected:
                raise ValueError(f"Unexpected SHA256 for {url}")
            part.replace(archive)
    elif digest(archive) != expected:
        raise ValueError(f"{archive} is damaged. Delete it and try again")
    return archive


def unpack(archive: Path, root: Path) -> None:
    """Only materialize the runtime source and its notice, never sample assets."""
    with open_archive(archive) as z:
        for member in z.infolist():
            if member.is_dir():
                continue
            parts = PurePosixPath(member.filename).parts[1:]
            if parts == ("LICENSE",):
                target = root / "LICENSE.spine-runtimes"
            elif parts[:2] == ("spine-cpp", "spine-cpp") and parts[2:3] in (("include",), ("src",)):
                target = root.joinpath(*parts[2:])
            elif parts[:1] == ("spine-cpp",) and parts[1:2] in (("include",), ("src",)):
                target = root.joinpath(*parts[1:])  # Spine 4.3 dropped the nested folder.
            else:
                continue
            if not target.resolve().is_relative_to(root.resolve()):
                raise ValueError("Unexpected archive path")
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(member) as src, target.open("xb") as dst:
                shutil.copyfileobj(src, dst)
    if not (root / "LICENSE.spine-runtimes").is_file():
        raise ValueError("Missing Spine runtime notice")


def build(
    family: str,
    cache: Path,
    offline: bool,
    jobs: int,
    *,
    target: BuildTarget | None = None,
    home: Path | None = None,
) -> Path:
    target = target or BuildTarget()
    dest = (home or runtime_home()) / f"abi{ABI}" / family
    require_cmake()
    archive = fetch(family, cache, offline)
    native = Path(__file__).resolve().parent / "native"
    dest.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="flet-spine-") as tmp:
        root = Path(tmp)
        src = root / "source"
        unpack(archive, src)
        bridge = target.compile(
            native,
            root,
            "flet_spine",
            jobs,
            f"-DFAMILY={family.replace('.', '')}",
            f"-DSPINE_ROOT={src.as_posix()}",
        )
        notice = src / "LICENSE.spine-runtimes"
        record = bridge_record(native, bridge, {notice.name: notice})
        shutil.copy2(notice, dest)
        (dest / "source.txt").write_text(
            f"https://github.com/EsotericSoftware/spine-runtimes/commit/{PINS[family][0]}\n"
            f"SHA256 {PINS[family][1]}\n{record}",
            encoding="utf-8",
        )
        with tempfile.TemporaryDirectory(dir=dest) as staging:
            output = Path(staging) / bridge.name
            shutil.copy2(bridge, output)
            output.replace(dest / bridge.name)
    return dest / bridge.name


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="flet_anim build-spine", description=__doc__, epilog=NOTICE
    )
    parser.add_argument("family", choices=[*PINS, "all"])
    parser.add_argument("--cache", type=Path, default=runtime_home() / "cache")
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--jobs", type=int, default=min(os.cpu_count() or 2, 8))
    args = parser.parse_args(argv)
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    print(NOTICE, file=sys.stderr, flush=True)
    for family in PINS if args.family == "all" else [args.family]:
        with build_errors(f"Spine {family}"):
            print(build(family, args.cache, args.offline, args.jobs))


if __name__ == "__main__":
    main()
