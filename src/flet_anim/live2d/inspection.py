"""Read public live2d-py model data and optional Cubism display metadata."""

import json
import os
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from ..structure import Layer, ModelStructure, Parameter, Part


def core_path(core: str | Path | None) -> str | None:
    """No implicit lookup beside a model or on the library search path."""
    value = core or os.environ.get("FLET_ANIM_CUBISM_CORE")
    return str(Path(value).expanduser().resolve()) if value else None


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


def from_sdk(model, parameters=None) -> ModelStructure:
    """Read mesh counts once, without transferring all vertex arrays."""
    if parameters is None:
        parameters = {
            name: (
                model.GetParamMinByIndex(i),
                model.GetParamMaxByIndex(i),
                model.GetParamDefaultByIndex(i),
            )
            for i, name in enumerate(model.GetParamIds())
        }
    return ModelStructure(
        "live2d",
        str(model.Version()),
        "live2d-sdk",
        tuple(
            Layer(
                name,
                name,
                i,
                "artmesh",
                vertices=model.GetDrawableVertexCount(i),
                triangles=model.GetDrawableVertexIndexCount(i) // 3,
            )
            for i, name in enumerate(model.GetDrawableIds())
        ),
        parts=tuple(Part(name, name, i) for i, name in enumerate(model.GetPartIds())),
        parameters=tuple(
            Parameter(name, name, i, None, *values)
            for i, (name, values) in enumerate(parameters.items())
        ),
        notes=(
            "ArtMeshes are in SDK index order. For parent links, masks and setup render order, "
            "supply a compatible Cubism Core library.",
        ),
    )


def _sdk_setup(path: Path) -> ModelStructure:
    from .runtime import open_sdk, sdk_installed

    if not sdk_installed():
        raise RuntimeError(
            "Install flet-anim[live2d] or run python -m flet_anim build-live2d on macOS"
        )
    with open_sdk() as sdk:
        instance = sdk.Model()
        try:
            instance.LoadModelJson(str(path), False)
            return from_sdk(instance)
        finally:
            del instance


def read_live(path: Path, core: str | None) -> ModelStructure:
    """Read setup geometry without opening texture, physics or motion resources."""
    standalone = path.suffix.lower() == ".moc3"
    settings = {} if standalone else json.loads(path.read_text(encoding="utf-8-sig"))
    refs = settings.get("FileReferences") or {}
    if not isinstance(refs, dict):
        raise ValueError("Invalid Cubism FileReferences")
    if standalone:
        moc = path
    elif isinstance(refs.get("Moc"), str) and refs["Moc"].lower().endswith(".moc3"):
        moc = (path.parent / refs["Moc"]).resolve(strict=True)
    else:
        if core:
            raise ValueError("Cubism Core inspection requires a .moc3 file")
        from .renderer import validate_source

        return labels(_sdk_setup(validate_source(str(path))), path, settings)
    with moc.open("rb") as stream:
        if stream.read(4) != b"MOC3":
            raise ValueError("Invalid Cubism MOC3 header")
    if core:
        from .core_metadata import read_core

        model = read_core(moc, core)
    else:
        # The binding takes a settings file even for non-rendering use. Only
        # write the reference to a private temporary directory, never the model.
        with TemporaryDirectory(prefix="flet-anim-inspect-") as temp:
            manifest = Path(temp) / "inspect.model3.json"
            manifest.write_text(
                json.dumps(
                    {"Version": 3, "FileReferences": {"Moc": moc.as_posix()}}, ensure_ascii=False
                ),
                encoding="utf-8",
            )
            model = _sdk_setup(manifest)
    return labels(model, path, settings)
