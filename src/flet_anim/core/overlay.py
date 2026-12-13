"""Debug drawing is opt-in and never changes the underlying model or its hit tests."""

from PIL import Image, ImageDraw

from ..structure import BonePose, LayerMesh, ModelStructure


def paint(
    buffer: memoryview,
    width: int,
    height: int,
    *,
    mesh: LayerMesh | None = None,
    structure: ModelStructure | None = None,
    bones: tuple[BonePose, ...] = (),
    selected: str | None = None,
) -> None:
    # Work with the original premultiplied bytes. All markers are opaque, so
    # untouched pixels survive exactly, including fully transparent margins.
    image = Image.frombytes("RGBA", (width, height), bytes(buffer))
    draw = ImageDraw.Draw(image)
    stroke = max(1, round(min(width, height) / 360))
    if mesh is not None:
        for a, b, c in mesh.triangles:
            draw.line(
                (mesh.vertices[a], mesh.vertices[b], mesh.vertices[c], mesh.vertices[a]),
                fill="#FFD166",
                width=stroke,
            )
    if bones and structure:
        positions = {item.name: item for item in bones if item.active}
        for bone in structure.bones:
            if bone.name not in positions:
                continue
            node = positions[bone.name]
            if bone.parent in positions:
                draw.line((positions[bone.parent].start, node.start), fill="#2D999F", width=stroke)
        for item in sorted(positions.values(), key=lambda p: p.name == selected):
            focused = item.name == selected
            color = "#FFD166" if focused else "#65F4DB"
            size = (5 if focused else 3) * stroke
            x, y = item.start
            draw.line((item.start, item.end), fill=color, width=stroke * (4 if focused else 2))
            draw.ellipse(
                (x - size, y - size, x + size, y + size),
                fill=color,
                outline="#102433",
                width=stroke,
            )
            if focused:
                radius = size + stroke * 3
                draw.ellipse(
                    (x - radius, y - radius, x + radius, y + radius), outline=color, width=stroke
                )
    buffer[:] = image.tobytes()
