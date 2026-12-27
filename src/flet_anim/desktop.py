"""Start a Flet desktop app on systems with or without XWayland."""

import asyncio
import os
import sys
from collections.abc import Callable
from contextlib import suppress
from typing import Any

import flet as ft

from .core import AnimationView
from .rive import Rive


def run_desktop(main: Callable[[ft.Page], Any], **options: Any) -> None:
    """Run a local Flet entry point, including Wayland-only Linux sessions.

    Flet 1.1.4 routes Linux to its web server when DISPLAY is absent. On
    Wayland, temporarily supply an empty value and select Wayland for GTK.
    Environment changes are limited to this call. Existing settings take
    precedence. Run on the main thread as the application entry point.
    """
    added: dict[str, str] = {}
    if sys.platform.startswith("linux") and not os.getenv("DISPLAY"):
        if not os.getenv("WAYLAND_DISPLAY"):
            raise RuntimeError(
                "A desktop needs DISPLAY or WAYLAND_DISPLAY. Use run_web() for a web server "
                "or a player session for offscreen rendering."
            )
        for key, value in (("DISPLAY", ""), ("GDK_BACKEND", "wayland")):
            if key not in os.environ:
                os.environ[key] = added[key] = value
    try:
        ft.run(main, **options)
    finally:
        for key, value in added.items():
            if os.getenv(key) == value:
                del os.environ[key]


async def close_desktop(
    page: ft.Page, *players: AnimationView | Rive | None, destroy: bool = True
) -> None:
    """Clear a desktop page, await the supplied players, then destroy the window.

    Call once from a window CLOSE handler with prevent_close=True. Pass all
    active views on the main page. Close independent pets first. Pass
    destroy=False to own the final window.destroy() call. This clears *all*
    page controls. Do not call it for routine player swaps or web sessions.
    """
    if page.web:
        raise RuntimeError("close_desktop() requires a Flet desktop window")
    try:
        for player in players:
            if player is not None:
                player.pause()
        # page.render() installs a root component instead of a mutable list.
        page.controls = []
        # GTK can abort while disposing a view that is still displaying a
        # streamed texture. Wait for an empty Flutter frame before teardown.
        linux = sys.platform.startswith("linux")
        if linux and page.app_visible:
            empty = ft.Screenshot(content=ft.Container(width=4, height=4, bgcolor="#000000"))
            page.add(empty)
            with suppress(TimeoutError, RuntimeError, OSError):
                await asyncio.wait_for(empty.capture(pixel_ratio=1), timeout=4)
        else:
            page.update()
        results = await asyncio.gather(
            *(p.wait_closed() for p in players if isinstance(p, AnimationView)),
            return_exceptions=True,
        )
        if linux:
            page.window.visible = False
            page.update()
            with suppress(TimeoutError):
                async with asyncio.timeout(1):
                    while page.app_visible:
                        await asyncio.sleep(0.02)
            # The hide event can precede the compositor releasing the frame.
            await asyncio.sleep(0.2)
        failures = [e for e in results if isinstance(e, BaseException)]
        if len(failures) == 1:
            raise failures[0]
        if failures:
            raise BaseExceptionGroup("Animation shutdown failed", failures)
    finally:
        if destroy:
            try:
                await page.window.destroy()
            except RuntimeError as exc:
                # The client has quit already, possibly before it could answer.
                if str(exc) != "Session closed":
                    raise
