"""Tell a Python environment from a packaged application, which has no command line."""

import re
import sys
from pathlib import Path


def has_python() -> bool:
    """Whether sys.executable is Python. A packaged application is its own executable."""
    name = Path(sys.executable or "").name.lower().removesuffix(".exe")
    # An application can be called PythonPlayer.
    return not getattr(sys, "frozen", False) and bool(re.fullmatch(r"python[\d.]*[tw]*", name))


def remedy(command: str) -> str:
    """How to get a missing part. People who use a packaged application cannot run commands."""
    if has_python():
        return command
    return "Include it when you package the application, see docs/guide/packaging.md"
