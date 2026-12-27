"""GTK 3 desktop surfaces for EWMH X11 and Wayland compositors with layer-shell."""

from __future__ import annotations

import asyncio
import ctypes as c
import os
import sys
import threading
from dataclasses import replace
from functools import lru_cache
from typing import Any

from PIL import Image

from ..core.session import Frame
from ._window import Notify, PetSettings, Point, position

_P, _I, _S = c.c_void_p, c.c_int, c.c_char_p
_Draw = c.CFUNCTYPE(_I, _P, _P, _P)
_Destroy = c.CFUNCTYPE(None, _P, _P)


class _Rect(c.Structure):
    _fields_ = [(key, _I) for key in ("x", "y", "width", "height")]


def _bind(lib, name, result, *args):
    func = getattr(lib, name)
    func.argtypes, func.restype = list(args), result
    return func


class _Gtk:
    """Load the system ABI lazily. No build-time PyGObject dependency."""

    def __init__(self):
        try:
            gtk = c.CDLL("libgtk-3.so.0")
            cairo = c.CDLL("libcairo.so.2")
        except OSError as exc:
            raise RuntimeError("Linux wallpaper playback needs GTK 3 and Cairo") from exc
        if not _bind(gtk, "gtk_init_check", _I, _P, _P)(None, None):
            raise RuntimeError("No graphical desktop available for wallpaper playback")
        self.new = _bind(gtk, "gtk_window_new", _P, _I)
        self.title = _bind(gtk, "gtk_window_set_title", None, _P, _S)
        self.resize = _bind(gtk, "gtk_window_resize", None, _P, _I, _I)
        self.request = _bind(gtk, "gtk_widget_set_size_request", None, _P, _I, _I)
        self.move = _bind(gtk, "gtk_window_move", None, _P, _I, _I)
        self.stick = _bind(gtk, "gtk_window_stick", None, _P)
        self.hint = _bind(gtk, "gtk_window_set_type_hint", None, _P, _I)
        self.visual = _bind(gtk, "gtk_widget_set_visual", None, _P, _P)
        self.show = _bind(gtk, "gtk_widget_show", None, _P)
        self.hide = _bind(gtk, "gtk_widget_hide", None, _P)
        self.redraw = _bind(gtk, "gtk_widget_queue_draw", None, _P)
        self.window = _bind(gtk, "gtk_widget_get_window", _P, _P)
        self.destroy = _bind(gtk, "gtk_widget_destroy", None, _P)
        self.set_shape = _bind(gtk, "gtk_widget_shape_combine_region", None, _P, _P)
        self.set_input = _bind(gtk, "gtk_widget_input_shape_combine_region", None, _P, _P)
        self.connect = _bind(gtk, "g_signal_connect_data", c.c_ulong, _P, _S, _P, _P, _P, _I)
        self.iteration = _bind(gtk, "g_main_context_iteration", _I, _P, _I)
        self.passthrough = _bind(gtk, "gdk_window_set_pass_through", None, _P, _I)
        self.display = _bind(gtk, "gdk_display_get_default", _P)()
        self.screen = _bind(gtk, "gdk_screen_get_default", _P)()
        self.composited = _bind(gtk, "gdk_screen_is_composited", _I, _P)
        self.rgba = _bind(gtk, "gdk_screen_get_rgba_visual", _P, _P)
        self.primary = _bind(gtk, "gdk_display_get_primary_monitor", _P, _P)
        self.monitor = _bind(gtk, "gdk_display_get_monitor", _P, _P, _I)
        self.workarea = _bind(gtk, "gdk_monitor_get_workarea", None, _P, _P)
        self.geometry = _bind(gtk, "gdk_monitor_get_geometry", None, _P, _P)
        self.region = _bind(gtk, "gdk_cairo_region_create_from_surface", _P, _P)
        self.empty = _bind(cairo, "cairo_region_create", _P)
        self.free_region = _bind(cairo, "cairo_region_destroy", None, _P)
        self.image = _bind(cairo, "cairo_image_surface_create_for_data", _P, _P, _I, _I, _I, _I)
        self.free = _bind(cairo, "cairo_surface_destroy", None, _P)
        self.source = _bind(cairo, "cairo_set_source_surface", None, _P, _P, c.c_double, c.c_double)
        self.operator = _bind(cairo, "cairo_set_operator", None, _P, _I)
        self.paint = _bind(cairo, "cairo_paint_with_alpha", None, _P, c.c_double)
        self.flags = [
            (_bind(gtk, "gtk_" + name, None, _P, _I), value)
            for name, value in [
                ("widget_set_app_paintable", 1),
                ("window_set_decorated", 0),
                ("window_set_accept_focus", 0),
                ("window_set_focus_on_map", 0),
                ("window_set_skip_pager_hint", 1),
                ("window_set_skip_taskbar_hint", 1),
                ("window_set_keep_below", 1),
            ]
        ]
        check = _bind(gtk, "g_type_check_instance_is_a", _I, _P, c.c_size_t)

        def backend(name):
            symbol = "gdk_" + name + "_display_get_type"
            return hasattr(gtk, symbol) and bool(
                check(self.display, _bind(gtk, symbol, c.c_size_t)())
            )

        self.wayland = backend("wayland")
        if self.wayland:
            self._layer_shell()
        else:
            if (
                not backend("x11")
                or os.environ.get("XDG_SESSION_TYPE") == "wayland"
                or os.environ.get("WAYLAND_DISPLAY")
            ):
                raise RuntimeError(
                    "Wallpaper playback requires native X11 or Wayland layer-shell, not XWayland"
                )
            atom = _bind(gtk, "gdk_atom_intern_static_string", _P, _S)
            supports = _bind(gtk, "gdk_x11_screen_supports_net_wm_hint", _I, _P, _P)
            if not supports(self.screen, atom(b"_NET_WM_WINDOW_TYPE_DESKTOP")):
                raise RuntimeError("The X11 window manager does not advertise desktop windows")
            self.xid = _bind(gtk, "gdk_x11_window_get_xid", c.c_ulong, _P)

    def _layer_shell(self):
        try:
            lib = c.CDLL("libgtk-layer-shell.so.0")
        except OSError as exc:
            raise RuntimeError(
                "Wayland wallpaper needs libgtk-layer-shell.so.0 and a compatible compositor"
            ) from exc
        if not _bind(lib, "gtk_layer_is_supported", _I)():
            raise RuntimeError(
                "This Wayland compositor does not support wlr-layer-shell for wallpapers"
            )
        self.init_layer = _bind(lib, "gtk_layer_init_for_window", None, _P)
        self.layer = _bind(lib, "gtk_layer_set_layer", None, _P, _I)
        self.layer_monitor = _bind(lib, "gtk_layer_set_monitor", None, _P, _P)
        self.anchor = _bind(lib, "gtk_layer_set_anchor", None, _P, _I, _I)
        self.margin = _bind(lib, "gtk_layer_set_margin", None, _P, _I, _I)
        self.exclusive = _bind(lib, "gtk_layer_set_exclusive_zone", None, _P, _I)
        self.keyboard = _bind(lib, "gtk_layer_set_keyboard_interactivity", None, _P, _I)

    def pump(self):
        for _ in range(32):
            if not self.iteration(None, 0):
                break


_gtk = lru_cache(maxsize=1)(_Gtk)


class LinuxWallpaper:
    name = "linux-wallpaper"

    def __init__(self, logical: Point, notify: Notify):
        self.logical, self.notify = logical, notify
        self.handle: int | None = None
        self.widget: Any = None
        self.surface: Any = None
        self.frame: Frame | None = None
        self.timer: asyncio.Handle | None = None
        self._draw_cb = _Draw(self._paint)
        self._destroy_cb = _Destroy(self._destroyed)

    async def open(self, settings: PetSettings) -> PetSettings:
        if threading.current_thread() is not threading.main_thread():
            raise RuntimeError("Start Linux wallpaper playback on the main thread")
        self.g = g = _gtk()
        self.name = "wayland-wallpaper" if g.wayland else "x11-wallpaper"
        self.widget = w = g.new(0)
        if not w:
            raise RuntimeError("GTK could not create a wallpaper window")
        g.title(w, b"FletAnim Wallpaper")
        if g.wayland:
            g.init_layer(w)
            g.layer(w, 1)  # BOTTOM, above BACKGROUND and below ordinary applications.
            g.keyboard(w, 0)
            g.exclusive(w, -1)
            for edge in (0, 2):  # left, top
                g.anchor(w, edge, 1)
        else:
            g.hint(w, 7)  # GDK_WINDOW_TYPE_HINT_DESKTOP
            g.stick(w)
        for flag, value in g.flags:
            flag(w, value)
        visual = g.rgba(g.screen)
        self.shape = not g.wayland and not (visual and g.composited(g.screen))
        if visual and not self.shape:
            g.visual(w, visual)
        elif g.wayland:
            raise RuntimeError("Wayland wallpaper needs an alpha visual")
        g.connect(w, b"draw", self._draw_cb, None, None, 0)
        g.connect(w, b"destroy", self._destroy_cb, None, None, 0)
        result = await self.apply(settings)
        self.mapped = False
        self._tick()
        return result

    def _tick(self):
        self.g.pump()
        if self.widget:
            self.timer = asyncio.get_running_loop().call_later(0.04, self._tick)

    def _destroyed(self, widget, data):
        if self.widget:
            self.widget = None
            self.notify("close", 0, 0)

    async def apply(self, settings: PetSettings) -> PetSettings:
        g, w = self.g, self.widget
        if not w:
            raise RuntimeError("Desktop surface was closed")
        # GDK owns monitor pointers. Re-query instead of keeping a borrowed
        # pointer across hot-unplug events.
        monitor = g.primary(g.display) or g.monitor(g.display, 0)
        if not monitor:
            raise RuntimeError("No active desktop monitor")
        area = _Rect()
        g.workarea(monitor, c.byref(area))
        size = settings.size(self.logical)
        self.workarea = (area.x, area.y, area.x + area.width, area.y + area.height)
        x, y = position(self.workarea, size, settings.x, settings.y)
        if g.wayland:
            g.layer_monitor(w, monitor)
            # Layer-shell negotiates the first buffer from the widget's
            # requested size. A resize alone can leave that buffer unmapped.
            g.request(w, *size)
            g.geometry(monitor, c.byref(area))
            g.margin(w, 0, x - area.x)
            g.margin(w, 2, y - area.y)
        else:
            g.resize(w, *size)
            g.move(w, x, y)
        self.settings = replace(settings, x=x, y=y)
        if not settings.visible:
            g.hide(w)
            self.mapped = False
        elif self.frame is not None:
            await self.draw(self.frame)
        return self.settings

    def _paint(self, widget, context, data):
        if self.surface:
            self.g.operator(context, 1)  # CAIRO_OPERATOR_SOURCE clears the old pose.
            self.g.source(context, self.surface, 0, 0)
            self.g.paint(context, self.settings.opacity)
        return 1

    async def draw(self, frame: Frame) -> None:
        self.frame = frame
        if not self.widget or not self.settings.visible:
            return
        g = self.g
        size = self.settings.size(self.logical)
        pixels = Image.frombytes("RGBa", (frame.width, frame.height), frame.pixels)
        if pixels.size != size:
            pixels = pixels.resize(size, Image.Resampling.BILINEAR)
        if self.settings.mirror:
            pixels = pixels.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        # Cairo ARGB32 is premultiplied, with native byte order.
        data = pixels.tobytes("raw", "BGRa" if sys.byteorder == "little" else "aRGB")
        if self.surface:
            g.free(self.surface)
        self.data = data
        self.surface = g.image(self.data, 0, *size, size[0] * 4)
        if self.shape:
            region = g.region(self.surface)
            g.set_shape(self.widget, region)
            g.free_region(region)
        if not self.mapped:
            # GTK must map the layer surface during its first configure. A
            # separately realized Wayland window can wait forever for a buffer.
            region = g.empty()
            g.set_input(self.widget, region)
            g.free_region(region)
            g.show(self.widget)
            native = g.window(self.widget)
            if not native:
                raise RuntimeError("GTK could not realize the desktop surface")
            g.passthrough(native, 1)
            if not g.wayland:
                self.handle = g.xid(native)
                g.pump()
                g.move(self.widget, self.settings.x, self.settings.y)
            self.mapped = True
        g.redraw(self.widget)
        g.pump()

    async def close(self) -> None:
        if self.timer:
            self.timer.cancel()
        if self.widget:
            widget, self.widget = self.widget, None
            self.g.destroy(widget)
            self.g.pump()
        if self.surface:
            self.g.free(self.surface)
            self.surface = None
        self.frame = None
