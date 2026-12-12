"""A private desktop-GL context. Only imported by the renderer process."""

import os
import sys
from contextlib import contextmanager

import glfw
import numpy as np
from OpenGL import GL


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
        if not self.legacy:
            GL.glDeleteRenderbuffers(1, [self.depth])
        self._delete(1, [self.fbo])
        GL.glDeleteTextures([self.texture])


@contextmanager
def open_surface(width: int, height: int, backend: str):
    if sys.platform == "darwin":
        glfw.init_hint(glfw.COCOA_MENUBAR, glfw.FALSE)
        glfw.init_hint(glfw.COCOA_CHDIR_RESOURCES, glfw.FALSE)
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
        # Request a context per engine. Apple's compatibility context stops at
        # GL 2.1, while its core profiles reject the Cubism 1.1.1 GLSL 120 shaders.
        legacy = backend == "live2d" and sys.platform == "darwin"
        if backend == "spine":
            glfw.window_hint(glfw.CONTEXT_VERSION_MAJOR, 3)
            glfw.window_hint(glfw.CONTEXT_VERSION_MINOR, 3)
            glfw.window_hint(glfw.OPENGL_PROFILE, glfw.OPENGL_CORE_PROFILE)
            if sys.platform == "darwin":
                glfw.window_hint(glfw.OPENGL_FORWARD_COMPAT, glfw.TRUE)
        if sys.platform.startswith("linux") and os.getenv("PYOPENGL_PLATFORM") == "egl":
            glfw.window_hint(glfw.CONTEXT_CREATION_API, glfw.EGL_CONTEXT_API)
        window = glfw.create_window(32, 32, "FletAnim offscreen", None, None)
        if not window:
            raise RuntimeError(
                f"Could not create a desktop OpenGL context for {backend}: {glfw.get_error()}"
            )
        try:
            glfw.make_context_current(window)
            surface = Surface(width, height, legacy=legacy)
            try:
                yield surface
            finally:
                surface.close()
        finally:
            glfw.destroy_window(window)
    finally:
        glfw.terminate()
