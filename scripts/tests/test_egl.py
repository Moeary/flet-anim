"""Offscreen Linux rendering and context cleanup, including partial failures."""

import ctypes as c
import os
from contextlib import ExitStack
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from flet_anim.core import _egl, _worker


@pytest.fixture(autouse=True)
def isolated_process_environment():
    with patch.dict(os.environ):
        yield


@pytest.mark.parametrize(
    ("display", "wayland", "binding"),
    [(":99", "", "glx"), (":99", "wayland-0", "glx"), ("", "wayland-0", "egl"), ("", "", "egl")],
)
def test_linux_window_system_is_not_required_by_offscreen_workers(
    monkeypatch, display, wayland, binding
):
    for name in ("PYOPENGL_PLATFORM", "EGL_PLATFORM", "PYGLFW_LIBRARY_VARIANT"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("DISPLAY", display)
    monkeypatch.setenv("WAYLAND_DISPLAY", wayland)
    _worker._linux_graphics()
    assert os.environ["PYOPENGL_PLATFORM"] == binding
    if binding == "egl":
        assert os.environ["EGL_PLATFORM"] == "surfaceless"
    else:
        assert os.environ["PYGLFW_LIBRARY_VARIANT"] == "x11"


def test_explicit_conflicting_binding_fails_before_glfw(monkeypatch):
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.setenv("PYOPENGL_PLATFORM", "glx")
    with pytest.raises(RuntimeError, match="PYOPENGL_PLATFORM"):
        _worker._linux_graphics()
    assert os.environ["PYOPENGL_PLATFORM"] == "glx"


@pytest.mark.parametrize("bundled", [True, False])
def test_linux_worker_does_not_search_for_the_bundled_glfw(monkeypatch, tmp_path, bundled):
    # The search of glfw runs sys.executable, which can be the application itself.
    library = tmp_path / "x11" / "libglfw.so"
    library.parent.mkdir()
    if bundled:
        library.touch()
    for name in ("PYOPENGL_PLATFORM", "PYGLFW_LIBRARY_VARIANT", "PYGLFW_LIBRARY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("DISPLAY", ":99")
    spec = SimpleNamespace(origin=str(tmp_path / "__init__.py"))
    monkeypatch.setattr(_worker, "find_spec", lambda name: spec)
    _worker._linux_graphics()
    assert os.environ.get("PYGLFW_LIBRARY") == (str(library) if bundled else None)
    monkeypatch.setenv("PYGLFW_LIBRARY", "chosen")
    _worker._linux_graphics()
    assert os.environ["PYGLFW_LIBRARY"] == "chosen"


def egl_driver():
    calls = []

    def choose(display, options, configs, size, count):
        count.value = 1
        configs[0] = 2
        return True

    api = SimpleNamespace(
        EGLint=c.c_int,
        EGLConfig=c.c_int,
        EGL_DEFAULT_DISPLAY=0,
        EGL_OPENGL_API=2,
        EGL_SURFACE_TYPE=3,
        EGL_PBUFFER_BIT=4,
        EGL_RENDERABLE_TYPE=5,
        EGL_OPENGL_BIT=8,
        EGL_WIDTH=7,
        EGL_HEIGHT=9,
        EGL_CONTEXT_MAJOR_VERSION=10,
        EGL_CONTEXT_MINOR_VERSION=11,
        EGL_CONTEXT_OPENGL_PROFILE_MASK=12,
        EGL_CONTEXT_OPENGL_CORE_PROFILE_BIT=1,
        EGL_NONE=0,
        EGL_NO_SURFACE=None,
        EGL_NO_CONTEXT=None,
    )
    for name, result in (
        ("GetDisplay", 1),
        ("Initialize", True),
        ("BindAPI", True),
        ("CreatePbufferSurface", 3),
        ("CreateContext", 4),
        ("MakeCurrent", True),
        ("DestroySurface", True),
        ("DestroyContext", True),
        ("Terminate", True),
    ):

        def record(*args, fn=name, output=result):
            calls.append((fn, args))
            return output

        setattr(api, "egl" + name, record)
    api.eglChooseConfig = choose
    return api, calls


@pytest.mark.parametrize("core", [True, False])
def test_egl_release_order_after_render_failure(core):
    api, calls = egl_driver()
    with pytest.raises(OSError), ExitStack() as resources:
        _egl._activate(api, resources, core)
        profile = next(args[3] for key, args in calls if key == "CreateContext")
        assert tuple(profile) == ((10, 3, 11, 3, 12, 1, 0) if core else (0,))
        raise OSError("test renderer failed")
    assert calls[-4:] == [
        ("MakeCurrent", (1, None, None, None)),
        ("DestroyContext", (1, 4)),
        ("DestroySurface", (1, 3)),
        ("Terminate", (1,)),
    ]


@pytest.mark.parametrize(
    ("failed", "cleanup"),
    [
        ("GetDisplay", []),
        ("Initialize", []),
        ("BindAPI", ["Terminate"]),
        ("ChooseConfig", ["Terminate"]),
        ("CreatePbufferSurface", ["Terminate"]),
        ("CreateContext", ["DestroySurface", "Terminate"]),
        ("MakeCurrent", ["DestroyContext", "DestroySurface", "Terminate"]),
    ],
)
def test_partial_egl_failures_release_acquired_resources(failed, cleanup):
    api, calls = egl_driver()
    setattr(api, "egl" + failed, Mock(return_value=False))
    with pytest.raises(RuntimeError, match="EGL"), ExitStack() as resources:
        _egl._activate(api, resources, True)
    assert [fn for fn, _ in calls if fn.startswith("Destroy") or fn == "Terminate"] == cleanup


def test_wayland_entry_sets_and_restores_environment_on_failure(monkeypatch):
    from flet_anim import desktop, run_desktop

    monkeypatch.setattr(desktop, "sys", SimpleNamespace(platform="linux"))
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("GDK_BACKEND", raising=False)
    monkeypatch.setenv("WAYLAND_DISPLAY", "virtual")

    def app(page):
        pass

    def launch(entry, *, port):
        assert entry is app and port == 1234
        assert os.environ["DISPLAY"] == "" and os.getenv("GDK_BACKEND") == "wayland"
        raise LookupError("startup")

    monkeypatch.setattr(desktop.ft, "run", launch)
    with pytest.raises(LookupError, match="startup"):
        run_desktop(app, port=1234)
    assert "DISPLAY" not in os.environ and "GDK_BACKEND" not in os.environ
    assert os.getenv("WAYLAND_DISPLAY") == "virtual"


def test_wayland_entry_keeps_application_settings_and_rejects_no_desktop(monkeypatch):
    from flet_anim import desktop, run_desktop

    monkeypatch.setattr(desktop, "sys", SimpleNamespace(platform="linux"))
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    with pytest.raises(RuntimeError, match="run_web"):
        run_desktop(lambda page: None)
    monkeypatch.setenv("DISPLAY", ":51")
    monkeypatch.setenv("GDK_BACKEND", "x11")
    monkeypatch.setenv("WAYLAND_DISPLAY", "virtual")
    seen = []
    monkeypatch.setattr(
        desktop.ft, "run", lambda fn: seen.append((os.getenv("DISPLAY"), os.getenv("GDK_BACKEND")))
    )
    run_desktop(lambda page: None)
    assert seen == [(":51", "x11")] and os.getenv("DISPLAY") == ":51"
