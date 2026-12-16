"""A private desktop-GL context. Only imported by the renderer process."""

import ctypes
import os
import sys
from contextlib import closing, contextmanager
from typing import Any

import numpy as np
from OpenGL import GL

# OpenGL 3 entry points that Apple's legacy profile only provides as EXT.
_LEGACY = {
    "glBindFramebuffer",
    "glBlitFramebuffer",
    "glDeleteFramebuffers",
    "glFramebufferTexture2D",
    "glGenFramebuffers",
}


def _exported(library, name):
    function = getattr(library, name, None)
    return ctypes.cast(function, ctypes.c_void_p).value if function else None


def proc_address(name: str) -> int | None:
    """Resolve a GL function of the current context for a native library."""
    if sys.platform == "darwin":
        library = ctypes.CDLL("/System/Library/Frameworks/OpenGL.framework/OpenGL")
        return _exported(library, name + "EXT" if name in _LEGACY else name)
    if os.getenv("PYOPENGL_PLATFORM") == "egl":
        egl = ctypes.CDLL("libEGL.so.1")
        egl.eglGetProcAddress.argtypes = [ctypes.c_char_p]
        egl.eglGetProcAddress.restype = ctypes.c_void_p
        if address := egl.eglGetProcAddress(name.encode()):
            return address
        # Before EGL 1.5, core functions may only be exported by the library.
        for library in ("libOpenGL.so.0", "libGL.so.1"):
            try:
                if address := _exported(ctypes.CDLL(library), name):
                    return address
            except OSError:
                continue
        return None
    import glfw

    # ctypes converts a c_void_p result to int or None.
    pointer: Any = glfw.get_proc_address(name)
    return pointer


def _string(token):
    return (GL.glGetString(token) or b"").decode("ascii", "replace")


class Surface:
    def __init__(self, width: int, height: int, *, legacy=False):
        self.width, self.height = width, height
        self.legacy = legacy
        if legacy:
            from OpenGL.GL.EXT import framebuffer_object as ext

            self._bind = ext.glBindFramebufferEXT
            self._delete = ext.glDeleteFramebuffersEXT
            generate = ext.glGenFramebuffersEXT
            attach = ext.glFramebufferTexture2DEXT
            check = ext.glCheckFramebufferStatusEXT
        else:
            self._bind = GL.glBindFramebuffer
            self._delete = GL.glDeleteFramebuffers
            generate = GL.glGenFramebuffers
            attach = GL.glFramebufferTexture2D
            check = GL.glCheckFramebufferStatus
        self.fbo = generate(1)
        self.texture = GL.glGenTextures(1)
        self._bind(GL.GL_FRAMEBUFFER, self.fbo)
        GL.glBindTexture(GL.GL_TEXTURE_2D, self.texture)
        GL.glTexImage2D(
            GL.GL_TEXTURE_2D,
            0,
            GL.GL_RGBA8,
            width,
            height,
            0,
            GL.GL_RGBA,
            GL.GL_UNSIGNED_BYTE,
            None,
        )
        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MIN_FILTER, GL.GL_LINEAR)
        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MAG_FILTER, GL.GL_LINEAR)
        attach(GL.GL_FRAMEBUFFER, GL.GL_COLOR_ATTACHMENT0, GL.GL_TEXTURE_2D, self.texture, 0)
        # Cubism owns its own clipping buffers. Legacy macOS lacks core FBO APIs.
        if not legacy:
            self.depth = GL.glGenRenderbuffers(1)
            GL.glBindRenderbuffer(GL.GL_RENDERBUFFER, self.depth)
            GL.glRenderbufferStorage(GL.GL_RENDERBUFFER, GL.GL_DEPTH24_STENCIL8, width, height)
            GL.glFramebufferRenderbuffer(
                GL.GL_FRAMEBUFFER, GL.GL_DEPTH_STENCIL_ATTACHMENT, GL.GL_RENDERBUFFER, self.depth
            )
        if check(GL.GL_FRAMEBUFFER) != GL.GL_FRAMEBUFFER_COMPLETE:
            raise RuntimeError("The OpenGL renderer does not support an RGBA8 framebuffer")

    def describe(self):
        return {
            "renderer": _string(GL.GL_RENDERER),
            "opengl": _string(GL.GL_VERSION),
            "glsl": _string(GL.GL_SHADING_LANGUAGE_VERSION),
            "fbo": "EXT" if self.legacy else "core",
        }

    def begin(self):
        self._bind(GL.GL_FRAMEBUFFER, self.fbo)
        GL.glViewport(0, 0, self.width, self.height)
        GL.glDisable(GL.GL_SCISSOR_TEST)
        GL.glDisable(GL.GL_DITHER)
        GL.glColorMask(True, True, True, True)
        GL.glClearColor(0, 0, 0, 0)
        GL.glClear(GL.GL_COLOR_BUFFER_BIT | GL.GL_DEPTH_BUFFER_BIT | GL.GL_STENCIL_BUFFER_BIT)

    def read(self, shared):
        """One vertical flip to Flet's top-left origin, with no PNG/base64 step."""
        self._bind(GL.GL_FRAMEBUFFER if self.legacy else GL.GL_READ_FRAMEBUFFER, self.fbo)
        GL.glReadBuffer(GL.GL_COLOR_ATTACHMENT0)
        GL.glPixelStorei(GL.GL_PACK_ALIGNMENT, 1)
        raw = GL.glReadPixels(0, 0, self.width, self.height, GL.GL_RGBA, GL.GL_UNSIGNED_BYTE)
        rows = np.frombuffer(raw, np.uint8).reshape(self.height, self.width * 4)
        np.frombuffer(shared, np.uint8).reshape(rows.shape)[:] = rows[::-1]

    def close(self):
        # PyOpenGL raises for any earlier error of a native library. That would
        # hide the actual reason for closing.
        for _ in range(16):
            if GL.glGetError() == GL.GL_NO_ERROR:
                break
        if not self.legacy:
            GL.glDeleteRenderbuffers(1, [self.depth])
        self._delete(1, [self.fbo])
        GL.glDeleteTextures([self.texture])


@contextmanager
def open_surface(width: int, height: int, backend: str):
    if sys.platform == "darwin":
        from ._cgl import current_context

        # Apple provides GLSL 120 in the legacy profile. Spine uses GLSL 330.
        legacy = backend == "live2d"
        with (
            current_context(legacy=legacy),
            closing(Surface(width, height, legacy=legacy)) as target,
        ):
            yield target
        return

    if sys.platform.startswith("linux") and os.getenv("PYOPENGL_PLATFORM") == "egl":
        from ._egl import current_context as egl_context

        with egl_context(core=backend == "spine"), closing(Surface(width, height)) as surface:
            yield surface
        return

    import glfw

    if not glfw.init():
        raise RuntimeError(
            "GLFW could not open a desktop display. On Linux check DISPLAY, XWayland or Xvfb."
        )
    try:
        glfw.window_hint(glfw.VISIBLE, glfw.FALSE)
        # GLX software renderers may issue X_GetImage on single-buffered,
        # unmapped windows. Keep the default back buffer on Linux.
        if sys.platform != "linux":
            glfw.window_hint(glfw.DOUBLEBUFFER, glfw.FALSE)
        if backend == "spine":
            glfw.window_hint(glfw.CONTEXT_VERSION_MAJOR, 3)
            glfw.window_hint(glfw.CONTEXT_VERSION_MINOR, 3)
            glfw.window_hint(glfw.OPENGL_PROFILE, glfw.OPENGL_CORE_PROFILE)
        window = glfw.create_window(32, 32, "FletAnim offscreen", None, None)
        if not window:
            raise RuntimeError(
                f"Could not create a desktop OpenGL context for {backend}: {glfw.get_error()}"
            )
        try:
            glfw.make_context_current(window)
            with closing(Surface(width, height)) as surface:
                yield surface
        finally:
            glfw.destroy_window(window)
    finally:
        glfw.terminate()
