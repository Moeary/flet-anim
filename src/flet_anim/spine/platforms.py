"""Identify the machine behind a local runtime build. Uses only the stdlib."""

import hashlib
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
from dataclasses import dataclass, field
from pathlib import Path
from typing import BinaryIO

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


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def bridge_record(native: Path, library: Path, notices: dict[str, Path]) -> str:
    """Tie a build to the exact bridge sources, compiled file and vendor notices."""
    sources = hashlib.sha256()
    for path in sorted(native.rglob("*")):
        if path.name == "CMakeLists.txt" or path.suffix in {".cpp", ".h", ".hpp"}:
            sources.update(f"{path.relative_to(native).as_posix()} {digest(path)}\n".encode())
    lines = [f"Bridge sources SHA256 {sources.hexdigest()}", f"Bridge SHA256 {digest(library)}"]
    for name, path in notices.items():
        if not path.is_file() or not path.stat().st_size:
            raise ValueError(f"Missing or empty notice: {name}")
        lines.append(f"{name} SHA256 {digest(path)}")
    return "\n".join(lines) + "\n"


def architecture(machine=None):
    # Windows can report the host CPU while a 64-bit x86 interpreter runs under
    # emulation on ARM. Follow the interpreter that pip installed the wheel for.
    if machine is None and sys.platform == "win32":
        tag = sysconfig.get_platform().lower()
        if tag == "win32":
            return "x86"
        if tag.startswith("win-"):
            machine = tag[4:]
    value = (machine or platform.machine()).lower()
    return {"amd64": "x86_64", "aarch64": "arm64"}.get(value, value)


def deployment_target():
    return os.environ.get("MACOSX_DEPLOYMENT_TARGET") or "14.0"


@dataclass(frozen=True)
class BuildTarget:
    """Build for the host unless a packager supplies a target toolchain."""

    system: str = sys.platform
    machine: str = field(default_factory=architecture)
    options: tuple[str, ...] = ()

    def library(self, name: str) -> str:
        return name + {"win32": ".dll", "darwin": ".dylib", "linux": ".so"}[self.system]

    def compile(self, native: Path, root: Path, library: str, jobs: int, *definitions: str) -> Path:
        options = list(self.options)
        if not options and os.name == "nt" and not os.getenv("CMAKE_GENERATOR"):
            if shutil.which("mingw32-make"):
                options += ["-G", "MinGW Makefiles"]
        if self.system == "darwin":
            options += [
                f"-DCMAKE_OSX_ARCHITECTURES={self.machine}",
                f"-DCMAKE_OSX_DEPLOYMENT_TARGET={deployment_target()}",
            ]
        out, stage = root / "build", root / "stage"
        subprocess.run(
            [
                "cmake",
                "-S",
                native,
                "-B",
                out,
                *options,
                "-DCMAKE_BUILD_TYPE=Release",
                *definitions,
            ],
            check=True,
        )
        subprocess.run(
            ["cmake", "--build", out, "--config", "Release", "--parallel", str(jobs)], check=True
        )
        subprocess.run(
            ["cmake", "--install", out, "--config", "Release", "--prefix", stage], check=True
        )
        path = stage / self.library(library)
        check_library(path, self.system, self.machine)
        return path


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


def _mac_slice(stream: BinaryIO, arch: str) -> int:
    """Position at the requested thin Mach-O, including inside a universal Core."""
    cpu = {"x86_64": 0x1000007, "arm64": 0x100000C}.get(arch)
    header = stream.read(8)
    size = os.fstat(stream.fileno()).st_size
    start, length = 0, size
    if header[:4] in (b"\xca\xfe\xba\xbe", b"\xca\xfe\xba\xbf") and len(header) == 8:
        count = struct.unpack_from(">I", header, 4)[0]
        entry = struct.Struct(">IIIII" if header[3] == 0xBE else ">IIQQII")
        if not 1 <= count <= 64:
            return 0
        for _ in range(count):
            raw = stream.read(entry.size)
            if len(raw) != entry.size:
                return 0
            kind, _, start, length, *_ = entry.unpack(raw)
            if kind == cpu:
                if start < 8 + count * entry.size or start + length > size:
                    return 0
                stream.seek(start)
                header = stream.read(8)
                break
        else:
            return 0
    if len(header) != 8 or struct.unpack("<II", header) != (0xFEEDFACF, cpu):
        return 0
    stream.seek(start)
    return length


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
        elif target == "darwin":
            stream.seek(0)
            valid = _mac_slice(stream, arch) >= 64
        if not valid:
            raise RuntimeError(f"Native runtime {path} is not built for {target}/{arch}")


def macos_minimum(path: Path, machine: str | None = None) -> tuple[int, int, int]:
    """Read the deployment floor for this CPU without loading the library."""
    with path.open("rb") as stream:
        arch = architecture(machine)
        size = _mac_slice(stream, arch)
        if size < 32:
            raise RuntimeError(f"Missing or invalid Mach-O for {arch}: {path}")
        header = stream.read(32)
        count, length = struct.unpack_from("<II", header, 16)
        if length > size - 32:
            raise RuntimeError(f"Invalid Mach-O command size beyond the current slice: {path}")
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


def check_wheel_library(
    path: Path, tag: str, *, system: str | None = None, machine: str | None = None
) -> None:
    """Check actual binary architecture and the deployment promise on the wheel."""
    check_library(path, system, machine)
    if tag.startswith("macosx_"):
        _, major, minor, _ = tag.split("_", 3)
        minimum = macos_minimum(path, machine)
        if minimum > (int(major), int(minor), 0):
            required = ".".join(map(str, minimum))
            raise RuntimeError(
                f"{path.name} needs macOS {required}, newer than {tag}. "
                "Rebuild the native bridges with a consistent MACOSX_DEPLOYMENT_TARGET."
            )
