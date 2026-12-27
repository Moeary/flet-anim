"""Locate a Windows Explorer layer behind desktop icons, without moving shell windows."""

from __future__ import annotations

import ctypes as c
from ctypes import wintypes as w
from dataclasses import dataclass
from typing import Any

from ._window import Point


@dataclass(frozen=True)
class DesktopHost:
    parent: int
    after: int
    icons: int
    background: int

    def origin(self, api: Any, handle: int, x: int, y: int) -> Point:
        if api.parent(handle) != self.parent:
            raise RuntimeError("Explorer lost the wallpaper window")
        point = w.POINT(x, y)
        api.check(api.screen_to_client(self.parent, c.byref(point)))
        return point.x, point.y

    def verify(self, api: Any, handle: int) -> None:
        if not api.is_window(self.icons) or api.parent(handle) != self.parent:
            raise RuntimeError("Explorer closed its desktop host")
        if self.after:
            # Raised desktop. Only our own child may be positioned in this gap.
            if not _before(api, self.icons, handle) or not _before(api, handle, self.background):
                raise RuntimeError(
                    "Explorer did not place the animation between its icons and wallpaper"
                )


def _before(api: Any, first: int, second: int) -> bool:
    for _ in range(256):
        first = api.get_window(first, 2)  # GW_HWNDNEXT, from front to back.
        if not first:
            return False
        if first == second:
            return True
    return False


def _pid(api: Any, handle: int) -> int:
    value = w.DWORD()
    if handle:
        api.process(handle, c.byref(value))
    return value.value


def _locate(api: Any, program: int, owner: int) -> DesktopHost | None:
    """Check both the raised desktop and the earlier pair of top-level WorkerWs."""
    icons = api.find_ex(program, None, "SHELLDLL_DefView", None)
    if icons and _pid(api, icons) == owner:
        background = api.find_ex(program, icons, "WorkerW", None)
        if background and _pid(api, background) == owner:
            return DesktopHost(program, icons, icons, background)

    root = program
    previous = None
    for _ in range(128):
        if root and _pid(api, root) == owner:
            icons = api.find_ex(root, None, "SHELLDLL_DefView", None)
            if icons and _pid(api, icons) == owner:
                background = api.find_ex(None, root, "WorkerW", None)
                if (
                    background
                    and _pid(api, background) == owner
                    and api.is_visible(background)
                    and not api.find_ex(background, None, "SHELLDLL_DefView", None)
                ):
                    return DesktopHost(background, 0, icons, background)
        root = api.find_ex(None, previous, "WorkerW", None)
        if not root:
            break
        previous = root
    return None


def desktop_host(api: Any) -> DesktopHost:
    program = api.find_ex(None, None, "Progman", None)
    owner = _pid(api, api.shell())
    if not owner or not program or _pid(api, program) != owner:
        raise RuntimeError("Wallpaper playback needs a Windows Explorer desktop")
    host = _locate(api, program, owner)
    if host is None:
        # Explorer does not publish a live-wallpaper API. Request its separate
        # background surface once and use it only if the resulting tree matches.
        result = c.c_size_t()
        api.send_timeout(program, 0x052C, 0x0D, 1, 0x0002, 1000, c.byref(result))
        host = _locate(api, program, owner)
    if host is None:
        raise RuntimeError("Explorer has no usable wallpaper layer. Try play --desktop instead.")
    return host
