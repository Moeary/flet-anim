"""Identify the machine behind a local runtime build. Uses only the stdlib."""

import os
import platform
import shutil
import struct
import subprocess
import sys
import sysconfig
import zipfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

_COMPILERS = {
    "darwin": "Run xcode-select --install for a compiler.",
    "win32": "Install the C++ build tools of Visual Studio, or MinGW-w64.",
}


def _compiler() -> str:
    return _COMPILERS.get(sys.platform, "Install g++ and make with your package manager.")


def require_cmake() -> None:
    """Ask for the tools before a long download."""
    if not shutil.which("cmake"):
        raise RuntimeError(f"CMake is missing. Install it with pip install cmake. {_compiler()}")


@contextmanager
def build_errors(name: str) -> Iterator[None]:
    """End a build command with a message that helps instead of a traceback."""
    try:
        yield
    except subprocess.CalledProcessError as exc:
        raise SystemExit(
            f"Could not compile the {name} bridge. CMake explains the reason above. "
            f"Without a C++ compiler: {_compiler()}"
        ) from exc
    except (OSError, ValueError, RuntimeError) as exc:
        raise SystemExit(f"Could not build the {name} runtime: {exc}") from exc


def open_archive(path: Path) -> zipfile.ZipFile:
    try:
        return zipfile.ZipFile(path)
    except zipfile.BadZipFile:
        raise ValueError(f"{path} is damaged or not a ZIP file") from None


def architecture(machine=None):
    value = (machine or platform.machine()).lower()
    return {"amd64": "x86_64", "aarch64": "arm64"}.get(value, value)


def deployment_target():
    return os.environ.get("MACOSX_DEPLOYMENT_TARGET") or "14.0"


def native_tag(system=None, machine=None):
    system = system or sys.platform
    arch = architecture(machine)
    if system == "win32" and arch == "x86_64":
        return "win_amd64"
    if system == "darwin" and arch in ("arm64", "x86_64"):
        major = int(deployment_target().split(".")[0])
        if major < 11:
            raise RuntimeError("Set MACOSX_DEPLOYMENT_TARGET to macOS 11 or later")
        return f"macosx_{major}_0_{arch}"
    if system == "linux" and arch in ("arm64", "x86_64"):
        # A local compiler does not establish portability to a manylinux baseline.
        return "linux_" + ("aarch64" if arch == "arm64" else arch)
    raise RuntimeError(f"No native bundle for {system}/{arch} ({sysconfig.get_platform()})")


def check_library(path: Path, system=None, machine=None):
    """Reject binaries accidentally copied from a different OS, CPU or word size."""
    target = system or sys.platform
    arch = architecture(machine)
    with path.open("rb") as stream:
        head = stream.read(64)
        if len(head) != 64:
            raise RuntimeError(f"Truncated runtime: {path}")
        valid = False
        if target == "win32" and head[:2] == b"MZ" and arch == "x86_64":
            stream.seek(struct.unpack_from("<I", head, 60)[0])
            valid = stream.read(6) == b"PE\x00\x00\x64\x86"
        elif target == "linux" and head[:6] == b"\x7fELF\x02\x01":
            valid = struct.unpack_from("<H", head, 18)[0] == {"x86_64": 62, "arm64": 183}.get(arch)
        elif target == "darwin" and head[:4] == b"\xcf\xfa\xed\xfe":
            valid = struct.unpack_from("<I", head, 4)[0] == {
                "x86_64": 0x1000007,
                "arm64": 0x100000C,
            }.get(arch)
        if not valid:
            raise RuntimeError(f"Native runtime {path} is not built for {target}/{arch}")


def macos_minimum(path: Path) -> tuple[int, int, int]:
    """Read the deployment floor of a thin 64-bit macOS Mach-O, without loading it."""
    with path.open("rb") as stream:
        header = stream.read(32)
        if len(header) != 32 or header[:4] != b"\xcf\xfa\xed\xfe":
            raise RuntimeError(f"Expected a thin Mach-O: {path}")
        count, length = struct.unpack_from("<II", header, 16)
        if length > 16 * 1024 * 1024 or count > length // 8:
            raise RuntimeError(f"Invalid Mach-O load commands: {path}")
        commands = stream.read(length)
    offset = 0
    for _ in range(count):
        if offset + 8 > len(commands):
            raise RuntimeError(f"Truncated Mach-O command in {path}")
        cmd, size = struct.unpack_from("<II", commands, offset)
        if size < 8 or offset + size > len(commands):
            raise RuntimeError(f"Invalid Mach-O command size in {path}")
        if cmd == 0x32 and size >= 24:  # LC_BUILD_VERSION
            platform_id, value = struct.unpack_from("<II", commands, offset + 8)
            if platform_id != 1:  # PLATFORM_MACOS
                raise RuntimeError(f"Expected a macOS build: {path}")
        elif cmd == 0x24 and size >= 16:  # LC_VERSION_MIN_MACOSX
            value = struct.unpack_from("<I", commands, offset + 8)[0]
        else:
            offset += size
            continue
        return value >> 16, (value >> 8) & 255, value & 255
    raise RuntimeError(f"Missing macOS deployment version in {path}")


def check_wheel_library(path: Path, tag: str) -> None:
    """Check actual binary architecture and the deployment promise on the wheel."""
    check_library(path)
    if tag.startswith("macosx_"):
        _, major, minor, _ = tag.split("_", 3)
        minimum = macos_minimum(path)
        if minimum > (int(major), int(minor), 0):
            required = ".".join(map(str, minimum))
            raise RuntimeError(
                f"{path.name} needs macOS {required}, newer than {tag}. "
                "Rebuild the native bridges with a consistent MACOSX_DEPLOYMENT_TARGET."
            )
