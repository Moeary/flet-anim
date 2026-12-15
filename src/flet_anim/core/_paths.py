"""Check what applications pass as a file before a renderer stumbles over it."""

import os
import re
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
    return Path(text).expanduser()
