"""Identify the machine behind a local runtime build. Uses only the stdlib."""

import os
import platform
import struct
import sys
import sysconfig
from pathlib import Path


def architecture(machine=None):
    value = (machine or platform.machine()).lower()
    return {"amd64": "x86_64", "aarch64": "arm64"}.get(value, value)


def deployment_target():
    # Always round the wheel's macOS floor to the ABI's actual major version.
    return os.environ.get("MACOSX_DEPLOYMENT_TARGET", "14.0")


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
