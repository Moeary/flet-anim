"""A uniform, ordered action table for Spine animations and Cubism motion groups."""

from __future__ import annotations

import math
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, TypeAlias, overload

Motion: TypeAlias = str | tuple[str, int]
ModelKind: TypeAlias = Literal["live2d", "spine"]


@dataclass(frozen=True, slots=True)
class Action:
    """A global list position, a portable lookup key and the backend's native value."""

    index: int
    key: str
    motion: Motion
    label: str
    duration: float | None = None

    @property
    def group(self) -> str | None:
        """The original Live2D group, including the empty group. None for Spine."""
        return self.motion[0] if isinstance(self.motion, tuple) else None

    @property
    def group_index(self) -> int | None:
        return self.motion[1] if isinstance(self.motion, tuple) else None

    def matches(self, query: str, *, alias: str = "") -> bool:
        """Match a display name, exact #index or words in the label, key and UI alias."""
        query = query.strip().casefold()
        if not query or query == str(self.index):
            return True
        if query.startswith("#") and query[1:].isdecimal():
            return query == f"#{self.index}"
        text = f"{self.key} {self.label} {alias}".casefold()
        return all(word in text for word in query.split())

    def command(self, *, loop: bool = True) -> tuple[Any, ...]:
        """A command for session.frame() or export(), without a page or mounted actor."""
        if type(loop) is not bool:
            raise TypeError("loop must be a boolean")
        if isinstance(self.motion, str):
            return ("animation", self.motion, loop)
        return ("motion", *self.motion, loop)


ActionRef: TypeAlias = int | Motion | Action


class ActionCatalog(Sequence[Action]):
    """An immutable sequence with exact key and native motion lookup."""

    __slots__ = ("_items", "_lookup", "_kind")

    def __init__(self, kind: ModelKind, items: Iterable[Action]):
        if kind not in ("spine", "live2d"):
            raise ValueError("Choose Spine or Live2D")
        self._kind = kind
        self._items = tuple(items)
        self._lookup: dict[Motion, Action] = {}
        for index, item in enumerate(self._items):
            if item.index != index or not item.key or item.key in self._lookup:
                raise ValueError(f"Invalid or duplicate action key at index {index}")
            if isinstance(item.motion, str):
                if kind != "spine" or item.motion != item.key:
                    raise ValueError("A Spine action must use its animation name")
            elif (
                kind != "live2d"
                or not _pair(item.motion)
                or item.key != f"{item.motion[0]}[{item.motion[1]}]"
            ):
                raise ValueError("A Live2D action must identify its group and index")
            self._lookup[item.key] = self._lookup[item.motion] = item

    @property
    def kind(self) -> ModelKind:
        return self._kind

    def __len__(self) -> int:
        return len(self._items)

    def __iter__(self) -> Iterator[Action]:
        return iter(self._items)

    @overload
    def __getitem__(self, key: int | Motion) -> Action: ...
    @overload
    def __getitem__(self, key: slice) -> tuple[Action, ...]: ...
    def __getitem__(self, key: int | Motion | slice) -> Action | tuple[Action, ...]:
        if isinstance(key, slice):
            return self._items[key]
        if isinstance(key, bool):
            raise TypeError("An action index cannot be a boolean")
        if isinstance(key, int):
            if key < 0 or key >= len(self):
                raise IndexError(
                    f"Action index {key} outside 0..{len(self) - 1}"
                    if self
                    else "The model has no actions"
                )
            return self._items[key]
        if not isinstance(key, str) and not _pair(key):
            raise TypeError("Use a zero-based action index, exact key or (group, index)")
        return self._lookup[key]

    def resolve(self, value: ActionRef) -> Action:
        """Resolve actions by native value, even if a reloaded model changed order."""
        if isinstance(value, Action):
            value = value.motion
            if isinstance(value, str) != (self.kind == "spine"):
                raise ValueError("This action belongs to a different backend")
        return self[value]

    def search(self, query: str) -> tuple[Action, ...]:
        """Return matching rows in source order, preserving their playback indices."""
        return tuple(a for a in self if a.matches(query)) if query else self._items

    def pairs(self, *, query: str = "") -> tuple[tuple[int, Motion], ...]:
        """Ordered (zero-based index, native motion) pairs."""
        return tuple((a.index, a.motion) for a in self.search(query))

    def as_dict(self, *, query: str = "") -> dict[str, int]:
        """Return an independent lookup from exact action keys to list positions."""
        return {a.key: a.index for a in self.search(query)}

    def to_list(self, *, query: str = "") -> list[dict[str, Any]]:
        return [
            {
                "index": a.index,
                "key": a.key,
                "label": a.label,
                "motion": list(a.motion) if isinstance(a.motion, tuple) else a.motion,
                "duration": a.duration,
            }
            for a in self.search(query)
        ]


def _pair(value: object) -> bool:
    return (
        isinstance(value, tuple)
        and len(value) == 2
        and isinstance(value[0], str)
        and type(value[1]) is int
        and value[1] >= 0
    )


def _spine_actions(
    names: Iterable[str], durations: Mapping[str, Any] | None = None
) -> ActionCatalog:
    def rows():
        for i, name in enumerate(names):
            d = durations.get(name) if durations is not None else None
            yield Action(
                i,
                name,
                name,
                name,
                float(d) if isinstance(d, (int, float)) and math.isfinite(d) and d >= 0 else None,
            )

    return ActionCatalog("spine", rows())


def _live_actions(
    motions: Iterable[tuple[str, int]],
    labels: Mapping[str, Sequence[str]] | None = None,
    durations: Mapping[str, Sequence[float | None]] | None = None,
) -> ActionCatalog:
    def rows():
        for index, (group, n) in enumerate(motions):
            key = f"{group}[{n}]"
            titles = labels.get(group, ()) if labels else ()
            title = titles[n] if n < len(titles) else ""
            times = durations.get(group, ()) if durations else ()
            yield Action(
                index,
                key,
                (group, n),
                f"{key} · {title}" if title else key,
                times[n] if n < len(times) else None,
            )

    return ActionCatalog("live2d", rows())


def _live_labels(settings: dict[str, Any]) -> dict[str, list[str]]:
    """Display names are optional. Never expose an absolute asset path in a label."""
    refs = settings.get("FileReferences")
    groups = refs.get("Motions") if isinstance(refs, dict) else None
    if groups is None:
        return {}
    if not isinstance(groups, dict):
        raise ValueError("Expected a Live2D motion group object")
    labels = {}
    for group, entries in groups.items():
        if not isinstance(entries, list):
            raise ValueError(f"Expected a motion list for {group!r}")
        names = []
        for i, entry in enumerate(entries):
            if not isinstance(entry, dict):
                raise ValueError(f"Invalid motion {group!r}[{i}]")
            name = entry.get("Name")
            if not isinstance(name, str) or not name.strip():
                file = entry.get("File", "")
                name = file.replace("\\", "/").rsplit("/", 1)[-1] if isinstance(file, str) else ""
                if name.lower().endswith(".motion3.json"):
                    name = name[: -len(".motion3.json")]
            names.append(name.strip())
        labels[group] = names
    return labels


def _runtime_actions(info: dict[str, Any]) -> ActionCatalog:
    if "motions" in info:
        return _live_actions(
            ((g, i) for g, n in info["motions"].items() for i in range(n)),
            info.get("motion_labels"),
            info.get("motion_durations"),
        )
    names = info.get("animations", {})
    return _spine_actions(names, names if isinstance(names, dict) else None)


def _file_actions(
    src: str | Path,
    *,
    kind: str = "auto",
    family: str | None = None,
    timeout: float = 30,
    extra: Mapping[str, Sequence[str]] | None = None,
) -> ActionCatalog:
    """Read only the entry point and skeleton. Never open textures or motion sidecars."""
    from .inspection import _inspect_binary
    from .spine.source import _get_skeleton

    kind = kind.lower()
    if kind not in ("auto", "live2d", "spine"):
        raise ValueError("Action enumeration requires Live2D or Spine")
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("timeout must be finite and positive")
    path = Path(src).expanduser().resolve(strict=True)
    data, doc = _get_skeleton(path)
    if (
        doc is not None
        and kind != "spine"
        and (
            "FileReferences" in doc or ("model" in doc and not isinstance(doc.get("skeleton"), str))
        )
    ):
        if family is not None:
            raise ValueError("family applies to Spine only")
        if "FileReferences" not in doc:
            from .live2d.resources import CUBISM_2

            raise ValueError(CUBISM_2)
        refs = doc["FileReferences"]
        if not isinstance(refs, dict) or not isinstance(refs.get("Moc"), str):
            raise ValueError("Expected a Live2D model settings file")
        labels = _live_labels(doc)
        for group, names in (extra or {}).items():
            labels.setdefault(group, []).extend(names)
        return _live_actions(
            ((g, i) for g, entries in labels.items() for i in range(len(entries))), labels
        )
    if kind == "live2d" or path.suffix.lower() in (".moc", ".moc3"):
        raise ValueError("Use the Live2D settings JSON that declares the motions")
    if doc and isinstance(doc.get("skeleton"), str) and doc.get("atlases"):
        data, doc = _get_skeleton((path.parent / doc["skeleton"]).resolve(strict=True))
    if doc is not None:
        from .spine.inspection import animation_names

        return _spine_actions(animation_names(doc, family))
    return _spine_actions(_inspect_binary(path, data, family, timeout).animations)
