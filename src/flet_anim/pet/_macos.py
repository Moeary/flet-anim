"""Read the companion's own WindowServer geometry in points, without screenshots."""

from __future__ import annotations

import ctypes as c
import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path


def client_pid(path: str | None) -> int:
    """Flet launches /usr/bin/open on macOS. The app writes its actual PID here."""
    if not path:
        raise RuntimeError("Flet did not supply a client PID file")
    pid = int(Path(path).read_text(encoding="ascii").strip())
    if pid <= 1 or pid == os.getpid():
        raise RuntimeError("Invalid Flet client PID")
    return pid


def running(pid: int) -> bool:
    if os.name != "posix":
        raise RuntimeError("Client PID polling requires POSIX")
    if pid <= 1:
        raise ValueError("Invalid client PID")
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


@dataclass(frozen=True, slots=True)
class WindowInfo:
    pid: int
    number: int
    x: int
    y: int
    width: int
    height: int
    alpha: float
    onscreen: bool | None
    layer: int = 0


class _Rect(c.Structure):
    _fields_ = [("x", c.c_double), ("y", c.c_double), ("width", c.c_double), ("height", c.c_double)]


def _bind(library, name, result, *parameters):
    fn = getattr(library, name)
    fn.restype = result
    fn.argtypes = list(parameters)
    return fn


@lru_cache(maxsize=1)
def _api():
    return _WindowServer()


class _WindowServer:
    def __init__(self):
        root = "/System/Library/Frameworks"
        cg = c.CDLL(f"{root}/CoreGraphics.framework/CoreGraphics")
        cf = c.CDLL(f"{root}/CoreFoundation.framework/CoreFoundation")
        ptr = c.c_void_p
        self.copy = _bind(cg, "CGWindowListCopyWindowInfo", ptr, c.c_uint32, c.c_uint32)
        self.count = _bind(cf, "CFArrayGetCount", c.c_ssize_t, ptr)
        self.item = _bind(cf, "CFArrayGetValueAtIndex", ptr, ptr, c.c_ssize_t)
        self.get = _bind(cf, "CFDictionaryGetValue", ptr, ptr, ptr)
        self.number = _bind(cf, "CFNumberGetValue", c.c_bool, ptr, c.c_ssize_t, ptr)
        self.boolean = _bind(cf, "CFBooleanGetValue", c.c_bool, ptr)
        self.rect = _bind(
            cg, "CGRectMakeWithDictionaryRepresentation", c.c_bool, ptr, c.POINTER(_Rect)
        )
        self.release = _bind(cf, "CFRelease", None, ptr)
        count = c.POINTER(c.c_uint32)
        self.displays = _bind(cg, "CGGetActiveDisplayList", c.c_int32, c.c_uint32, count, count)
        self.display = _bind(cg, "CGDisplayBounds", _Rect, c.c_uint32)
        self.level = _bind(cg, "CGWindowLevelForKey", c.c_int32, c.c_int32)
        self.main = _bind(cg, "CGMainDisplayID", c.c_uint32)
        self.asleep = _bind(cg, "CGDisplayIsAsleep", c.c_uint32, c.c_uint32)
        self.keys = {
            name: ptr.in_dll(cg, f"kCGWindow{name}").value
            for name in ("Number", "OwnerPID", "Bounds", "Alpha", "IsOnscreen", "Layer")
        }

    def integer(self, row, field):
        value = c.c_int64()
        obj = self.get(row, self.keys[field])
        if not obj or not self.number(obj, 4, c.byref(value)):  # kCFNumberSInt64Type
            raise RuntimeError(f"WindowServer did not supply {field}")
        return value.value

    def screens(self) -> list[tuple[int, int, int, int]]:
        """Left, top, right and bottom of every display, in the points of window bounds."""
        identifiers, count = (c.c_uint32 * 32)(), c.c_uint32()
        if self.displays(len(identifiers), identifiers, c.byref(count)):
            raise RuntimeError("WindowServer did not list the displays")
        rects = [self.display(identifiers[i]) for i in range(count.value)]
        return [
            (round(r.x), round(r.y), round(r.x + r.width), round(r.y + r.height)) for r in rects
        ]

    def windows(self, pid: int, *, onscreen_only: bool = False) -> list[WindowInfo]:
        # All includes transparent windows. Discard other processes before
        # reading any geometry. No titles, application names or pixels.
        array = self.copy(1 if onscreen_only else 0, 0)
        if not array:
            raise RuntimeError("WindowServer unavailable. Run in a logged-in macOS desktop.")
        result = []
        try:
            for i in range(self.count(array)):
                row = self.item(array, i)
                if self.integer(row, "OwnerPID") != pid:
                    continue
                bounds = _Rect()
                obj = self.get(row, self.keys["Bounds"])
                if not obj or not self.rect(obj, c.byref(bounds)):
                    raise RuntimeError("Missing companion window bounds")
                alpha = c.c_double()
                obj = self.get(row, self.keys["Alpha"])
                if not obj or not self.number(obj, 6, c.byref(alpha)):  # kCFNumberFloat64Type
                    raise RuntimeError("Missing companion window opacity")
                shown = self.get(row, self.keys["IsOnscreen"])
                result.append(
                    WindowInfo(
                        pid,
                        self.integer(row, "Number"),
                        round(bounds.x),
                        round(bounds.y),
                        round(bounds.width),
                        round(bounds.height),
                        alpha.value,
                        self.boolean(shown) if shown else None,
                        self.integer(row, "Layer"),
                    )
                )
            return result
        finally:
            self.release(array)


def wallpaper_levels() -> tuple[int, int, int]:
    """Use CGWindowLevelKey values from CGWindowLevel.h, never fixed layer numbers."""
    desktop, icons, normal, floating = (_api().level(key) for key in (2, 18, 4, 5))
    if not desktop < desktop + 1 < icons < normal < floating:
        raise RuntimeError("No window level available between the wallpaper and desktop icons")
    return desktop + 1, normal, floating


def display_asleep() -> bool:
    return bool(_api().asleep(_api().main()))


def windows(pid: int) -> list[WindowInfo]:
    """Every window of one process, including hidden ones."""
    return _api().windows(pid)


def is_onscreen(window: WindowInfo) -> bool:
    """IsOnscreen is an optional key. If absent, consult the onscreen-only list."""
    if window.onscreen is not None:
        return window.onscreen
    return any(
        item.number == window.number for item in _api().windows(window.pid, onscreen_only=True)
    )


def screen_of(window: WindowInfo) -> tuple[int, int, int, int] | None:
    """Bounds of the display that holds the center of a window."""
    x, y = window.x + window.width / 2, window.y + window.height / 2
    return next(
        (s for s in _api().screens() if s[0] <= x < s[2] and s[1] <= y < s[3]),
        None,
    )


def window_info(
    pid: int, size: tuple[int, int], *, number: int | None = None, settling: bool = False
) -> WindowInfo | None:
    """Find the main frameless window once, then follow only that window ID."""
    windows = _api().windows(pid)
    if number is not None:
        return next((w for w in windows if w.number == number), None)
    width, height = size
    matches = [w for w in windows if abs(w.width - width) <= 2 and abs(w.height - height) <= 2]
    if not matches and settling:
        # A new Flet process can still have its original, decorated frame.
        # Report a single unambiguous candidate so a stale size can be reset.
        # Never substitute another window once the actual ID is known.
        candidates = [w for w in windows if w.width > 1 and w.height > 1]
        # AppKit can attach multiple thin system windows to the same PID.
        # A title-bar transition can alter only the height of the pet.
        same_width = [w for w in candidates if w.width == width]
        if len(same_width) == 1:
            return same_width[0]
        if len(candidates) == 1:
            return candidates[0]
    return max(matches, key=lambda w: (w.onscreen is True, w.alpha), default=None)
