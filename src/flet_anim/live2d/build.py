"""Build the Live2D bridge from official sources on this machine.

The Cubism Framework is downloaded from Live2D's GitHub repository. Cubism Core
is proprietary: take it from a Cubism SDK for Native that you downloaded, or let
this command download one from Live2D. Both need your consent to the agreements
below, which is asked for once.
Nothing proprietary goes into FletAnim packages.
"""

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from collections.abc import Callable, Iterator
from pathlib import Path, PurePosixPath

from ..spine.platforms import (
    architecture,
    build_errors,
    check_library,
    deployment_target,
    open_archive,
    require_cmake,
)
from . import license
from .runtime import ABI, CORE, LIBRARY, runtime_home

# Cubism 5 SDK for Native R5
FRAMEWORK = "145155d2c5bdd8d23475cef9cc3ab46d3220190c"
FRAMEWORK_SHA256 = "c502a718f08734e06305bfccfe589fa20570903cc6815874bb11fbb0e372aa62"
FRAMEWORK_URL = f"https://codeload.github.com/Live2D/CubismNativeFramework/zip/{FRAMEWORK}"
SDK_URL = "https://cubism.live2d.com/sdk-native/bin/CubismSdkForNative-5-r.5.zip"
SDK_PAGE = "https://www.live2d.com/en/sdk/download/native/"


def _digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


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
            if expected and _digest(part) != expected:
                raise ValueError(f"Unexpected SHA256 for {url}")
            part.replace(target)
    elif expected and _digest(target) != expected:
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


def _core_member(parts: tuple[str, ...]) -> tuple[str, ...] | None:
    # The SDK also contains samples and the Core of every other platform.
    if "Core" not in parts[:2]:
        return None
    inner = parts[parts.index("Core") + 1 :]
    if inner[:1] == ("include",) or inner in (("LICENSE.md",), ("CHANGELOG.md",)):
        return inner
    return inner if inner[-1:] == (CORE,) else None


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
        if (path := core / "dll" / folder / CORE).is_file():
            return path
    raise ValueError(f"This SDK has no shared Cubism Core library for {system}/{cpu}")


def compile_bridge(framework: Path, core: Path, root: Path, jobs: int) -> Path:
    options = []
    if not os.getenv("CMAKE_GENERATOR") and os.name == "nt" and shutil.which("mingw32-make"):
        options = ["-G", "MinGW Makefiles"]
    if sys.platform == "darwin":
        options += [
            f"-DCMAKE_OSX_ARCHITECTURES={architecture()}",
            f"-DCMAKE_OSX_DEPLOYMENT_TARGET={deployment_target()}",
        ]
    out, stage = root / "build", root / "stage"
    native = Path(__file__).resolve().parent / "native"
    configure: list[str | Path] = [
        "cmake",
        "-S",
        native,
        "-B",
        out,
        *options,
        "-DCMAKE_BUILD_TYPE=Release",
    ]
    configure += [
        f"-DCUBISM_FRAMEWORK={framework.as_posix()}",
        f"-DCUBISM_CORE={core.as_posix()}",
    ]
    subprocess.run(configure, check=True)
    subprocess.run(
        ["cmake", "--build", out, "--config", "Release", "--parallel", str(jobs)], check=True
    )
    subprocess.run(
        ["cmake", "--install", out, "--config", "Release", "--prefix", stage], check=True
    )
    check_library(stage / LIBRARY)
    return stage / LIBRARY


def _install(files: dict[Path, Path]) -> None:
    """Stage next to the targets, so a failed copy never replaces a working runtime."""
    for target, source in files.items():
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=target.parent) as staging:
            copy = Path(staging) / target.name
            shutil.copy2(source, copy)
            copy.replace(target)


def build(sdk: Path, cache: Path, offline: bool, jobs: int) -> Path:
    home = runtime_home()
    if not sdk.exists():
        raise FileNotFoundError(f"There is no Cubism SDK at {sdk.absolute()}")
    require_cmake()
    archive = fetch(FRAMEWORK_URL, cache / f"{FRAMEWORK}.zip", offline, FRAMEWORK_SHA256)
    with tempfile.TemporaryDirectory(prefix="flet-live2d-") as tmp:
        root = Path(tmp).resolve()
        framework = root / "framework"
        unpack(archive, framework, _framework_member)
        if sdk.is_file():
            unpack(sdk, root / "core", _core_member)
            source = f"{sdk.name} SHA256 {_digest(sdk)}"
            (root / "core").mkdir(exist_ok=True)
            core = find_core(root / "core")
        else:
            core = find_core(sdk.resolve(strict=True))
            source = f"{CORE} SHA256 {_digest(core_binary(core))}"
        library = core_binary(core)
        bridge = compile_bridge(framework, core, root, jobs)
        origin = root / "source.txt"
        origin.write_text(
            f"https://github.com/Live2D/CubismNativeFramework/commit/{FRAMEWORK}\n"
            f"SHA256 {FRAMEWORK_SHA256}\nCubism Core from {source}\n",
            encoding="utf-8",
        )
        files = {
            home / "LICENSE.cubism-framework.md": framework / "LICENSE.md",
            home / "source.txt": origin,
            home / CORE: library,
            home / f"abi{ABI}" / LIBRARY: bridge,
        }
        if (core / "LICENSE.md").is_file():
            files[home / "LICENSE.cubism-core.md"] = core / "LICENSE.md"
        _install(files)
    return home


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="flet_anim build-live2d",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Agreements:\n  " + "\n  ".join(license.AGREEMENTS.values()),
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
        help="Accept the agreements below without a prompt. Only for your own use of them",
    )
    parser.add_argument("--jobs", type=int, default=min(os.cpu_count() or 2, 8))
    parser.add_argument("--cache", type=Path, default=runtime_home() / "cache")
    parser.add_argument("--offline", action="store_true", help="Use cached downloads only")
    args = parser.parse_args(argv)
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    # Live2D treats downloading, installing and using its software as acceptance,
    # so this comes before all of them.
    if args.accept_license:
        license.accept()
    elif not license.accepted():
        if not sys.stdin.isatty():
            parser.error("Accept the Live2D agreements in a terminal first, or --accept-license")
        if not license.ask():
            raise SystemExit("Live2D was not installed. The agreements were not accepted.")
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
