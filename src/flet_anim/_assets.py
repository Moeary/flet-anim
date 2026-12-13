"""Shared static asset traversal for Model and validate_model."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .actions import _live_labels
from .catalog import ModelFile
from .live2d.inspection import from_display
from .model import ModelIssue, ModelResource, ModelValidation, _stamp
from .spine.inspection import read_json
from .spine.runtime import PINS
from .spine.source import _atlas_pages, _binary_version, _get_skeleton, _infer_atlas
from .structure import Attachment, ModelStructure

_READ_ERRORS = (OSError, ValueError, TypeError, OverflowError, RecursionError)


class _Files:
    def __init__(self, path: Path, images: bool):
        self.path = path
        self.images = images
        self.file: ModelFile | None = None
        self.structure: ModelStructure | None = None
        self.family: str | None = None
        self.resources: dict[tuple[str, Path], ModelResource] = {}
        self.issues: list[ModelIssue] = []
        self.motions: list[tuple[str, int]] = []
        self.motion_labels: dict[str, list[str]] = {}
        self.expressions: list[str] = []
        self.hit_areas: list[str] = []
        self._regions: set[str] = set()
        self._max_region_length = 0
        self._atlases = 0
        self._partial_atlas = False

    @property
    def report(self) -> ModelValidation:
        return ModelValidation(
            self.path,
            self.file.kind if self.file else "unknown",
            self.family,
            tuple(self.resources.values()),
            tuple(self.issues),
        )

    def issue(self, code: str, path: Path, message: str, required: bool = True) -> None:
        self.issues.append(ModelIssue("error" if required else "warning", code, path, message))

    def add(self, role: str, path: Path, required: bool = True) -> Path | None:
        key = role, path
        if key not in self.resources:
            resource = ModelResource(role, path, required, _stamp(path))
            self.resources[key] = resource
            if not resource.exists:
                self.issue("missing_file", path, f"Missing {role}: {path.name}", required)
            elif resource.stamp and resource.stamp[0] == 0:
                self.issue("empty_file", path, f"Empty {role}: {path.name}", required)
            elif role == "texture" and self.images:
                self.verify_image(path)
        return path if self.resources[key].exists else None

    def ref(
        self, role: str, name: Any, required: bool = True, *, base: Path | None = None
    ) -> Path | None:
        if isinstance(name, str) and name.strip() and "\0" not in name:
            try:
                return self.add(role, ((base or self.path.parent) / name).resolve(), required)
            except (OSError, RuntimeError, ValueError):
                pass
        self.issue("invalid_reference", self.path, f"Expected a file name for {role}", required)
        return None

    def verify_image(self, path: Path) -> None:
        from PIL import Image

        try:
            with Image.open(path) as image:
                image.verify()
        except (*_READ_ERRORS, SyntaxError, Image.DecompressionBombError) as exc:
            self.issue("invalid_texture", path, f"Invalid texture {path.name}: {exc}")

    def sidecar(self, role: str, name: Any, required: bool = True) -> None:
        path = self.ref(role, name, required)
        if path is None or (role == "motion" and path.suffix.lower() == ".mtn"):
            return
        try:
            doc = json.loads(path.read_text(encoding="utf-8-sig"))
            if not isinstance(doc, dict):
                raise ValueError("Expected a JSON object")
            if role == "display":
                self.structure = from_display(doc)
        except _READ_ERRORS as exc:
            self.issue("invalid_sidecar", path, f"Invalid {role} {path.name}: {exc}", required)

    def live(self, doc: dict[str, Any]) -> None:
        modern = "FileReferences" in doc
        self.file = ModelFile(self.path, "live2d", "model3" if modern else "model")
        refs = doc.get("FileReferences") if modern else doc
        if not isinstance(refs, dict):
            self.issue("invalid_settings", self.path, "Expected a FileReferences object")
            return
        name = refs.get("Moc" if modern else "model")
        moc = self.ref("moc", name)
        if isinstance(name, str) and not name.lower().endswith((".moc", ".moc3")):
            self.issue("invalid_moc", self.path, "Expected a .moc or .moc3 model")
        elif moc and moc.suffix.lower() == ".moc3":
            try:
                with moc.open("rb") as source:
                    if source.read(4) != b"MOC3":
                        self.issue("invalid_moc", moc, "Missing Cubism MOC3 header")
            except OSError as exc:
                self.issue("unreadable_file", moc, str(exc))
        textures = refs.get("Textures" if modern else "textures")
        if not isinstance(textures, list) or not textures:
            self.issue("invalid_textures", self.path, "Missing Live2D texture list")
        else:
            for texture in textures:
                self.ref("texture", texture)
        for field in ("Physics", "Pose", "UserData", "DisplayInfo"):
            key = (
                field
                if modern
                else {"UserData": "user_data", "DisplayInfo": "display_info"}.get(
                    field, field.lower()
                )
            )
            if refs.get(key) not in (None, ""):
                self.sidecar(
                    "display" if field == "DisplayInfo" else key.lower(),
                    refs[key],
                    field in ("Physics", "Pose"),
                )
            elif (
                modern
                and field in ("UserData", "DisplayInfo")
                and self.path.name.lower().endswith(".model3.json")
            ):
                suffix = ".cdi3.json" if field == "DisplayInfo" else ".user3.json"
                side = self.path.name[: -len(".model3.json")] + suffix
                if (self.path.parent / side).is_file():
                    self.sidecar("display" if field == "DisplayInfo" else "userdata", side, False)
        file_key = "File" if modern else "file"
        expressions = refs.get("Expressions" if modern else "expressions", [])
        if expressions is None:
            expressions = []
        if not isinstance(expressions, list):
            self.issue("invalid_expressions", self.path, "Expected an expression list")
        else:
            for item in expressions:
                label = item.get("Name" if modern else "name") if isinstance(item, dict) else None
                if not isinstance(label, str) or not label or label in self.expressions:
                    self.issue(
                        "invalid_expression", self.path, "Missing or duplicate expression name"
                    )
                else:
                    self.expressions.append(label)
                if isinstance(item, dict):
                    self.sidecar("expression", item.get(file_key))
        try:
            self.motion_labels = _live_labels(doc)
        except ValueError:
            pass  # Collect all invalid groups and entry diagnostics below.
        motions = refs.get("Motions" if modern else "motions", {})
        if motions is None:
            motions = {}
        if not isinstance(motions, dict):
            self.issue("invalid_motions", self.path, "Expected a motion group object")
        else:
            for group, entries in motions.items():
                if not isinstance(entries, list):
                    self.issue("invalid_motions", self.path, f"Expected a list for group {group!r}")
                    continue
                for index, entry in enumerate(entries):
                    if not isinstance(entry, dict):
                        self.issue(
                            "invalid_motion", self.path, f"Invalid motion {group!r}[{index}]"
                        )
                        continue
                    self.motions.append((group, index))
                    self.sidecar("motion", entry.get(file_key))
                    if sound := entry.get("Sound" if modern else "sound"):
                        self.ref("sound", sound, False)
        areas = doc.get("HitAreas" if modern else "hit_areas")
        if isinstance(areas, list):
            for entry in areas:
                area = entry.get("Name" if modern else "name") if isinstance(entry, dict) else None
                if isinstance(area, str) and area and area not in self.hit_areas:
                    self.hit_areas.append(area)

    def atlas(self, path: Path | None, mapping: Any = None) -> None:
        if not isinstance(mapping, list) and mapping is not None:
            self.issue("invalid_mapping", self.path, "Expected a texture list for atlas pages")
            mapping = []
        if mapping:
            for name in mapping:
                self.ref("texture", name)
        if path is None:
            self._partial_atlas = True
            return
        try:
            pages = _atlas_pages(path)
        except _READ_ERRORS as exc:
            self.issue("invalid_atlas", path, str(exc))
            self._partial_atlas = True
            return
        self._atlases += 1
        if mapping and len(mapping) != len(pages):
            self.issue(
                "page_count", path, f"{len(pages)} pages but {len(mapping)} texture mappings"
            )
        for page in pages:
            lines = page.splitlines()
            if not mapping:
                self.ref("texture", lines[0].strip(), base=path.parent)
            if len(lines) < 2 or not any(":" in item for item in lines[1:]):
                self.issue("invalid_atlas", path, f"Malformed atlas page {lines[0]!r}")
                self._partial_atlas = True
            for line in lines[1:]:
                # Page and region properties use key:value. Only bare lines name regions.
                if ":" not in line and (name := line.strip()):
                    self._regions.add(name)
                    self._max_region_length = max(self._max_region_length, len(name))

    def _region(self, entry: Attachment, sequence: Any) -> None:
        """Check region names across all pages without expanding unbounded sequences."""
        base = entry.path
        if not base:
            return
        location = f"skin {entry.skin!r}, slot {entry.slot!r}, attachment {entry.name!r}"
        if sequence is None:
            if base not in self._regions:
                self.issue(
                    "missing_region", self.path, f"Missing atlas region {base!r} for {location}"
                )
            return
        if not isinstance(sequence, dict):
            self.issue("invalid_sequence", self.path, f"Invalid region sequence for {location}")
            return
        count = sequence.get("count", 0)
        start = sequence.get("start", 1)
        digits = sequence.get("digits", 0)
        index = sequence.get("setupIndex", 0)
        if (
            not all(type(n) is int and n >= 0 for n in (count, start, digits, index))
            or index >= count
        ):
            self.issue("invalid_sequence", self.path, f"Invalid region sequence for {location}")
            return
        if count > len(self._regions) or len(base) + digits > self._max_region_length:
            self.issue(
                "missing_region",
                self.path,
                f"Atlas lacks the {count} regions of {base!r} for {location}",
            )
            return
        for n in range(start, start + count):
            name = base + str(n).zfill(digits)
            if name not in self._regions:
                self.issue(
                    "missing_region", self.path, f"Missing sequence region {name!r} for {location}"
                )
                break

    def spine(
        self, data: bytes, doc: dict | None, atlas: tuple[Path, ...], family: str | None
    ) -> None:
        skeleton: Path | None = self.path
        wrapper = bool(doc and isinstance(doc.get("skeleton"), str))
        self.file = ModelFile(
            self.path,
            "spine",
            "viewerex" if wrapper else ("spine-json" if doc is not None else "spine-binary"),
        )
        for path in atlas:
            self.atlas(self.add("atlas", path))
        if wrapper and doc:
            skeleton = self.ref("skeleton", doc["skeleton"])
            entries = doc.get("atlases")
            if not isinstance(entries, list) or not entries:
                self.issue("invalid_atlases", self.path, "Expected an array of ViewerEX atlases")
            elif not atlas:
                for item in entries:
                    if not isinstance(item, dict):
                        self.issue("invalid_atlas", self.path, "Invalid ViewerEX atlas entry")
                        continue
                    self.atlas(self.ref("atlas", item.get("atlas")), item.get("textures"))
            if skeleton is None:
                return
            data, doc = _get_skeleton(skeleton)
        if not atlas and not wrapper:
            try:
                path = _infer_atlas(self.path)
            except (ValueError, OSError) as exc:
                self.issue("atlas_required", self.path, str(exc))
            else:
                self.atlas(self.add("atlas", path))
        if doc is not None:
            try:
                check = self._region if self._atlases and not self._partial_atlas else None
                self.structure = read_json(doc, family, check_region=check)
            except _READ_ERRORS as exc:
                self.issue("invalid_skeleton", skeleton or self.path, str(exc))
                return
            version = self.structure.version
        else:
            version = _binary_version(data)
            if not version:
                self.issue(
                    "invalid_skeleton", skeleton or self.path, "No Spine binary version header"
                )
                return
        detected = ".".join(version.split(".")[:2])
        self.family = detected or family
        if family and detected and family != detected:
            self.issue("family_mismatch", self.path, f"Expected Spine {family}, found {version}")
        if self.family not in PINS:
            self.issue(
                "unsupported_version",
                self.path,
                f"Unsupported Spine version {version!r}. Supported: {', '.join(PINS)}",
            )


def scan(
    src: str | Path | ModelFile,
    kind: str,
    atlas: tuple[Path, ...],
    family: str | None,
    images: bool,
) -> _Files:
    kind = kind.lower()
    if kind not in ("auto", "live2d", "spine"):
        raise ValueError("Model checks require Live2D or Spine")
    if isinstance(src, ModelFile):
        if kind == "auto":
            kind = src.kind
        src = src.path
    path = Path(src).expanduser().resolve()
    files = _Files(path, images)
    if not files.add("entry", path):
        return files
    try:
        data, doc = _get_skeleton(path)
        if kind == "auto":
            if doc and ("FileReferences" in doc or "model" in doc and "textures" in doc):
                kind = "live2d"
            elif (doc and ("bones" in doc or isinstance(doc.get("skeleton"), str))) or (
                doc is None and _binary_version(data)
            ):
                kind = "spine"
        if kind == "live2d" and doc is not None:
            files.live(doc)
        elif kind == "spine":
            files.spine(data, doc, atlas, family)
        else:
            files.issue("unknown_format", path, "Expected Live2D settings or a Spine skeleton")
    except _READ_ERRORS as exc:
        files.issue("invalid_document", path, str(exc))
    if kind == "live2d" and (atlas or family):
        raise ValueError("atlas and family apply to Spine only")
    return files
