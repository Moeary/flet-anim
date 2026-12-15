"""Read access to the proprietary Cubism Core through its public C functions.

The library is the one named by the application or installed by build-live2d,
never one supplied by a model. FletAnim does not distribute it.
"""

import ctypes as c
from pathlib import Path
from typing import Any

from ..structure import Layer, ModelStructure, Parameter, Part

P, Int, UInt, F = c.c_void_p, c.c_int, c.c_uint, c.c_float
_MOC_VERSIONS = {1: "3.0", 2: "3.3", 3: "4.0", 4: "4.2", 5: "5.0", 6: "5.3"}


class _Point(c.Structure):
    _fields_ = [("x", F), ("y", F)]


def _buffer(size: int, alignment: int):
    if not 0 < size <= 512 * 1024 * 1024:
        raise ValueError(f"Invalid Cubism buffer size: {size}")
    memory = c.create_string_buffer(size + alignment - 1)
    addr = (c.addressof(memory) + alignment - 1) & -alignment
    return memory, addr


class Core:
    """Setup data and live arrays of a csmModel pointer."""

    def __init__(self, library: str | Path):
        self.path = Path(library).resolve(strict=True)
        self.dll = c.CDLL(str(self.path))
        value = self.call("GetVersion", UInt, [])
        self.version = f"{value >> 24}.{value >> 16 & 255}.{value & 65535}"

    def address(self, name: str) -> int | None:
        return c.cast(getattr(self.dll, name), P).value if hasattr(self.dll, name) else None

    def call(self, name: str, result: Any, types: list[Any], *args: Any) -> Any:
        try:
            fn = getattr(self.dll, "csm" + name)
        except AttributeError as exc:
            raise ValueError(f"Cubism Core is missing csm{name}") from exc
        fn.argtypes = types
        fn.restype = result
        return fn(*args)

    def count(self, model: int, kind: str) -> int:
        return self.call(f"Get{kind}Count", Int, [P], model)

    def array(self, model: int, name: str, kind: Any = Int, *, optional: bool = False) -> Any:
        """A pointer that stays valid, with current values, as long as the model."""
        if optional and not hasattr(self.dll, "csmGet" + name):
            return None
        return self.call("Get" + name, c.POINTER(kind), [P], model)

    def ids(self, model: int, kind: str) -> list[str]:
        names = self.array(model, kind + "Ids", c.c_char_p)
        return [names[i].decode("utf-8") for i in range(self.count(model, kind))]

    def canvas(self, model: int) -> tuple[float, float, float, float]:
        """Width, height and center offset in model units."""
        size, origin, scale = _Point(), _Point(), F()
        self.call(
            "ReadCanvasInfo",
            None,
            [P, c.POINTER(_Point), c.POINTER(_Point), c.POINTER(F)],
            model,
            size,
            origin,
            scale,
        )
        unit = scale.value or 1.0
        return (
            size.x / unit,
            size.y / unit,
            (size.x / 2 - origin.x) / unit,
            (origin.y - size.y / 2) / unit,
        )

    def moc_version(self, data: bytes) -> str:
        """The Cubism Editor generation that a MOC3 file requires."""
        value = self.call("GetMocVersion", UInt, [c.c_char_p, UInt], data, len(data))
        return _MOC_VERSIONS.get(value, str(value))

    def describe(self, model: int, version: str) -> ModelStructure:
        """Names, hierarchy, masks and setup order of an updated default pose."""
        lower = self.array(model, "ParameterMinimumValues", F)
        upper = self.array(model, "ParameterMaximumValues", F)
        default = self.array(model, "ParameterDefaultValues", F)
        parameters = tuple(
            Parameter(name, name, i, None, lower[i], upper[i], default[i])
            for i, name in enumerate(self.ids(model, "Parameter"))
        )
        part_ids, mesh_ids = self.ids(model, "Part"), self.ids(model, "Drawable")

        def owner(indices, i):
            return part_ids[indices[i]] if indices and 0 <= indices[i] < len(part_ids) else None

        parent = self.array(model, "PartParentPartIndices", optional=True)
        opacity = self.array(model, "PartOpacities", F)
        mesh_parent = self.array(model, "DrawableParentPartIndices", optional=True)
        # Core 6 orders ArtMeshes together with off-screen Part groups.
        orders = self.array(model, "RenderOrders", optional=True) or self.array(
            model, "DrawableRenderOrders", optional=True
        )
        textures = self.array(model, "DrawableTextureIndices")
        vertices = self.array(model, "DrawableVertexCounts")
        counts = self.array(model, "DrawableIndexCounts")
        mask_counts = self.array(model, "DrawableMaskCounts")
        masks = self.array(model, "DrawableMasks", c.POINTER(Int))
        alpha = self.array(model, "DrawableOpacities", F)
        notes = []
        if part_ids and (not parent or not mesh_parent):
            notes.append("This Core version does not expose all parent links.")
        if not orders:
            notes.append("This Core version does not expose setup render order.")
        return ModelStructure(
            "live2d",
            version,
            "cubism-core",
            tuple(
                Layer(
                    name,
                    name,
                    i,
                    "artmesh",
                    order=int(orders[i]) if orders else None,
                    part=owner(mesh_parent, i),
                    texture=int(textures[i]),
                    vertices=int(vertices[i]),
                    triangles=int(counts[i]) // 3,
                    masks=tuple(mesh_ids[masks[i][j]] for j in range(mask_counts[i])),
                    opacity=float(alpha[i]),
                )
                for i, name in enumerate(mesh_ids)
            ),
            parts=tuple(
                Part(name, name, i, owner(parent, i), float(opacity[i]))
                for i, name in enumerate(part_ids)
            ),
            parameters=parameters,
            notes=tuple(notes),
        )


def read_core(moc: Path, library: str | Path) -> ModelStructure:
    """Inspect a default pose without the rendering bridge or a GL context."""
    core = Core(library)
    data = moc.read_bytes()
    if not data.startswith(b"MOC3"):
        raise ValueError("Invalid Cubism MOC3 file")
    size = len(data)
    moc_mem, src = _buffer(size, 64)
    c.memmove(src, data, size)
    if not core.call("HasMocConsistency", Int, [P, UInt], src, size):
        raise ValueError("Cubism Core rejected an inconsistent or unsupported MOC3 file")
    asset = core.call("ReviveMocInPlace", P, [P, UInt], src, size)
    if not asset:
        raise ValueError("Cubism Core could not load this MOC3 version")
    size = core.call("GetSizeofModel", UInt, [P], asset)
    model_mem, dest = _buffer(size, 16)
    model = core.call("InitializeModelInPlace", P, [P, P, UInt], asset, dest, size)
    if not model:
        raise ValueError("Cubism Core could not initialize the model")
    core.call("UpdateModel", None, [P], model)
    result = core.describe(model, core.moc_version(data))
    # Keep both owners alive through the final native read.
    del model_mem, moc_mem
    return result
