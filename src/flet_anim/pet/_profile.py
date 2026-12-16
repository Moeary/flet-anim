"""Versioned desktop layouts with an explicit, data-only option schema."""

from __future__ import annotations

import json
import math
import os
from collections.abc import Mapping
from dataclasses import asdict, fields
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

from ..core.model import ModelView
from ..core.view import AnimationView
from ..player import CONTROLS, Player
from ..samples import SAMPLES, sample
from ._window import PetSettings

_FORMAT = "flet-anim/pets"
_VERSION = 1
_COMMON = {"width", "height", "fps", "speed", "pixel_ratio", "autoplay", "loop", "mirrored"}
_OPTIONS = {
    "spine": {
        "atlas",
        "animation",
        "skin",
        "family",
        "pma",
        "fit",
        "default_mix",
        "texture_filter",
        "follow",
        "mouse_tracking",
        "behavior",
    },
    "live2d": {
        "motion",
        "expression",
        "auto_blink",
        "auto_breath",
        "mouse_tracking",
        "lip_sync_ids",
        "shuffle",
        "physics",
        "motion_lip_sync",
        "extra_motions",
        "extra_expressions",
        "behavior",
    },
    "dragonbones": {"armature", "atlas", "animation", "skin", "canvas_size", "filtering"},
    "lottie": {"animation"},
    "aseprite": {"tag", "filtering"},
    "gif": {"frame_rate", "filtering"},
    "image": {"frame_rate", "filtering"},
    "sequence": {"frame_rate", "pattern", "filtering"},
    "sheet": {
        "frame_size",
        "frame_rate",
        "metadata",
        "tag",
        "filtering",
        "frame_count",
        "animations",
    },
}


_FLAGS = {
    "autoplay",
    "loop",
    "mirrored",
    "mouse_tracking",
    "auto_blink",
    "auto_breath",
    "pma",
    "physics",
    "motion_lip_sync",
}


def pet_name(name: str) -> str:
    if not isinstance(name, str) or not name.strip() or name != name.strip() or "\0" in name:
        raise ValueError("Use a non-empty pet name without leading or trailing spaces")
    return name


def _relative(path: str, base: Path) -> str:
    try:
        return Path(os.path.relpath(path, base)).as_posix()
    except ValueError:  # Separate Windows drives.
        return Path(path).as_posix()


def _source(player: AnimationView, base: Path) -> dict[str, Any]:
    if paths := player._options.get("files"):
        return {"files": [_relative(p, base) for p in paths]}
    src = Path(player.src)
    for key in SAMPLES:
        try:
            if src == sample(key).resolve():
                return {"sample": key}
        except FileNotFoundError:
            continue
    return {"path": _relative(player.src, base)}


def _export_options(player: AnimationView, kind: str, base: Path) -> dict[str, Any]:
    options = {k: v for k, v in player._options.items() if k in _OPTIONS[kind]}
    options.update(
        width=player.width,
        height=player.height,
        fps=player.fps,
        speed=player.speed,
        pixel_ratio=player._pixel_ratio,
        autoplay=not player.paused,
        loop=player.loop,
        mirrored=player.mirrored or None,
    )
    state = player.state
    if kind in ("spine", "live2d"):
        options["mouse_tracking"] = player._tracking
        if isinstance(player, ModelView) and player._behavior is not None:
            options["behavior"] = player._behavior.to_dict()
    if kind in ("spine", "dragonbones"):
        for key in ("animation", "skin"):
            if key in state:
                options[key] = state[key]
    if kind == "spine" and state.get("return_to"):
        options.update(animation=state["return_to"], loop=True)
    if kind == "live2d":
        for key in ("motion", "auto_blink", "auto_breath", "expression", "shuffle", "physics"):
            if key in state:
                options[key] = state[key]
        if options.get("shuffle", False) is not False:
            options.pop("motion", None)
        elif state.get("return_to"):
            options.update(motion=state["return_to"], loop=True)
        elif state.get("motion_finished") and not player.loop:
            options.pop("motion", None)
    if kind in ("sheet", "aseprite") and state.get("animation"):
        options["tag"] = state["animation"]
    if kind == "spine" and "follow" in state:
        options["follow"] = state["follow"]
    if motions := options.get("extra_motions"):
        options["extra_motions"] = {
            group: [_relative(p, base) for p in paths] for group, paths in motions.items()
        }
    if expressions := options.get("extra_expressions"):
        options["extra_expressions"] = {k: _relative(p, base) for k, p in expressions.items()}
    for key in ("atlas", "metadata"):
        if value := options.get(key):
            options[key] = (
                [_relative(p, base) for p in value]
                if isinstance(value, list)
                else _relative(value, base)
            )
    return {k: v for k, v in options.items() if v is not None}


def snapshot(pets: Mapping[str, Any], path: Path) -> dict[str, Any]:
    # A symlink such as /var -> /private/var changes how many parent
    # segments reach an external model. Resolve the directory, leaving the
    # destination itself untouched for write_profile's symlink check.
    base = path.parent.resolve()
    entries = []
    for name, pet in pets.items():
        player = pet.player
        kind = next((k for k in _OPTIONS if type(player) is CONTROLS[k]), None)
        if kind is None:
            raise TypeError(
                f"Profiles do not support custom players such as {type(player).__name__}"
            )
        entry = {
            "name": name,
            "kind": kind,
            "source": _source(player, base),
            "options": _export_options(player, kind, base),
            "window": asdict(pet.settings),
            "view": player._view_transform,
        }
        if changes := player._look():
            entry["changes"] = changes
        entries.append(entry)
    return {"format": _FORMAT, "version": _VERSION, "pets": entries}


def _unique(items: list[tuple[str, Any]]) -> dict[str, Any]:
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError(f"Duplicate profile field: {key}")
        result[key] = value
    return result


def _read(path: Path) -> list[Any]:
    data = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=_unique)
    if (
        not isinstance(data, dict)
        or set(data) != {"format", "version", "pets"}
        or data["format"] != _FORMAT
        or type(data["version"]) is not int
        or data["version"] != _VERSION
        or not isinstance(data["pets"], list)
    ):
        raise ValueError("Expected a version 1 flet-anim pet layout")
    return data["pets"]


def write_profile(path: Path, data: dict[str, Any]) -> None:
    text = json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False)
    if path.is_symlink():
        raise ValueError("Choose a regular file as the pet layout destination")
    if path.exists() and path.stat().st_size:
        _read(path)  # Never overwrite an unrelated model or application configuration.
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as file:
        temp = Path(file.name)
        try:
            file.write(text + "\n")
            file.flush()
            os.fsync(file.fileno())
        except BaseException:
            file.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def _string(value: Any) -> bool:
    return isinstance(value, str) and bool(value) and "\0" not in value


def _number(value: Any) -> bool:
    try:
        return type(value) in (int, float) and math.isfinite(value)
    except OverflowError:  # JSON has integers of any length.
        return False


def _file(base: Path, value: Any) -> Path:
    if not _string(value):
        raise ValueError("Expected a local file name")
    return (base / value).resolve(strict=True)


def _load_source(base: Path, kind: str, source: Any) -> Path | list[Path]:
    if isinstance(source, dict):
        if set(source) == {"sample"} and _string(source["sample"]):
            return sample(source["sample"])
        if set(source) == {"path"}:
            return _file(base, source["path"])
        if set(source) == {"files"} and kind == "sequence":
            if isinstance(source["files"], list) and source["files"]:
                return [_file(base, p) for p in source["files"]]
    raise ValueError("Invalid pet source")


def _load_options(base: Path, kind: str, data: Any) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise ValueError(f"Invalid {kind} options: expected an object")
    if unknown := data.keys() - (_COMMON | _OPTIONS[kind]):
        raise ValueError(f"Invalid {kind} options: {sorted(unknown)}")
    options = {}
    for key, value in data.items():
        if key in _FLAGS:
            valid = type(value) is bool
        elif key in ("fps", "speed", "pixel_ratio", "fit", "frame_rate"):
            valid = _number(value) and value > 0
        elif key in ("width", "height", "frame_count"):
            valid = type(value) is int and value > 0
        elif key in ("frame_size", "canvas_size"):
            valid = (
                isinstance(value, list)
                and len(value) == 2
                and all(type(v) is int and v > 0 for v in value)
            )
        elif key in ("behavior", "animations"):  # The player checks the content.
            valid = isinstance(value, dict)
        elif key == "motion":
            valid = (
                isinstance(value, list)
                and len(value) == 2
                and isinstance(value[0], str)
                and type(value[1]) is int
                and value[1] >= 0
            )
        elif key == "default_mix":
            valid = _number(value) and value >= 0
        elif key == "shuffle":
            valid = type(value) is bool or isinstance(value, str)
        elif key in ("skin", "expression") and isinstance(value, list):
            valid = bool(value) and all(map(_string, value))
        elif key == "extra_motions":
            valid = isinstance(value, dict) and all(isinstance(v, list) for v in value.values())
            if valid:
                value = {group: [_file(base, p) for p in paths] for group, paths in value.items()}
        elif key == "extra_expressions":
            valid = isinstance(value, dict)
            if valid:
                value = {name: _file(base, p) for name, p in value.items()}
        elif key == "lip_sync_ids":
            valid = isinstance(value, list) and bool(value) and all(map(_string, value))
        elif key == "atlas" and isinstance(value, list) and kind != "live2d":
            valid = bool(value)
            value = [_file(base, v) for v in value]
        elif key in ("atlas", "metadata"):
            value = _file(base, value)
            valid = True
        else:
            valid = _string(value)
        if not valid:
            raise ValueError(f"Invalid {kind} option: {key}")
        options[key] = value
    return options


def load_profile(path: Path) -> dict[str, tuple[AnimationView, PetSettings]]:
    base = path.parent.resolve()
    plans: dict[str, tuple[AnimationView, PetSettings]] = {}
    for entry in _read(path):
        if not isinstance(entry, dict) or set(entry) - {"changes"} != {
            "name",
            "source",
            "kind",
            "options",
            "window",
            "view",
        }:
            raise ValueError("Invalid pet layout entry")
        name = pet_name(entry["name"])
        if name in plans:
            raise ValueError(f"Duplicate pet name: {name}")
        kind = entry["kind"]
        if not _string(kind) or kind not in _OPTIONS:
            raise ValueError("Unsupported pet kind")
        window = entry["window"]
        if not isinstance(window, dict) or window.keys() - {f.name for f in fields(PetSettings)}:
            raise ValueError("Invalid window settings")
        settings = PetSettings(**window)
        source = _load_source(base, kind, entry["source"])
        options = _load_options(base, kind, entry["options"])
        try:
            player = Player(source, kind=kind, **options)
        except (TypeError, LookupError, OverflowError) as exc:
            raise ValueError(f"Invalid options of pet {name}: {exc}") from exc
        if not isinstance(player, AnimationView):
            raise ValueError("Expected a frame-based player")
        view = entry["view"]
        if view is not None:
            if not isinstance(view, list) or len(view) != 3 or not all(map(_number, view)):
                raise ValueError("Invalid view transform")
            player.set_view(*view)
        changes = entry.get("changes", [])
        try:
            if not all(isinstance(c, list) and c and isinstance(c[0], str) for c in changes):
                raise ValueError("Expected a list of commands")
            player._adopt(map(tuple, changes))
        except (TypeError, ValueError, LookupError, AttributeError) as exc:
            raise ValueError(f"Invalid changes of pet {name}: {exc}") from exc
        plans[name] = player, settings
    return plans
