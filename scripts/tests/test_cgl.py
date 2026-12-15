"""Check CGL's context fallback and release rules, even on non-Apple hosts."""

import ctypes as c
from types import SimpleNamespace

import pytest

from flet_anim.core import _cgl


class CGL:
    def __init__(self):
        self.requests = []
        self.released = []
        self.current = 7

    def CGLChoosePixelFormat(self, attrs, out, count):
        self.requests.append(tuple(attrs))
        if len(self.requests) == 1:
            return 10002
        c.cast(out, c.POINTER(c.c_void_p))[0] = 15
        c.cast(count, c.POINTER(c.c_int))[0] = 1
        return 0

    def CGLCreateContext(self, fmt, share, out):
        assert fmt.value == 15 and share is None
        c.cast(out, c.POINTER(c.c_void_p))[0] = 23
        return 0

    def CGLGetCurrentContext(self):
        return self.current

    def CGLSetCurrentContext(self, value):
        self.current = getattr(value, "value", value)
        return 0

    def CGLReleasePixelFormat(self, fmt):
        self.released.append(fmt.value)

    def CGLReleaseContext(self, context):
        self.released.append(context.value)


@pytest.mark.parametrize("legacy", [True, False])
def test_cgl_offscreen_fallback_and_release(monkeypatch, legacy):
    api = CGL()
    monkeypatch.setattr(_cgl, "_load", lambda: api)
    with pytest.raises(ValueError, match="drawing"), _cgl.current_context(legacy=legacy):
        assert api.current == 23 and api.released == [15]
        raise ValueError("drawing failed")
    profile = 0x1000 if legacy else 0x4100
    assert api.requests == [(99, profile, 73, 96, 0), (99, profile, 0)]
    assert api.current == 7 and api.released == [15, 23]


def test_cgl_all_formats_rejected(monkeypatch):
    api = CGL()
    monkeypatch.setattr(_cgl, "_load", lambda: api)
    monkeypatch.setattr(api, "CGLCreateContext", lambda *_: 10004)
    with pytest.raises(RuntimeError, match="context 10004"), _cgl.current_context(legacy=True):
        pytest.fail("context should have failed")
    assert api.released == [15, 15]
    assert api.current == 7


@pytest.mark.parametrize("cpu,arch", [(0x100000C, "arm64"), (0x1000007, "x86_64")])
def test_runtime_wheel_rejects_too_new_macos_binaries(tmp_path, monkeypatch, cpu, arch):
    import struct

    from flet_anim.spine import platforms

    path = tmp_path / "flet_spine.dylib"
    monkeypatch.setattr(platforms, "sys", SimpleNamespace(platform="darwin"))
    monkeypatch.setattr(platforms, "platform", SimpleNamespace(machine=lambda: arch))
    header = struct.pack("<8I", 0xFEEDFACF, cpu, 0, 6, 1, 24, 0, 0)
    load = struct.pack("<6I", 0x32, 24, 1, 26 << 16, 26 << 16, 0)
    path.write_bytes(header + load + bytes(24))
    assert platforms.macos_minimum(path) == (26, 0, 0)
    with pytest.raises(RuntimeError, match="needs macOS"):
        platforms.check_wheel_library(path, f"macosx_14_0_{arch}")
    platforms.check_wheel_library(path, f"macosx_26_0_{arch}")
    path.write_bytes(header + load[:12])
    with pytest.raises(RuntimeError, match="command size"):
        platforms.macos_minimum(path)
