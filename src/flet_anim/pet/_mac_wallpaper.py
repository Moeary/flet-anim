"""Nonactivating AppKit panels between the desktop picture and Finder icons."""

from __future__ import annotations

import asyncio
import logging
import os
import threading
from dataclasses import replace
from functools import lru_cache
from importlib import import_module
from typing import Any

from PIL import Image

from ..core.session import Frame
from . import _macos
from ._window import Notify, PetSettings, Point, position

log = logging.getLogger(__name__)
_host: _Host | None = None


@lru_cache(maxsize=1)
def _actions(kit):
    # Objective-C class names are process-global, even after closing the last panel.
    class FletAnimWallpaperMenu(kit.NSObject):  # type: ignore[name-defined]
        def layer_(self, sender):
            if _host:
                _host.set_level(sender.tag())

        def pause_(self, sender):
            if _host:
                _host.paused = not _host.paused
                sender.setTitle_(_host.labels[4 if _host.paused else 3])
                _host.update_power()

        def quit_(self, sender):
            if _host:
                for panel in tuple(_host.panels):
                    panel.notify("close", 0, 0)

    return FletAnimWallpaperMenu


class _Host:
    """Share a status menu and AppKit pump across every wallpaper in this process."""

    def __init__(self):
        try:
            self.kit = kit = import_module("AppKit")
            self.pool = import_module("objc").autorelease_pool
        except ImportError as exc:
            raise RuntimeError(
                'macOS wallpaper requires Cocoa. Install with python -m pip install "flet-anim[wallpaper]"'
            ) from exc
        self.loop = asyncio.get_running_loop()
        self.levels = _macos.wallpaper_levels()
        self.index = 0
        self.paused = False
        self.panels: list[MacWallpaper] = []
        existing = kit.NSApp()
        self.app = kit.NSApplication.sharedApplication()
        if existing is None and not self.app.setActivationPolicy_(
            kit.NSApplicationActivationPolicyAccessory
        ):
            raise RuntimeError("macOS did not allow a background application")
        if not kit.NSScreen.screens():
            raise RuntimeError("Wallpaper playback needs a logged-in macOS desktop")
        zh = str(kit.NSLocale.preferredLanguages()[0]).startswith("zh")
        self.labels = (
            ("壁纸层（图标下方）", "普通窗口层", "置顶层", "暂停播放", "继续播放", "退出壁纸播放")
            if zh
            else (
                "Wallpaper (below icons)",
                "Normal windows",
                "Always on top",
                "Pause",
                "Resume",
                "Quit wallpaper",
            )
        )
        self.actions = _actions(kit).alloc().init()
        self.menu = kit.NSMenu.alloc().init()
        self.menu.setAutoenablesItems_(False)
        for i, sel in ((0, "layer:"), (1, "layer:"), (2, "layer:"), (3, "pause:"), (5, "quit:")):
            if i in (3, 5):
                self.menu.addItem_(kit.NSMenuItem.separatorItem())
            item = kit.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
                self.labels[i], sel, ""
            )
            item.setTag_(i)
            item.setTarget_(self.actions)
            item.setEnabled_(True)
            self.menu.addItem_(item)
        self.menu.itemAtIndex_(0).setState_(1)
        self.bar = kit.NSStatusBar.systemStatusBar()
        self.item = self.bar.statusItemWithLength_(kit.NSVariableStatusItemLength)
        self.item.button().setTitle_("FletAnim")
        self.item.setMenu_(self.menu)
        self.timer = self.loop.call_soon(self.pump)

    def set_level(self, index):
        self.index = index
        for p in self.panels:
            p.window.setLevel_(self.levels[index])
            if p.window.isVisible():
                p.window.orderFrontRegardless()
        for i in range(3):
            self.menu.itemAtIndex_(i).setState_(int(index == i))

    def update_power(self):
        suspended = self.paused or _macos.display_asleep()
        for p in self.panels:
            if p.suspended != suspended:
                p.suspended = suspended
                p.notify("suspend", int(suspended), 0)

    def pump(self):
        kit = self.kit
        try:
            with self.pool():
                if not self.app.isRunning():
                    # An existing AppKit application already owns its event loop.
                    for _ in range(32):
                        event = self.app.nextEventMatchingMask_untilDate_inMode_dequeue_(
                            kit.NSEventMaskAny,
                            kit.NSDate.distantPast(),
                            kit.NSDefaultRunLoopMode,
                            True,
                        )
                        if event is None:
                            break
                        self.app.sendEvent_(event)
                    self.app.updateWindows()
                self.update_power()
        except Exception:
            log.exception("macOS wallpaper event loop failed")
            for p in self.panels:
                p.notify("exit", 1, 0)
            return
        self.timer = self.loop.call_later(0.05, self.pump)

    def retire(self):
        self.timer.cancel()
        self.bar.removeStatusItem_(self.item)


class MacWallpaper:
    name = "appkit-wallpaper"

    def __init__(self, logical: Point, notify: Notify):
        self.logical, self.notify = logical, notify
        self.host: _Host | None = None
        self.window: Any = None
        self.bitmap: Any = None
        self.frame: Frame | None = None
        self.suspended = False
        self.dimensions: Point = (0, 0)

    async def open(self, settings: PetSettings) -> PetSettings:
        global _host
        if threading.current_thread() is not threading.main_thread():
            raise RuntimeError("Start macOS wallpaper on the main thread")
        if _host is None:
            _host = _Host()
        elif _host.loop is not asyncio.get_running_loop():
            raise RuntimeError("Use the existing wallpaper event loop")
        self.host = host = _host
        kit = host.kit
        with host.pool():
            self.window = win = kit.NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
                ((0, 0), self.logical),
                kit.NSWindowStyleMaskBorderless | kit.NSWindowStyleMaskNonactivatingPanel,
                kit.NSBackingStoreBuffered,
                False,
            )
            win.setReleasedWhenClosed_(False)
            win.setAnimationBehavior_(kit.NSWindowAnimationBehaviorNone)
            win.setCollectionBehavior_(
                kit.NSWindowCollectionBehaviorCanJoinAllSpaces
                | kit.NSWindowCollectionBehaviorStationary
                | kit.NSWindowCollectionBehaviorIgnoresCycle
            )
            win.setLevel_(host.levels[host.index])
            win.setOpaque_(False)
            win.setBackgroundColor_(kit.NSColor.clearColor())
            win.setHasShadow_(False)
            win.setHidesOnDeactivate_(False)
            win.setCanHide_(False)
            win.setIgnoresMouseEvents_(True)
            win.setExcludedFromWindowsMenu_(True)
            self.view = kit.NSImageView.alloc().initWithFrame_(((0, 0), self.logical))
            self.view.setImageScaling_(kit.NSImageScaleAxesIndependently)
            win.setContentView_(self.view)
            host.panels.append(self)
        return await self.apply(settings)

    async def apply(self, settings: PetSettings) -> PetSettings:
        assert self.host
        with self.host.pool():
            screen = self.host.kit.NSScreen.screens()[0]
            full = screen.frame()
            visible = screen.visibleFrame()
            top = full.origin.y + full.size.height
            w, h = settings.size(self.logical)
            self.workarea = (
                round(visible.origin.x),
                round(top - visible.origin.y - visible.size.height),
                round(visible.origin.x + visible.size.width),
                round(top - visible.origin.y),
            )
            if settings.x is None or settings.y is None:
                x, y = position(self.workarea, (w, h), None, None)
            else:
                x, y = settings.x, settings.y
            self.settings = replace(settings, x=x, y=y)
            self.window.setFrame_display_(((x, top - y - h), (w, h)), False)
            self.window.setAlphaValue_(settings.opacity)
            if not settings.visible:
                self.window.orderOut_(None)
        if self.frame and settings.visible:
            await self.draw(self.frame)
        return self.settings

    async def mac_corner(self) -> Point:
        return self.workarea[2], self.workarea[3]

    async def draw(self, frame: Frame) -> None:
        assert self.host
        self.frame = frame
        if not self.settings.visible:
            return
        kit = self.host.kit
        newly_shown = not self.window.isVisible()
        with self.host.pool():
            size = (frame.width, frame.height)
            if self.bitmap is None or self.dimensions != size:
                self.dimensions = size
                self.bitmap = kit.NSBitmapImageRep.alloc().initWithBitmapDataPlanes_pixelsWide_pixelsHigh_bitsPerSample_samplesPerPixel_hasAlpha_isPlanar_colorSpaceName_bytesPerRow_bitsPerPixel_(
                    None, *size, 8, 4, True, False, kit.NSDeviceRGBColorSpace, frame.width * 4, 32
                )
                self.bitmap.setSize_(self.logical)
                image = kit.NSImage.alloc().initWithSize_(self.logical)
                image.setCacheMode_(kit.NSImageCacheNever)
                image.addRepresentation_(self.bitmap)
                self.view.setImage_(image)
            # Both Frame and this bitmap are premultiplied RGBA.
            pixels = frame.pixels
            if self.settings.mirror:
                pixels = (
                    Image.frombytes("RGBa", size, pixels)
                    .transpose(Image.Transpose.FLIP_LEFT_RIGHT)
                    .tobytes()
                )
            self.bitmap.bitmapData()[:] = pixels
            self.view.setNeedsDisplay_(True)
            self.view.displayIfNeeded()
            if newly_shown:
                self.window.orderFrontRegardless()
                self.host.app.updateWindows()
        if newly_shown:
            # AppKit may return before WindowServer has published the panel.
            # Follow our own window number, never another equal-sized panel.
            for attempt in range(12):
                if attempt:
                    await asyncio.sleep(0.02)
                info = _macos.window_info(os.getpid(), size, number=self.window.windowNumber())
                if (
                    info
                    and info.layer == self.host.levels[self.host.index]
                    and self.window.ignoresMouseEvents()
                ):
                    return
            raise RuntimeError(f"macOS could not confirm the wallpaper layer ({info!r})")

    async def close(self) -> None:
        global _host
        host, self.host = self.host, None
        if host is None:
            return
        with host.pool():
            if self in host.panels:
                host.panels.remove(self)
            if self.window is not None:
                self.window.orderOut_(None)
                self.window.close()
                self.window = self.view = self.bitmap = self.frame = None
            if not host.panels:
                host.retire()
                _host = None
