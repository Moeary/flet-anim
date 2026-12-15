"""Read setup data through Cubism Core and optional display metadata."""

import json
from dataclasses import replace
from pathlib import Path

from ..structure import ModelStructure, Parameter, Part
from .resources import CUBISM_2


def _records(data, name):
    rows = data.get(name)
    if isinstance(rows, list):
        for row in rows:
            if isinstance(row, dict) and isinstance(row.get("Id"), str) and row["Id"]:
                yield row


def _names(data, name):
    return {
        r["Id"]: r["Name"]
        for r in _records(data, name)
        if isinstance(r.get("Name"), str) and r["Name"].strip()
    }


def _display_labels(model: ModelStructure, data: dict) -> ModelStructure:
    names = _names(data, "Parts")
    parameters = _names(data, "Parameters")
    groups = _names(data, "ParameterGroups")
    owners = {r["Id"]: r.get("GroupId") for r in _records(data, "Parameters")}

    def label(parameter):
        group = owners.get(parameter.id)
        return replace(
            parameter,
            name=parameters.get(parameter.id, parameter.id),
            group=groups.get(group, group) if isinstance(group, str) and group else None,
        )

    return replace(
        model,
        parts=tuple(replace(p, name=names.get(p.id, p.id)) for p in model.parts),
        parameters=tuple(label(p) for p in model.parameters),
    )


def from_display(data: dict) -> ModelStructure:
    if not isinstance(data, dict) or not any(
        isinstance(data.get(k), list) for k in ("Parts", "Parameters")
    ):
        raise ValueError("Invalid Cubism display-info document")
    return _display_labels(
        ModelStructure(
            "live2d",
            str(data.get("Version", "")),
            "display-info",
            (),
            parts=tuple(Part(r["Id"], r["Id"], i) for i, r in enumerate(_records(data, "Parts"))),
            parameters=tuple(
                Parameter(r["Id"], r["Id"], i) for i, r in enumerate(_records(data, "Parameters"))
            ),
            notes=("Display info supplies labels only, without meshes or parent links.",),
        ),
        data,
    )


def labels(model: ModelStructure, path: Path, settings: dict) -> ModelStructure:
    """Only declared and same-stem sidecars are used, never another model's labels."""
    refs = settings.get("FileReferences") or {}
    if not isinstance(refs, dict):
        return model
    notes = list(model.notes)
    for key in ("DisplayInfo", "UserData"):
        relative = refs.get(key)
        if isinstance(relative, str) and relative:
            sidecar = path.parent / relative
        elif path.name.lower().endswith((".model3.json", ".moc3")):
            ext = ".moc3" if path.suffix.lower() == ".moc3" else ".model3.json"
            suffix = ".cdi3.json" if key == "DisplayInfo" else ".user3.json"
            sidecar = path.with_name(path.name[: -len(ext)] + suffix)
            if not sidecar.is_file():
                continue
        else:
            continue
        try:
            data = json.loads(sidecar.read_text(encoding="utf-8-sig"))
            if not isinstance(data, dict):
                raise ValueError("Expected an object")
        except (OSError, ValueError):
            notes.append(f"Could not read optional {key} labels.")
            continue
        if key == "DisplayInfo":
            model = _display_labels(model, data)
        else:
            tags = {
                r["Id"]: r["Value"]
                for r in _records(data, "UserData")
                if r.get("Target") == "ArtMesh"
                and isinstance(r.get("Value"), str)
                and r["Value"].strip()
            }
            model = replace(
                model,
                layers=tuple(
                    replace(layer, name=tags.get(layer.id, layer.id)) for layer in model.layers
                ),
            )
    return replace(model, notes=tuple(notes))


def read_live(path: Path, core: str | None) -> ModelStructure:
    """Read setup geometry without opening texture, physics or motion resources."""
    from ._core import read_core
    from .runtime import require_core

    if path.suffix.lower() == ".moc3":
        moc, settings = path, {}
    else:
        settings = json.loads(path.read_text(encoding="utf-8-sig"))
        if isinstance(settings, dict) and "model" in settings and "textures" in settings:
            raise ValueError(CUBISM_2)
        refs = settings.get("FileReferences") if isinstance(settings, dict) else None
        name = refs.get("Moc") if isinstance(refs, dict) else None
        if not isinstance(name, str) or not name.lower().endswith(".moc3"):
            raise ValueError("Inspection requires a .moc3 file or a .model3.json that names one")
        moc = (path.parent / name).resolve(strict=True)
    with moc.open("rb") as stream:
        if stream.read(4) != b"MOC3":
            raise ValueError("Invalid Cubism MOC3 header")
    return labels(read_core(moc, require_core(core)), path, settings)
