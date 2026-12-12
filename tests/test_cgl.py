"""Check CGL's context fallback and release rules, even on non-Apple hosts."""

import ctypes as c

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
