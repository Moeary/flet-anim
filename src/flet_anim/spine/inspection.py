"""Static Spine JSON inventory. No atlas, renderer or native library required."""

import math
from collections.abc import Callable
from typing import Any

from ..structure import Attachment, Bone, Layer, ModelStructure


def _name(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError(f"Missing or invalid {label}")
    return value


def _number(item: dict, key: str, default: float = 0) -> float:
    number = item.get(key, default)
    if type(number) not in (int, float) or not math.isfinite(number):
        raise ValueError(f"Invalid Spine bone property {key}")
    return float(number)


def animation_names(doc: dict, family: str | None = None) -> tuple[str, ...]:
    """Check just the skeleton identity and ordered animation keys."""
    header = doc.get("skeleton", {})
    if not isinstance(header, dict) or not isinstance(doc.get("bones"), list) or not doc["bones"]:
        raise ValueError("Expected a Spine skeleton with bones")
    version = str(header.get("spine", ""))
    if family and version and family != ".".join(version.split(".")[:2]):
        raise ValueError(f"Skeleton version {version} does not match requested runtime {family}")
    animations = doc.get("animations", {})
    if not isinstance(animations, dict) or not all(
        name and isinstance(value, dict) for name, value in animations.items()
    ):
        raise ValueError("Invalid Spine animations")
    return tuple(animations)


def read_json(
    doc: dict,
    family: str | None = None,
    *,
    check_region: Callable[[Attachment, Any], None] | None = None,
) -> ModelStructure:
    header = doc.get("skeleton", {})
    if not isinstance(header, dict):
        raise ValueError("Expected an unpacked Spine skeleton")
    version = str(header.get("spine", ""))
    detected = ".".join(version.split(".")[:2])
    if family and version and family != detected:
        raise ValueError(f"Skeleton version {version} does not match requested runtime {family}")
    bones = []
    known: set[str] = set()
    if not isinstance(doc.get("bones"), list) or not doc["bones"]:
        raise ValueError("Spine JSON has no bones")
    for i, bone in enumerate(doc["bones"]):
        if not isinstance(bone, dict):
            raise ValueError(f"Invalid Spine bone at index {i}")
        name = _name(bone.get("name"), "bone name")
        parent = bone.get("parent")
        if name in known:
            raise ValueError(f"Duplicate bone: {name}")
        if parent is not None and (not isinstance(parent, str) or parent not in known):
            raise ValueError(f"Unknown parent of bone {name}: {parent}")
        known.add(name)
        bones.append(
            Bone(
                name,
                parent,
                i,
                _number(bone, "length"),
                _number(bone, "x"),
                _number(bone, "y"),
                _number(bone, "rotation"),
                _number(bone, "scaleX", 1),
                _number(bone, "scaleY", 1),
                _number(bone, "shearX"),
                _number(bone, "shearY"),
            )
        )
    layers = []
    slots: set[str] = set()
    for i, slot in enumerate(doc.get("slots", [])):
        if not isinstance(slot, dict):
            raise ValueError(f"Invalid Spine slot at index {i}")
        name = _name(slot.get("name"), "slot name")
        owner = _name(slot.get("bone"), "slot bone")
        if name in slots:
            raise ValueError(f"Duplicate slot: {name}")
        if owner not in known:
            raise ValueError(f"Unknown bone of slot {name}: {owner}")
        slots.add(name)
        attachment = slot.get("attachment")
        if attachment is not None:
            _name(attachment, "slot attachment")
        layers.append(
            Layer(
                name,
                name,
                i,
                "slot",
                order=i,
                bone=owner,
                attachment=attachment,
                blend=slot.get("blend", "normal"),
            )
        )
    skins = doc.get("skins", [])
    if isinstance(skins, dict):
        skins = [{"name": name, "attachments": items} for name, items in skins.items()]
    if not isinstance(skins, list):
        raise ValueError("Invalid skins array")
    skin_names = []
    entries = []
    for skin in skins:
        if not isinstance(skin, dict) or not isinstance(skin.get("attachments", {}), dict):
            raise ValueError("Invalid Spine skin")
        skin_name = _name(skin.get("name"), "skin name")
        if skin_name in skin_names:
            raise ValueError(f"Duplicate skin: {skin_name}")
        skin_names.append(skin_name)
        for slot_name, group in skin.get("attachments", {}).items():
            if slot_name not in slots or not isinstance(group, dict):
                raise ValueError(f"Invalid attachment slot: {slot_name}")
            for key, item in group.items():
                if not isinstance(item, dict):
                    raise ValueError(f"Invalid attachment: {key}")
                kind = _name(item.get("type", "region"), "attachment type")
                path = item.get("path")
                if kind in ("mesh", "region", "linkedmesh"):
                    path = _name(item.get("path", item.get("name", key)), "attachment path")
                entry = Attachment(slot_name, skin_name, _name(key, "attachment key"), kind, path)
                entries.append(entry)
                if check_region and kind in ("mesh", "region", "linkedmesh"):
                    sequence = (
                        item.get("sequence")
                        if (detected or family) in ("4.1", "4.2", "4.3")
                        else None
                    )
                    check_region(entry, sequence)
    return ModelStructure(
        "spine",
        version or family or "",
        "spine-json",
        tuple(layers),
        tuple(bones),
        skins=tuple(skin_names),
        attachments=tuple(entries),
        animations=animation_names(doc, family),
    )
