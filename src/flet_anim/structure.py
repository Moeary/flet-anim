"""Immutable model inventories and pose snapshots. No native libraries are loaded here."""

from collections import defaultdict
from dataclasses import asdict, dataclass
from typing import Any, Literal, Self

Point = tuple[float, float]
Bounds = tuple[float, float, float, float]


@dataclass(frozen=True, slots=True)
class Bone:
    """A Spine bone in its local setup pose. Rotation and shear are degrees."""

    name: str
    parent: str | None
    index: int
    length: float = 0
    x: float = 0
    y: float = 0
    rotation: float = 0
    scale_x: float = 1
    scale_y: float = 1
    shear_x: float = 0
    shear_y: float = 0


@dataclass(frozen=True, slots=True)
class Part:
    """A Cubism part. Display info alone has no parent IDs."""

    id: str
    name: str
    index: int
    parent: str | None = None
    opacity: float | None = None


@dataclass(frozen=True, slots=True)
class Parameter:
    """A Live2D parameter, optionally named by the display-info document."""

    id: str
    name: str
    index: int
    group: str | None = None
    minimum: float | None = None
    maximum: float | None = None
    default: float | None = None


@dataclass(frozen=True, slots=True)
class Layer:
    """A Spine slot or a Live2D ArtMesh. IDs are stable within one model.

    Index is the source index. Order, when known, increases from back to front.
    None means unavailable or unassigned. Setup data never tracks a playing pose.
    """

    id: str
    name: str
    index: int
    kind: Literal["slot", "artmesh"]
    order: int | None = None
    bone: str | None = None
    attachment: str | None = None
    blend: str | None = None
    part: str | None = None
    texture: int | None = None
    vertices: int | None = None
    triangles: int | None = None
    masks: tuple[str, ...] | None = None
    opacity: float | None = None


@dataclass(frozen=True, slots=True)
class Attachment:
    """A Spine skin entry. Name is the slot key, path is the atlas region if applicable."""

    slot: str
    skin: str
    name: str
    kind: str
    path: str | None = None


@dataclass(frozen=True, slots=True)
class Constraint:
    """A Spine constraint that can be adjusted at runtime. Target is an IK goal bone."""

    name: str
    kind: Literal["ik", "transform", "path", "physics", "slider"]
    target: str | None = None


@dataclass(frozen=True, slots=True)
class LocalBone:
    """A Spine animation transform in local skeleton units and degrees."""

    name: str
    x: float
    y: float
    rotation: float
    scale_x: float
    scale_y: float
    shear_x: float
    shear_y: float


@dataclass(frozen=True, slots=True)
class LocalSlot:
    """Linear slot multipliers before attachment and renderer tint. -1 selects the setup frame."""

    name: str
    attachment: str | None
    color: tuple[float, float, float, float]
    dark: tuple[float, float, float] | None
    sequence: int
    deform: tuple[float, ...] | None


@dataclass(frozen=True, slots=True)
class LocalConstraint:
    """Spine constraint values using the same field names as set_constraint."""

    kind: str
    name: str
    values: tuple[tuple[str, float], ...]


@dataclass(frozen=True, slots=True)
class LocalPose:
    """Detached animation inputs to Spine world transforms. Slots run back to front."""

    bones: tuple[LocalBone, ...]
    slots: tuple[LocalSlot, ...]
    constraints: tuple[LocalConstraint, ...]

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Self:
        return cls(
            tuple(LocalBone(**row) for row in data["bones"]),
            tuple(
                LocalSlot(
                    row["name"],
                    row["attachment"],
                    tuple(row["color"]),
                    tuple(row["dark"]) if row["dark"] else None,
                    row["sequence"],
                    tuple(row["deform"]) if row["deform"] is not None else None,
                )
                for row in data["slots"]
            ),
            tuple(
                LocalConstraint(row["kind"], row["name"], tuple((k, v) for k, v in row["values"]))
                for row in data["constraints"]
            ),
        )


@dataclass(frozen=True, slots=True)
class Shape:
    """A posed Spine bounding box or point, in framebuffer pixels."""

    slot: str
    name: str
    kind: Literal["box", "point"]
    points: tuple[Point, ...]
    rotation: float = 0


def _subtree(nodes: list[tuple[str, str | None]], root: str, recursive: bool) -> set[str]:
    children: dict[str | None, list[str]] = defaultdict(list)
    for key, parent in nodes:
        children[parent].append(key)
    if not any(key == root for key, _ in nodes):
        raise KeyError(root)
    found = {root}
    pending = [root] if recursive else []
    while pending:
        for child in children.get(pending.pop(), ()):
            if child not in found:
                found.add(child)
                pending.append(child)
    return found


@dataclass(frozen=True, slots=True)
class TreeRow:
    """A flat tree row suitable for list widgets. Depth starts at zero."""

    kind: Literal["bone", "part", "slot", "artmesh"]
    id: str
    name: str
    depth: int


@dataclass(frozen=True, slots=True)
class ModelStructure:
    """Detached setup data. No GL context, file handles or SDK objects are retained."""

    kind: Literal["spine", "live2d"]
    version: str
    source: str
    layers: tuple[Layer, ...]
    bones: tuple[Bone, ...] = ()
    parts: tuple[Part, ...] = ()
    skins: tuple[str, ...] = ()
    attachments: tuple[Attachment, ...] = ()
    notes: tuple[str, ...] = ()
    parameters: tuple[Parameter, ...] = ()
    animations: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """Create a detached, JSON-serializable copy."""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Self:
        layers = []
        for item in data["layers"]:
            item = dict(item)
            if item.get("masks") is not None:
                item["masks"] = tuple(item["masks"])
            layers.append(Layer(**item))
        return cls(
            kind=data["kind"],
            version=data["version"],
            source=data["source"],
            layers=tuple(layers),
            bones=tuple(Bone(**b) for b in data.get("bones", ())),
            parts=tuple(Part(**p) for p in data.get("parts", ())),
            skins=tuple(data.get("skins", ())),
            attachments=tuple(Attachment(**a) for a in data.get("attachments", ())),
            notes=tuple(data.get("notes", ())),
            parameters=tuple(Parameter(**p) for p in data.get("parameters", ())),
            animations=tuple(data.get("animations", ())),
        )

    def bone(self, name: str) -> Bone:
        for bone in self.bones:
            if bone.name == name:
                return bone
        raise KeyError(name)

    def layer(self, identifier: str) -> Layer:
        for layer in self.layers:
            if layer.id == identifier:
                return layer
        raise KeyError(identifier)

    def part(self, identifier: str) -> Part:
        for part in self.parts:
            if part.id == identifier:
                return part
        raise KeyError(identifier)

    def list_bones(self, query: str = "", *, root: str | None = None) -> tuple[Bone, ...]:
        """Search names, optionally including only a root bone and its descendants."""
        names = (
            None if root is None else _subtree([(b.name, b.parent) for b in self.bones], root, True)
        )
        key = query.strip().casefold()
        return tuple(
            b for b in self.bones if (names is None or b.name in names) and key in b.name.casefold()
        )

    def list_parts(self, query: str = "") -> tuple[Part, ...]:
        key = query.strip().casefold()
        return tuple(p for p in self.parts if key in p.id.casefold() or key in p.name.casefold())

    def list_layers(
        self,
        query: str = "",
        *,
        bone: str | None = None,
        part: str | None = None,
        recursive: bool = True,
        top_first: bool = False,
    ) -> tuple[Layer, ...]:
        """Match IDs, labels, owners and attachment names without mutating the model."""
        if bone is not None and part is not None:
            raise ValueError("Choose either a Spine bone or a Live2D part")
        if part is not None and self.source == "display-info":
            raise ValueError("Part-to-ArtMesh links require the model, not its display info")
        bones = (
            None
            if bone is None
            else _subtree([(b.name, b.parent) for b in self.bones], bone, recursive)
        )
        parts = (
            None
            if part is None
            else _subtree([(p.id, p.parent) for p in self.parts], part, recursive)
        )
        key = query.strip().casefold()
        matching_parts = {part.id for part in self.list_parts(key)} if key else set()
        slots = {
            a.slot
            for a in self.attachments
            if key and (key in a.name.casefold() or key in (a.path or "").casefold())
        }
        matches = [
            layer
            for layer in self.layers
            if (bones is None or layer.bone in bones)
            and (parts is None or layer.part in parts)
            and (
                not key
                or layer.id in slots
                or layer.part in matching_parts
                or any(
                    key in value.casefold()
                    for value in (layer.id, layer.name, layer.part, layer.bone, layer.attachment)
                    if value
                )
            )
        ]
        if top_first:
            if any(layer.order is None for layer in matches):
                raise ValueError("Render order is unavailable for this model")
            matches.sort(key=lambda layer: layer.order or 0, reverse=True)
        return tuple(matches)

    def tree(self, query: str = "") -> tuple[TreeRow, ...]:
        """Return the hierarchy in display order, retaining parents of search hits."""
        roots: list[Bone | Part] = [*self.bones, *self.parts]
        branches: dict[str | None, list[Bone | Part | Layer]] = defaultdict(list)
        names = {b.name if isinstance(b, Bone) else b.id for b in roots}
        for node in roots:
            branches[node.parent if node.parent in names else None].append(node)
        for layer in self.layers:
            owner = layer.bone or layer.part
            branches[owner if owner in names else None].append(layer)
        key = query.strip().casefold()
        layers = {item.id for item in self.list_layers(key)} if key else set()
        stack = [(entry, 0) for entry in reversed(branches[None])]
        rows: list[TreeRow] = []
        while stack:
            entry, depth = stack.pop()
            if isinstance(entry, Layer):
                row = TreeRow(entry.kind, entry.id, entry.name, depth)
            else:
                if isinstance(entry, Bone):
                    row = TreeRow("bone", entry.name, entry.name, depth)
                else:
                    row = TreeRow("part", entry.id, entry.name, depth)
                stack.extend((child, depth + 1) for child in reversed(branches[row.id]))
            rows.append(row)
            if len(rows) > len(roots) + len(self.layers):
                raise ValueError("Invalid model hierarchy: duplicate or cyclic parent links")
        if len(rows) != len(roots) + len(self.layers):
            raise ValueError("Invalid model hierarchy: unreachable nodes")
        if not key:
            return tuple(rows)
        visible = []
        parent_depth = -1
        for row in reversed(rows):
            if (
                row.depth == parent_depth
                or key in row.id.casefold()
                or key in row.name.casefold()
                or (row.kind in ("slot", "artmesh") and row.id in layers)
            ):
                visible.append(row)
                parent_depth = row.depth - 1
        return tuple(reversed(visible))

    def attachments_for(self, slot: str, *, skin: str | None = None) -> tuple[Attachment, ...]:
        """List explicit skin entries. No implicit fallback to the default skin."""
        if self.layer(slot).kind != "slot":
            raise ValueError("Only Spine slots have attachments")
        if skin is not None and skin not in self.skins:
            raise KeyError(skin)
        return tuple(
            a for a in self.attachments if a.slot == slot and (skin is None or a.skin == skin)
        )


@dataclass(frozen=True, slots=True)
class BonePose:
    """Bone origin and tip, in physical pixels with a top-left origin."""

    name: str
    start: Point
    end: Point
    active: bool


@dataclass(frozen=True, slots=True)
class LayerPose:
    """Geometry at a specific frame. A bounding box is not an alpha hit test."""

    id: str
    order: int | None
    attachment: str | None
    visible: bool | None
    bounds: Bounds | None


@dataclass(frozen=True, slots=True)
class ModelPose:
    """A read-only view of the latest rendered frame. No time is advanced."""

    time: float
    width: int
    height: int
    layers: tuple[LayerPose, ...]
    bones: tuple[BonePose, ...] = ()

    def bone(self, name: str) -> BonePose:
        for bone in self.bones:
            if bone.name == name:
                return bone
        raise KeyError(name)

    def layer(self, identifier: str) -> LayerPose:
        for layer in self.layers:
            if layer.id == identifier:
                return layer
        raise KeyError(identifier)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Self:
        return cls(
            data["time"],
            data["width"],
            data["height"],
            tuple(
                LayerPose(
                    layer["id"],
                    layer["order"],
                    layer["attachment"],
                    layer["visible"],
                    tuple(layer["bounds"]) if layer["bounds"] is not None else None,
                )
                for layer in data["layers"]
            ),
            tuple(
                BonePose(b["name"], tuple(b["start"]), tuple(b["end"]), b["active"])
                for b in data["bones"]
            ),
        )


@dataclass(frozen=True, slots=True)
class LayerMesh:
    """Current mesh in physical pixels. Triangles index into vertices."""

    id: str
    vertices: tuple[Point, ...]
    triangles: tuple[tuple[int, int, int], ...]

    @property
    def bounds(self) -> Bounds | None:
        if not self.vertices:
            return None
        x, y = zip(*self.vertices, strict=True)
        return min(x), min(y), max(x), max(y)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Self:
        return cls(
            data["id"],
            tuple(tuple(v) for v in data["vertices"]),
            tuple(tuple(t) for t in data["triangles"]),
        )
