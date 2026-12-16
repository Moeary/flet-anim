"""Check what applications pass as a file before a renderer stumbles over it."""

import os
import re
import sys
from pathlib import Path


def local_path(src: str | Path) -> Path:
    """The path with ~ expanded. The file does not have to exist yet."""
    if not isinstance(src, (str, os.PathLike)):
        raise TypeError(f"src must be a file path, not {type(src).__name__}")
    text = os.fspath(src)
    if not text:
        raise ValueError("src is empty. Pass the path of a file")
    # pathlib shortens the double slash of an address, and turns it around on Windows.
    if re.match(r"[A-Za-z][A-Za-z0-9+.-]+:[/\\]", text):
        raise ValueError(f"Players open local files. Download {text} and pass its path")
    return find(Path(text).expanduser())


def folders() -> list[Path]:
    """Where relative paths are looked up after the current folder, like Flet does for images.

    Applications start in any folder, so also look beside the main script or in the packaged
    program, and in the assets folder.
    """
    found = []
    if assets := os.getenv("FLET_ASSETS_DIR"):
        found.append(Path(assets))
    bundle = getattr(sys, "_MEIPASS", None)  # PyInstaller
    script = os.path.dirname(sys.argv[0]) if getattr(sys, "argv", None) else ""
    for base in (bundle, script, "."):
        if base is not None:
            found += [Path(base), Path(base) / "assets"]
    return list(dict.fromkeys(folder.absolute() for folder in found))


def find(path: Path) -> Path:
    """An existing file for a relative path, or the path itself."""
    if path.is_absolute() or path.drive or os.path.exists(path):
        return path
    return next((folder / path for folder in folders() if os.path.exists(folder / path)), path)
