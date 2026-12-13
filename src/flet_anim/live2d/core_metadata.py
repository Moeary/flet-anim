"""Optional, read-only Cubism Core queries in an isolated worker.

Only public Core functions are called. The library path is supplied by the
application, never by model data. A separate default-pose model is used so no
private live2d-py handles or SDK-specific Python object layouts are involved.
"""

import ctypes as c
from pathlib import Path

from ..structure import Layer, ModelStructure, Parameter, Part


def _buffer(size: int, alignment: int):
    if not 0 < size <= 512 * 1024 * 1024:
        raise ValueError(f"Invalid Cubism buffer size: {size}")
    memory = c.create_string_buffer(size + alignment - 1)
    addr = (c.addressof(memory) + alignment - 1) & -alignment
    return memory, addr


def read_core(moc: Path, library: str) -> ModelStructure:
    dll = c.CDLL(str(Path(library).resolve(strict=True)))
    pointer, integer, uint = c.c_void_p, c.c_int, c.c_uint

    def call(name, result, types, *args):
        try:
            fn = getattr(dll, "csm" + name)
        except AttributeError as exc:
            raise ValueError(f"Cubism Core is missing csm{name}") from exc
        fn.argtypes = types
        fn.restype = result
        return fn(*args)

    size = moc.stat().st_size
    moc_mem, src = _buffer(size, 64)
    data = moc.read_bytes()
    if len(data) != size or not data.startswith(b"MOC3"):
        raise ValueError("Invalid Cubism MOC3 file")
    c.memmove(src, data, size)
    if not call("HasMocConsistency", integer, [pointer, uint], src, size):
        raise ValueError("Cubism Core rejected an inconsistent or unsupported MOC3 file")
    asset = call("ReviveMocInPlace", pointer, [pointer, uint], src, size)
    if not asset:
        raise ValueError("Cubism Core could not load this MOC3 version")
    size = call("GetSizeofModel", uint, [pointer], asset)
    model_mem, dest = _buffer(size, 16)
    model = call("InitializeModelInPlace", pointer, [pointer, pointer, uint], asset, dest, size)
    if not model:
        raise ValueError("Cubism Core could not initialize the model")

    def get(name, value_type=integer):
        return call("Get" + name, value_type, [pointer], model)

    def array(name, value_type=integer, *, optional=False):
        if optional and not hasattr(dll, "csmGet" + name):
            return None
        return get(name, c.POINTER(value_type))

    def ids(prefix):
        count = get(prefix + "Count")
        names = array(prefix + "Ids", c.c_char_p)
        return [names[i].decode("utf-8") for i in range(count)]

    param_ids = ids("Parameter")
    defaults = array("ParameterDefaultValues", c.c_float)
    values = array("ParameterValues", c.c_float)
    lower = array("ParameterMinimumValues", c.c_float)
    upper = array("ParameterMaximumValues", c.c_float)
    parameters = []
    for i, name in enumerate(param_ids):
        values[i] = defaults[i]
        parameters.append(Parameter(name, name, i, None, lower[i], upper[i], defaults[i]))
    call("UpdateModel", None, [pointer], model)
    part_ids = ids("Part")
    mesh_ids = ids("Drawable")

    def owner(indices, i):
        if indices and 0 <= indices[i] < len(part_ids):
            return part_ids[indices[i]]
        return None

    parent = array("PartParentPartIndices", optional=True)
    opacity = array("PartOpacities", c.c_float)
    parts = tuple(
        Part(name, name, i, owner(parent, i), float(opacity[i])) for i, name in enumerate(part_ids)
    )
    mesh_parent = array("DrawableParentPartIndices", optional=True)
    orders = array("RenderOrders", optional=True) or array("DrawableRenderOrders", optional=True)
    textures = array("DrawableTextureIndices")
    vertices = array("DrawableVertexCounts")
    counts = array("DrawableIndexCounts")
    mask_counts = array("DrawableMaskCounts")
    masks = array("DrawableMasks", c.POINTER(integer))
    alpha = array("DrawableOpacities", c.c_float)
    layers = []
    for i, name in enumerate(mesh_ids):
        mask_ids = tuple(mesh_ids[masks[i][j]] for j in range(mask_counts[i]))
        layers.append(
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
                masks=mask_ids,
                opacity=float(alpha[i]),
            )
        )
    # Keep both owners alive through the final native read.
    del model_mem, moc_mem
    notes = []
    if part_ids and (not parent or not mesh_parent):
        notes.append("This Core version does not expose all parent links.")
    if not orders:
        notes.append("This Core version does not expose setup render order.")
    return ModelStructure(
        "live2d",
        "3",
        "cubism-core",
        tuple(layers),
        parts=parts,
        parameters=tuple(parameters),
        notes=tuple(notes),
    )
