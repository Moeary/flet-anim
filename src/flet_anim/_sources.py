"""Find out whether a file belongs to the model or animation a player reads."""

import json
import re
from collections.abc import Iterator
from contextlib import suppress
from pathlib import Path
from typing import Any

_ATLAS = (".atlas", ".atlas.txt", ".atlas.bytes")
_READ_ERRORS = (OSError, ValueError, RuntimeError, RecursionError)


def _strings(value: Any) -> Iterator[str]:
    """Every string in a document, with the folder of a Lottie image joined to its name."""
    waiting = [value]
    while waiting:
        item = waiting.pop()
        if isinstance(item, str):
            yield item
        elif isinstance(item, dict):
            if isinstance(item.get("u"), str) and isinstance(item.get("p"), str):
                yield (item["u"] + item["p"]).replace("\\", "/").lstrip("/")
            waiting.extend(item.values())
        elif isinstance(item, (list, tuple)):
            waiting.extend(item)


def _documents(source: Path, named: list[Path]) -> Iterator[Path]:
    """Text files that can name images, including an atlas found next to the model."""
    yield from named
    with suppress(OSError):
        for path in source.parent.iterdir():
            name = path.name.lower()
            if name.endswith(_ATLAS) or re.search(r"tex(ture)?(_\d+)?\.json$", name):
                yield path


def is_source(file: Path, source: Path, options: dict[str, Any]) -> bool:
    """Compare files, not spelling. Names may differ in case or lead through links."""

    def same(path: Path) -> bool:
        if path.name.casefold() != file.name.casefold() and not path.is_symlink():
            return False
        return path.exists() and path.samefile(file)

    named = [source]
    for key in ("atlas", "metadata", "files"):
        named.extend(Path(text) for text in _strings(options.get(key)))
    for path in named:
        with suppress(*_READ_ERRORS):
            if path.samefile(file):
                return True
    if source.is_dir():
        # An explicit sequence uses the first file's parent as its source.
        # Only the files checked above belong to it, not every sibling.
        if options.get("files"):
            return False
        with suppress(*_READ_ERRORS, NotImplementedError):
            return any(same(path) for path in source.glob(options.get("pattern") or "*"))
        return False
    waiting = list(dict.fromkeys(path.resolve() for path in _documents(source, named)))
    for path in waiting:
        with suppress(*_READ_ERRORS):
            if path.name.lower().endswith(_ATLAS):
                names: Any = path.read_text(encoding="utf-8-sig").splitlines()
            elif path.suffix.lower() == ".json":
                names = list(_strings(json.loads(path.read_text(encoding="utf-8-sig"))))
                # Other pages of a sprite sheet name their own images.
                for name in names:
                    if name.lower().endswith(".json"):
                        with suppress(*_READ_ERRORS):
                            page = (path.parent / name).resolve()
                            if page not in waiting and page.is_file():
                                waiting.append(page)
            else:
                continue
            for name in names:
                with suppress(*_READ_ERRORS):
                    if same(path.parent / name.strip()):
                        return True
    return False
