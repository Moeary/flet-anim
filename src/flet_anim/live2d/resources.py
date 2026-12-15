"""Motion and expression files named by a Cubism model, or lying next to it."""

import json
import math
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

MOTION, EXPRESSION = ".motion3.json", ".exp3.json"


def _read(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


CUBISM_2 = "Cubism 2 models are not supported. Export for Cubism 3 or newer (.model3.json)"


def _seconds(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) and value >= 0 else None


def validate_source(src: str) -> Path:
    path = Path(src).resolve(strict=True)
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError(f"Invalid Live2D model settings: {path.name}")
    refs = data.get("FileReferences")
    if not isinstance(refs, dict):
        if isinstance(data.get("model"), str):
            raise ValueError(f"{path.name}: {CUBISM_2}")
        raise ValueError("Expected a .model3.json file with FileReferences")
    moc, textures = refs.get("Moc"), refs.get("Textures")
    if not isinstance(moc, str) or not moc.lower().endswith(".moc3"):
        raise ValueError("Expected a model JSON referencing a .moc3 file")
    if not isinstance(textures, list) or not textures:
        raise ValueError("Missing Live2D texture list")
    for name in [moc, *textures]:
        if not isinstance(name, str) or not (path.parent / name).is_file():
            raise FileNotFoundError(f"Missing Live2D asset: {name}")
    return path


def motion_timing(path: Path) -> tuple[float | None, list[tuple[float, str]]]:
    """Duration and timed user data of a motion3 file. Other formats report neither."""
    if not path.name.lower().endswith(".json"):
        return None, []
    data = _read(path)
    meta = data.get("Meta")
    value = meta.get("Duration") if isinstance(meta, dict) else None
    events = []
    rows = data.get("UserData")
    for row in rows if isinstance(rows, list) else ():
        if isinstance(row, dict) and isinstance(row.get("Value"), str):
            at = _seconds(row.get("Time"))
            if at is not None:
                events.append((at, row["Value"]))
    return _seconds(value) or None, sorted(events, key=lambda e: e[0])


def motion_entries(settings: Mapping[str, Any]) -> Iterator[tuple[str, int, str, str]]:
    """Group, index, motion file and sound file from model settings."""
    refs = settings.get("FileReferences")
    groups = refs.get("Motions") if isinstance(refs, dict) else None
    for group, entries in groups.items() if isinstance(groups, dict) else ():
        for index, entry in enumerate(entries if isinstance(entries, list) else ()):
            if isinstance(entry, dict):
                file = entry.get("File")
                sound = entry.get("Sound")
                yield (
                    group,
                    index,
                    file if isinstance(file, str) else "",
                    sound if isinstance(sound, str) else "",
                )


def user_data(path: Path, settings: Mapping[str, Any]) -> dict[str, str]:
    """ArtMesh notes written in the Cubism Editor, by ArtMesh ID."""
    refs = settings.get("FileReferences")
    name = refs.get("UserData") if isinstance(refs, dict) else None
    rows = _read(path.parent / name).get("UserData") if isinstance(name, str) and name else None
    return {
        row["Id"]: row["Value"]
        for row in (rows if isinstance(rows, list) else ())
        if isinstance(row, dict)
        and row.get("Target") == "ArtMesh"
        and isinstance(row.get("Id"), str)
        and isinstance(row.get("Value"), str)
    }


def physics_outputs(path: Path, settings: Mapping[str, Any]) -> frozenset[str]:
    """Parameters that physics writes on every frame."""
    refs = settings.get("FileReferences")
    name = refs.get("Physics") if isinstance(refs, dict) else None
    rows = (
        _read(path.parent / name).get("PhysicsSettings") if isinstance(name, str) and name else None
    )
    result = set()
    for row in rows if isinstance(rows, list) else ():
        outputs = row.get("Output") if isinstance(row, dict) else None
        for item in outputs if isinstance(outputs, list) else ():
            target = item.get("Destination") if isinstance(item, dict) else None
            if isinstance(target, dict) and isinstance(target.get("Id"), str):
                result.add(target["Id"])
    return frozenset(result)


def stem(path: Path) -> str:
    name = path.name
    for suffix in (MOTION, EXPRESSION, ".json"):
        if name.lower().endswith(suffix):
            return name[: -len(suffix)]
    return name


def discover(src: Path, *, limit: int = 1000) -> tuple[list[Path], dict[str, Path]]:
    """Find motion3 and exp3 files below the model that its settings do not mention."""
    settings = _read(src)
    refs = settings.get("FileReferences")
    if not isinstance(refs, dict):
        return [], {}
    root = src.parent
    known = {(root / file).resolve() for _, _, file, _ in motion_entries(settings) if file}
    names = set()
    expressions = refs.get("Expressions")
    for entry in expressions if isinstance(expressions, list) else ():
        if isinstance(entry, dict):
            if isinstance(entry.get("File"), str):
                known.add((root / entry["File"]).resolve())
            if isinstance(entry.get("Name"), str):
                names.add(entry["Name"])
    motions: list[Path] = []
    extra: dict[str, Path] = {}
    files = (
        p
        for p in sorted(root.rglob("*.json"))
        if p.name.lower().endswith((MOTION, EXPRESSION)) and p.is_file()
    )
    for path in files:
        if path.resolve() in known:
            continue
        if len(motions) + len(extra) >= limit:
            raise ValueError(f"More than {limit} unreferenced motion and expression files")
        if path.name.lower().endswith(MOTION):
            motions.append(path)
            continue
        name = stem(path)
        if name in names:
            name = path.relative_to(root).as_posix()[: -len(EXPRESSION)]
        names.add(name)
        extra[name] = path
    return motions, extra
