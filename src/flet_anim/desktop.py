"""Start a Flet desktop app on systems with or without XWayland."""

import os
import sys
from collections.abc import Callable
from typing import Any

import flet as ft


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
