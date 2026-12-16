"""Pixel formats, palettes, groups and blend modes of generated Aseprite files."""

import struct
import zlib

import pytest

import flet_anim as anim

RED, BLUE = (200, 0, 0, 255), (0, 0, 100, 255)


def chunk(kind, body):
    return struct.pack("<IH", 6 + len(body), kind) + body


def layer(name="L", *, bits=1, group=False, level=0, blend=0, opacity=255):
    body = struct.pack("<HHH4xHB3xH", bits, group, level, blend, opacity, len(name))
    return chunk(0x2004, body + name.encode())


def cel(pixels, size=(2, 1), *, on=0, at=(0, 0), opacity=255, z=0, packed=False):
    head = struct.pack("<HhhBHh5xHH", on, *at, opacity, 2 if packed else 0, z, *size)
    return chunk(0x2005, head + (zlib.compress(pixels) if packed else pixels))


def tilemap_layer(tileset=0, **options):
    plain = layer(group=2, **options)[6:]
    return chunk(0x2004, plain + struct.pack("<I", tileset))


def tileset(tiles, size=(1, 1), *, number=0, flags=6):
    count = len(tiles) // (size[0] * size[1] * 4)
    packed = zlib.compress(tiles)
    head = struct.pack("<IIIHHh14xH", number, flags, count, *size, 1, 1) + b"T"
    return chunk(0x2023, head + (struct.pack("<I", len(packed)) + packed if flags & 2 else b""))


def tilemap(*tiles, size=(2, 1), on=0, at=(0, 0)):
    head = struct.pack("<HhhBHh5xHH", on, *at, 255, 3, 0, *size)
    head += struct.pack("<H4I10x", 32, 0x1FFFFFFF, 1 << 31, 1 << 30, 1 << 29)
    return chunk(0x2005, head + zlib.compress(struct.pack(f"<{len(tiles)}I", *tiles)))


def linked(frame, *, on=0, at=(0, 0)):
    return chunk(0x2005, struct.pack("<HhhBHh5xH", on, *at, 255, 1, 0, frame))


def palette(*colors, first=0):
    body = struct.pack("<III8x", len(colors), first, first + len(colors) - 1)
    return chunk(0x2019, body + b"".join(struct.pack("<H4B", 0, *c) for c in colors))


def old_palette(kind, *colors, skip=0):
    body = struct.pack("<HBB", 1, skip, len(colors)) + b"".join(bytes(c) for c in colors)
    return chunk(kind, body)


def document(path, depth, *frames, flags=1, transparent=0):
    payload = b""
    for chunks in frames:
        body = b"".join(chunks)
        head = struct.pack("<IHHH2xI", 16 + len(body), 0xF1FA, len(chunks), 100, len(chunks))
        payload += head + body
    head = struct.pack(
        "<I5HIH", 128 + len(payload), 0xA5E0, len(frames), 2, 1, depth, flags, 100
    ).ljust(28, b"\0")
    path.write_bytes((head + bytes([transparent])).ljust(128, b"\0") + payload)
    return path


async def pixels(path, *times):
    """The two pixels of the picture at each time, with premultiplied alpha."""
    view = anim.Aseprite(path, width=2, height=1, loop=False)
    async with view.session() as session:
        frames = [await session.frame(delta) for delta in (0, *times)]
    found = [[tuple(f.pixels[i : i + 4]) for i in (0, 4)] for f in frames]
    return found if times else found[0]


@pytest.mark.parametrize("packed", [False, True])
async def test_indexed_colors_and_the_transparent_index(tmp_path, packed):
    colors = palette((9, 9, 9, 255), RED, BLUE)
    path = document(tmp_path / "a.ase", 8, [colors, layer(), cel(b"\0\1", packed=packed)])
    assert await pixels(path) == [(0, 0, 0, 0), RED]
    # A background layer has no transparent color.
    path = document(tmp_path / "b.ase", 8, [colors, layer(bits=9), cel(b"\0\2")])
    assert await pixels(path) == [(9, 9, 9, 255), BLUE]


async def test_old_palettes(tmp_path):
    path = document(
        tmp_path / "a.ase", 8, [old_palette(4, (200, 0, 0), skip=1), layer(), cel(b"\1\0")]
    )
    assert await pixels(path) == [RED, (0, 0, 0, 0)]
    # The oldest chunk has six bits per color. A modern palette wins over it.
    chunks = [old_palette(0x11, (63, 0, 21), skip=1), layer(), cel(b"\1\0")]
    assert (await pixels(document(tmp_path / "b.ase", 8, chunks)))[0] == (255, 0, 85, 255)
    chunks = [palette(RED, first=1), *chunks]
    assert (await pixels(document(tmp_path / "c.ase", 8, chunks)))[0] == RED


async def test_grayscale(tmp_path):
    path = document(tmp_path / "a.ase", 16, [layer(), cel(bytes((120, 255, 120, 0)))])
    assert await pixels(path) == [(120, 120, 120, 255), (0, 0, 0, 0)]


async def test_linked_cels_have_their_own_position(tmp_path):
    first = [layer(), cel(bytes(RED), (1, 1))]
    path = document(tmp_path / "a.ase", 32, first, [linked(0, at=(1, 0))])
    empty = (0, 0, 0, 0)
    assert await pixels(path, 0.1) == [[RED, empty], [empty, RED]]


async def test_groups_hide_and_fade_their_layers(tmp_path):
    def picture(flags=1, **options):
        chunks = [
            layer("G", group=True, **options),
            layer("child", level=1),
            cel(bytes(RED) * 2, on=1),
        ]
        return pixels(document(tmp_path / "a.ase", 32, chunks, flags=flags))

    assert await picture() == [RED, RED]
    assert await picture(bits=0) == [(0, 0, 0, 0)] * 2
    # The opacity of a group counts only if the file says that it is valid.
    assert await picture(opacity=0) == [RED, RED]
    assert await picture(flags=3, opacity=0) == [(0, 0, 0, 0)] * 2


@pytest.mark.parametrize(
    ("mode", "expected"),
    [
        (0, (100, 200, 50)),
        (1, (78, 78, 0)),
        (2, (222, 222, 50)),
        (4, (100, 100, 0)),
        (5, (200, 200, 50)),
        (6, (255, 255, 0)),
        (7, (115, 57, 0)),
        (8, (157, 189, 0)),
        (9, (190, 135, 0)),
        (10, (100, 100, 50)),
        (11, (143, 143, 50)),
        (12, (57, 172, 0)),
        (13, (179, 104, 29)),
        (14, (65, 165, 15)),
        (15, (234, 134, 34)),
        (16, (255, 255, 50)),
        (17, (100, 0, 0)),
        (18, (255, 128, 0)),
    ],
)
async def test_blend_modes(tmp_path, mode, expected):
    chunks = [
        layer("below"),
        layer("above", blend=mode),
        cel(bytes((200, 100, 0, 255)), (1, 1)),
        cel(bytes((100, 200, 50, 255)) * 2, on=1),
    ]
    left, right = await pixels(document(tmp_path / "a.ase", 32, chunks))
    assert all(abs(a - b) <= 1 for a, b in zip(left, (*expected, 255), strict=True))
    # Nothing is below the second pixel, so the mode does not matter there.
    assert right == (100, 200, 50, 255)


async def test_depth_order_and_unsupported_content(tmp_path):
    chunks = [layer("a"), layer("b"), cel(bytes(RED) * 2, z=2), cel(bytes(BLUE) * 2, on=1)]
    assert await pixels(document(tmp_path / "a.ase", 32, chunks)) == [RED, RED]
    chunks = [layer("a"), layer("b", blend=19), cel(bytes(RED) * 2), cel(bytes(BLUE) * 2, on=1)]
    with pytest.raises(anim.RenderError, match="blend mode 19"):
        await pixels(document(tmp_path / "b.ase", 32, chunks))


async def test_tilemaps(tmp_path):
    none = (0, 0, 0, 0)
    tiles = tileset(bytes(none) + bytes(RED) + bytes(BLUE))

    def picture(*chunks, **options):
        return pixels(document(tmp_path / "a.ase", 32, *chunks, **options))

    assert await picture([tiles, tilemap_layer(), tilemap(1, 2)]) == [RED, BLUE]
    # Tile 0 is empty, and so is a tile that the set does not have.
    assert await picture([tiles, tilemap_layer(), tilemap(0, 2)]) == [none, BLUE]
    assert await picture([tiles, tilemap_layer(), tilemap(2, 9)]) == [BLUE, none]
    # The order within a frame does not matter. Cels have a position and can be linked.
    chunks = [tilemap_layer(), tilemap(1, 2, at=(1, 0)), tiles]
    assert await picture(chunks) == [none, RED]
    path = document(tmp_path / "b.ase", 32, chunks, [linked(0)])
    assert await pixels(path, 0.1) == [[none, RED], [RED, BLUE]]
    # Early versions of the editor marked empty tiles in another way.
    old = tileset(bytes(RED) + bytes(BLUE), flags=2)
    assert await picture([old, tilemap_layer(), tilemap(0, 0xFFFFFFFF)]) == [RED, none]


@pytest.mark.parametrize(
    ("flips", "expected"),
    [
        ("", "ABCD"),
        ("x", "BADC"),
        ("y", "CDAB"),
        ("d", "ACBD"),
        # The diagonal comes first. These two turn the tile by a quarter.
        ("dx", "CADB"),
        ("dy", "BDAC"),
        ("dxy", "DBCA"),
    ],
)
def test_turned_tiles(flips, expected):
    from flet_anim.aseprite import Reader, Tileset

    colors = {name: (40 * i + 40, 0, 0, 255) for i, name in enumerate("ABCD")}
    data = b"".join(bytes(colors[name]) for name in "ABCD")
    tile = Tileset(Reader(tileset(data, (2, 2))[6:]), 32, 0).tile(0, *(f in flips for f in "xyd"))
    assert tile.tobytes() == b"".join(bytes(colors[name]) for name in expected)


async def test_tilemaps_without_their_tiles(tmp_path):
    for tiles in ([], [tileset(b"", flags=4)]):
        path = document(tmp_path / "a.ase", 32, [*tiles, tilemap_layer(), tilemap(1, 2)])
        with pytest.raises(anim.RenderError, match="does not contain the tileset"):
            await pixels(path)
    body = tilemap(1, 2, size=(2, 2))
    path = document(tmp_path / "b.ase", 32, [tileset(bytes(RED)), tilemap_layer(), body])
    with pytest.raises(anim.RenderError, match="Invalid compressed Aseprite"):
        await pixels(path)


async def test_indexed_tiles(tmp_path):
    packed = zlib.compress(b"\0\2")
    head = struct.pack("<IIIHHh14xH", 0, 6, 2, 1, 1, 1, 1) + b"T" + struct.pack("<I", len(packed))
    tiles = chunk(0x2023, head + packed)
    colors = palette((9, 9, 9, 255), RED, BLUE)
    path = document(tmp_path / "a.ase", 8, [colors, tiles, tilemap_layer(), tilemap(1, 0)])
    assert await pixels(path) == [BLUE, (0, 0, 0, 0)]
