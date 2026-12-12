"""macOS offscreen OpenGL contexts using Apple's window-independent CGL API."""

import ctypes as c
from contextlib import contextmanager

# OpenGL.framework/Headers/CGLTypes.h and CGLRenderers.h
_PROFILE = 99
_LEGACY = 0x1000
_CORE_41 = 0x4100
_ACCELERATED = 73
_OFFLINE = 96
_RENDERER_ID = 70
_SOFTWARE = 0x00020400


def _load():
    gl = c.CDLL("/System/Library/Frameworks/OpenGL.framework/OpenGL")
    ptr = c.c_void_p
    gl.CGLChoosePixelFormat.argtypes = [c.POINTER(c.c_int), c.POINTER(ptr), c.POINTER(c.c_int)]
    gl.CGLCreateContext.argtypes = [ptr, ptr, c.POINTER(ptr)]
    gl.CGLGetCurrentContext.argtypes = []
    gl.CGLGetCurrentContext.restype = ptr
    gl.CGLSetCurrentContext.argtypes = [ptr]
    gl.CGLReleasePixelFormat.argtypes = [ptr]
    gl.CGLReleasePixelFormat.restype = None
    gl.CGLReleaseContext.argtypes = [ptr]
    gl.CGLReleaseContext.restype = None
    return gl


def _create(gl, legacy):
    # GLFW requests accelerated NSGL formats unconditionally on macOS. CGL
    # lets the system select its software renderer in a virtual machine.
    profile = _LEGACY if legacy else _CORE_41
    errors = []
    for options in ((_ACCELERATED, _OFFLINE), (), (_RENDERER_ID, _SOFTWARE)):
        attrs = (_PROFILE, profile, *options, 0)
        pixel_format = c.c_void_p()
        count = c.c_int()
        status = gl.CGLChoosePixelFormat(
            (c.c_int * len(attrs))(*attrs), c.byref(pixel_format), c.byref(count)
        )
        if not pixel_format:
            errors.append(f"format {status}")
            continue
        try:
            if status or count.value < 1:
                errors.append(f"format {status}")
                continue
            context = c.c_void_p()
            status = gl.CGLCreateContext(pixel_format, None, c.byref(context))
            if not status and context:
                return context
            errors.append(f"context {status}")
        finally:
            gl.CGLReleasePixelFormat(pixel_format)
    raise RuntimeError(f"CGL did not provide profile {profile:#x} ({', '.join(errors)})")


@contextmanager
def current_context(*, legacy):
    gl = _load()
    previous = gl.CGLGetCurrentContext()
    context = _create(gl, legacy)
    try:
        status = gl.CGLSetCurrentContext(context)
        if status:
            raise RuntimeError(f"CGL could not activate the context (error {status})")
        try:
            yield
        finally:
            gl.CGLSetCurrentContext(previous)
    finally:
        gl.CGLReleaseContext(context)
