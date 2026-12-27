"""Build the installable platform wheels, including cross builds, without publishing."""

import argparse
import os
import shutil
import sys
from pathlib import Path

from build_desktop import DesktopBuild, assemble
from release_files import ROOT

from flet_anim.live2d import build as cubism
from flet_anim.live2d import license as terms
from flet_anim.live2d import runtime as live2d
from flet_anim.spine import build as skeleton
from flet_anim.spine import runtime as spine
from flet_anim.spine.platforms import BuildTarget, build_errors

TARGETS = {
    "win_amd64": ("win32", "x86_64"),
    "linux_x86_64": ("linux", "x86_64"),
    "linux_aarch64": ("linux", "arm64"),
    "macosx_arm64": ("darwin", "arm64"),
    "macosx_x86_64": ("darwin", "x86_64"),
}
OUTPUT = ROOT / ".native" / "desktop"


def targets(requested: list[str] | None) -> list[str]:
    if requested:
        return list(dict.fromkeys(requested))
    return [
        key
        for key, (system, _) in TARGETS.items()
        if sys.platform == "darwin" or system != "darwin"
    ]


def toolchain(name: str) -> BuildTarget:
    """CMake uses Xcode for either Mac architecture and Zig for Windows and glibc."""
    system, arch = TARGETS[name]
    if system == "darwin":
        if sys.platform != "darwin":
            raise ValueError("Use a macOS build machine with the Apple SDK for macOS wheels")
        return BuildTarget(system, arch)
    import ziglang

    zig = Path(ziglang.__file__).parent / ("zig.exe" if os.name == "nt" else "zig")
    if not zig.is_file() or not shutil.which("ninja"):
        raise RuntimeError("The platform build needs ziglang and Ninja")
    cpu = "aarch64" if arch == "arm64" else arch
    triple = f"{cpu}-windows-gnu" if system == "win32" else f"{cpu}-linux-gnu.2.28"
    return BuildTarget(
        system,
        arch,
        (
            "-G",
            "Ninja",
            "-DCMAKE_SYSTEM_NAME=" + ("Windows" if system == "win32" else "Linux"),
            f"-DCMAKE_SYSTEM_PROCESSOR={cpu}",
            f"-DCMAKE_CXX_COMPILER={zig.as_posix()}",
            f"-DCMAKE_CXX_COMPILER_ARG1=c++ -target {triple}",
            "-DCMAKE_TRY_COMPILE_TARGET_TYPE=STATIC_LIBRARY",
            "-DCMAKE_SHARED_LINKER_FLAGS=-s",
        ),
    )


def compile_runtimes(name: str, sdk: Path, jobs: int, offline: bool) -> None:
    target = toolchain(name)
    base = OUTPUT / name
    print(f"Building {name} from verified upstream inputs", flush=True)
    with build_errors("Live2D"):
        cubism.build(
            sdk,
            live2d.runtime_home() / "cache",
            offline,
            jobs,
            target=target,
            home=base / "cubism",
        )
    for family in spine.PINS:
        with build_errors(f"Spine {family}"):
            skeleton.build(
                family,
                spine.runtime_home() / "cache",
                offline,
                jobs,
                target=target,
                home=base / "spine",
            )


def layout(name: str) -> DesktopBuild:
    system, arch = TARGETS[name]
    base = OUTPUT / name
    return DesktopBuild(
        BuildTarget(system, arch), base / "spine", base / "cubism", zig=system != "darwin"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", action="append", choices=TARGETS, help="Repeat for a subset.")
    parser.add_argument("--sdk", type=Path, default=os.getenv("CUBISM_SDK"))
    parser.add_argument("--offline", action="store_true", help="Use the verified source caches")
    parser.add_argument("--reuse", action="store_true", help="Repackage verified previous builds")
    parser.add_argument("--jobs", type=int, default=min(os.cpu_count() or 2, 6))
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    if not args.reuse and not args.sdk:
        parser.error("Supply the Cubism SDK for Native with --sdk or CUBISM_SDK")
    print(terms.notice(), spine.NOTICE, sep="\n\n", file=sys.stderr, flush=True)
    for name in targets(args.target):
        try:
            if not args.reuse:
                compile_runtimes(name, args.sdk.expanduser().resolve(), args.jobs, args.offline)
            assemble(layout(name))
        except (OSError, ValueError, RuntimeError) as exc:
            raise SystemExit(f"{name}: {exc}") from exc
    print("Review THIRD_PARTY.md before sharing. Nothing was uploaded.")


if __name__ == "__main__":
    main()
