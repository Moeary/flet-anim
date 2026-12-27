"""Build the Live2D bridge from official sources on this machine.

The Cubism Framework is downloaded from Live2D's GitHub repository. Cubism Core
comes from your Cubism SDK for Native or a download from Live2D.
"""

import argparse
import os
import shutil
import sys
import tempfile
import urllib.request
from collections.abc import Callable, Iterator
from pathlib import Path, PurePosixPath

from ..spine.platforms import (
    BuildTarget,
    architecture,
    bridge_record,
    build_errors,
    digest,
    open_archive,
    require_cmake,
)
from . import license
from .runtime import ABI, CORE, core_filename, runtime_home

# Cubism 5 SDK for Native R5
FRAMEWORK = "145155d2c5bdd8d23475cef9cc3ab46d3220190c"
FRAMEWORK_SHA256 = "c502a718f08734e06305bfccfe589fa20570903cc6815874bb11fbb0e372aa62"
FRAMEWORK_URL = f"https://codeload.github.com/Live2D/CubismNativeFramework/zip/{FRAMEWORK}"
SDK_URL = "https://cubism.live2d.com/sdk-native/bin/CubismSdkForNative-5-r.5.zip"
SDK_PAGE = "https://www.live2d.com/en/sdk/download/native/"


def fetch(url: str, target: Path, offline: bool, expected: str | None = None) -> Path:
    if not target.is_file():
        if offline:
            raise FileNotFoundError(f"{target} has not been downloaded yet")
        target.parent.mkdir(parents=True, exist_ok=True)
        print(f"Downloading {url}", flush=True)
        with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
            part = Path(tmp) / "archive.zip"
            with urllib.request.urlopen(url, timeout=120) as src, part.open("wb") as dst:
                shutil.copyfileobj(src, dst, 1024 * 1024)
            if expected and digest(part) != expected:
                raise ValueError(f"Unexpected SHA256 for {url}")
            part.replace(target)
    elif expected and digest(target) != expected:
        raise ValueError(f"{target} is damaged. Delete it and try again")
    return target


def unpack(
    archive: Path, root: Path, select: Callable[[tuple[str, ...]], tuple[str, ...] | None]
) -> None:
    """Extract the members for which select returns a relative target path."""
    with open_archive(archive) as source:
        for member in source.infolist():
            parts = None if member.is_dir() else select(PurePosixPath(member.filename).parts)
            if not parts:
                continue
            target = root.joinpath(*parts)
            if not target.resolve().is_relative_to(root.resolve()):
                raise ValueError("Unexpected archive path")
            target.parent.mkdir(parents=True, exist_ok=True)
            with source.open(member) as src, target.open("xb") as dst:
                shutil.copyfileobj(src, dst)


def _framework_member(parts: tuple[str, ...]) -> tuple[str, ...] | None:
    return parts[1:] if parts[1:2] == ("src",) or parts[1:] == ("LICENSE.md",) else None


def _core_member(parts: tuple[str, ...], name: str = CORE) -> tuple[str, ...] | None:
    # The SDK also contains samples and the Core of every other platform.
    if "Core" not in parts[:2]:
        return None
    inner = parts[parts.index("Core") + 1 :]
    if inner[:1] == ("include",) or inner in (("LICENSE.md",), ("RedistributableFiles.txt",)):
        return inner
    return inner if inner[-1:] == (name,) else None


def _candidates(system: str, machine: str) -> Iterator[str]:
    """Core libraries for an OS and CPU, in SDK layout."""
    if system == "darwin":
        yield "macos"
    elif system == "win32":
        yield f"windows/{'x86_64' if machine == 'x86_64' else machine}"
    else:
        yield f"linux/{machine}"
        yield f"experimental/linux/{machine}"


def find_core(sdk: Path) -> Path:
    """Accept the SDK folder, a folder containing it, or its Core folder."""
    for folder in (sdk, sdk / "Core", *(p / "Core" for p in sorted(sdk.iterdir()) if p.is_dir())):
        header = folder / "include" / "Live2DCubismCore.h"
        if header.is_file():
            if "csmGetRenderOrders" not in header.read_text(encoding="utf-8-sig"):
                raise ValueError(f"Cubism SDK for Native 5-r.5 or newer is required: {SDK_PAGE}")
            return folder
    raise ValueError(
        f"No Core/include/Live2DCubismCore.h in {sdk}. Pass the Cubism SDK for Native "
        f"from {SDK_PAGE}, as a ZIP or extracted"
    )


def core_binary(core: Path, system: str = sys.platform, machine: str | None = None) -> Path:
    cpu = architecture(machine)
    for folder in _candidates(system, cpu):
        if (path := core / "dll" / folder / core_filename(system)).is_file():
            return path
    raise ValueError(f"This SDK has no shared Cubism Core library for {system}/{cpu}")


def _core_provenance(core: Path, library: Path) -> str:
    """Record the exact SDK entry and digest. A private build need not be redistributable."""
    relative = library.relative_to(core).as_posix()
    inventory = core / "RedistributableFiles.txt"
    listed = inventory.is_file() and f"- {relative}" in {
        line.strip() for line in inventory.read_text(encoding="utf-8-sig").splitlines()
    }
    return (
        f"Cubism Core {relative} SHA256 {digest(library)}\n"
        f"Listed in RedistributableFiles.txt: {'yes' if listed else 'no'}\n"
    )


def _install(files: dict[Path, Path]) -> None:
    """Stage next to the targets, so a failed copy never replaces a working runtime."""
    for target, source in files.items():
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=target.parent) as staging:
            copy = Path(staging) / target.name
            shutil.copy2(source, copy)
            copy.replace(target)


def build(
    sdk: Path,
    cache: Path,
    offline: bool,
    jobs: int,
    *,
    target: BuildTarget | None = None,
    home: Path | None = None,
) -> Path:
    target = target or BuildTarget()
    home = home or runtime_home()
    name = core_filename(target.system)
    if not sdk.exists():
        raise FileNotFoundError(f"There is no Cubism SDK at {sdk.absolute()}")
    require_cmake()
    archive = fetch(FRAMEWORK_URL, cache / f"{FRAMEWORK}.zip", offline, FRAMEWORK_SHA256)
    with tempfile.TemporaryDirectory(prefix="flet-live2d-") as tmp:
        root = Path(tmp).resolve()
        framework = root / "framework"
        unpack(archive, framework, _framework_member)
        if sdk.is_file():
            unpack(sdk, root / "core", lambda parts: _core_member(parts, name))
            source = f"SDK archive SHA256 {digest(sdk)}\n"
            (root / "core").mkdir(exist_ok=True)
            core = find_core(root / "core")
        else:
            core = find_core(sdk.resolve(strict=True))
            source = ""
        library = core_binary(core, target.system, target.machine)
        native = Path(__file__).resolve().parent / "native"
        bridge = target.compile(
            native,
            root,
            "flet_cubism",
            jobs,
            f"-DCUBISM_FRAMEWORK={framework.as_posix()}",
            f"-DCUBISM_CORE={core.as_posix()}",
        )
        notices = {"LICENSE.cubism-framework.md": framework / "LICENSE.md"}
        if (core / "LICENSE.md").is_file():
            notices["LICENSE.cubism-core.md"] = core / "LICENSE.md"
        record = bridge_record(native, bridge, notices)
        origin = root / "source.txt"
        origin.write_text(
            f"https://github.com/Live2D/CubismNativeFramework/commit/{FRAMEWORK}\n"
            f"SHA256 {FRAMEWORK_SHA256}\n{source}{_core_provenance(core, library)}"
            f"{record}",
            encoding="utf-8",
        )
        files = {
            **{home / name: path for name, path in notices.items()},
            home / "source.txt": origin,
            home / library.name: library,
            home / f"abi{ABI}" / bridge.name: bridge,
        }
        _install(files)
    return home


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="flet_anim build-live2d",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=license.notice(),
    )
    parser.add_argument(
        "--sdk",
        type=Path,
        default=os.environ.get("CUBISM_SDK"),
        help=f"Official SDK folder or ZIP from {SDK_PAGE}. Defaults to CUBISM_SDK, "
        "then to a download from Live2D",
    )
    parser.add_argument(
        "--accept-license",
        action="store_true",
        help=argparse.SUPPRESS,  # Older scripts supplied this flag. No record is needed.
    )
    parser.add_argument("--jobs", type=int, default=min(os.cpu_count() or 2, 8))
    parser.add_argument("--cache", type=Path, default=runtime_home() / "cache")
    parser.add_argument("--offline", action="store_true", help="Use cached downloads only")
    args = parser.parse_args(argv)
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    print(license.notice(), file=sys.stderr, flush=True)
    sdk = args.sdk
    if sdk is None:
        try:
            sdk = fetch(SDK_URL, args.cache / SDK_URL.rsplit("/", 1)[1], args.offline)
        except OSError as exc:
            # Live2D's server can refuse automated downloads. Leave that to a browser.
            raise SystemExit(
                f"Could not get the Cubism SDK automatically: {exc}\n"
                f"Download it in a browser from {SDK_PAGE} and pass the ZIP with --sdk"
            ) from exc
    with build_errors("Live2D"):
        home = build(Path(sdk).expanduser(), args.cache, args.offline, args.jobs)
        print("Live2D runtime installed at", home)


if __name__ == "__main__":
    main()
