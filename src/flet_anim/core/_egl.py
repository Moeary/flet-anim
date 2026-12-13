"""Linux offscreen desktop OpenGL. A renderer worker owns the context and thread."""

from contextlib import ExitStack, contextmanager


def _attributes(egl, *values):
    return (egl.EGLint * (len(values) + 1))(*values, egl.EGL_NONE)


def _activate(egl, stack: ExitStack, core: bool) -> None:
    display = egl.eglGetDisplay(egl.EGL_DEFAULT_DISPLAY)
    if not display or not egl.eglInitialize(display, None, None):
        raise RuntimeError("EGL could not initialize the offscreen display")
    stack.callback(egl.eglTerminate, display)
    if not egl.eglBindAPI(egl.EGL_OPENGL_API):
        raise RuntimeError("Desktop OpenGL is unavailable through EGL")
    config = (egl.EGLConfig * 1)()
    count = egl.EGLint()
    options = _attributes(
        egl, egl.EGL_SURFACE_TYPE, egl.EGL_PBUFFER_BIT, egl.EGL_RENDERABLE_TYPE, egl.EGL_OPENGL_BIT
    )
    if not egl.eglChooseConfig(display, options, config, 1, count) or not count.value:
        raise RuntimeError("EGL has no desktop OpenGL pbuffer configuration")
    size = _attributes(egl, egl.EGL_WIDTH, 32, egl.EGL_HEIGHT, 32)
    buffer = egl.eglCreatePbufferSurface(display, config[0], size)
    if not buffer:
        raise RuntimeError("EGL could not allocate an offscreen pbuffer")
    stack.callback(egl.eglDestroySurface, display, buffer)
    profile = (
        _attributes(
            egl,
            egl.EGL_CONTEXT_MAJOR_VERSION,
            3,
            egl.EGL_CONTEXT_MINOR_VERSION,
            3,
            egl.EGL_CONTEXT_OPENGL_PROFILE_MASK,
            egl.EGL_CONTEXT_OPENGL_CORE_PROFILE_BIT,
        )
        if core
        else _attributes(egl)
    )
    context = egl.eglCreateContext(display, config[0], egl.EGL_NO_CONTEXT, profile)
    if not context:
        raise RuntimeError("EGL could not create the requested OpenGL context")
    stack.callback(egl.eglDestroyContext, display, context)
    if not egl.eglMakeCurrent(display, buffer, buffer, context):
        raise RuntimeError("EGL could not activate the offscreen context")
    stack.callback(
        egl.eglMakeCurrent, display, egl.EGL_NO_SURFACE, egl.EGL_NO_SURFACE, egl.EGL_NO_CONTEXT
    )


@contextmanager
def current_context(*, core: bool):
    from OpenGL import EGL

    with ExitStack() as stack:
        try:
            _activate(EGL, stack, core)
        except EGL.EGLError as exc:
            raise RuntimeError(f"EGL failed to create a desktop OpenGL context: {exc}") from exc
        yield
