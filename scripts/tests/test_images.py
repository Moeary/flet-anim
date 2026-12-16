"""Frame times, frame sizes and named sequences of images and sprite sheets."""

import json
import re

import pytest
from PIL import Image

import flet_anim as anim
from flet_anim.pet._profile import _load_options

COLORS = ("red", "lime", "blue")


@pytest.mark.parametrize("suffix", ["gif", "png", "webp"])
@pytest.mark.parametrize(("claimed", "shown"), [(0, 100), (10, 100), (20, 20)])
async def test_very_short_frames_play_like_in_a_browser(tmp_path, suffix, claimed, shown):
    path = tmp_path / f"a.{suffix}"
    first, *others = [Image.new("RGB", (8, 8), color) for color in COLORS]
    first.save(path, save_all=True, append_images=others, duration=claimed)
    async with anim.AnimatedImage(path).session() as session:
        assert session.info["duration"] == pytest.approx(shown * 3 / 1000)
    async with anim.AnimatedImage(path, frame_rate=100).session() as session:
        assert session.info["duration"] == pytest.approx(0.03)


async def boxes(view, count):
    async with view.session() as session:
        frames = [await session.frame(1 / 12 if index else 0) for index in range(count)]
    return [frame.image().getbbox() for frame in frames]


async def test_frames_of_different_sizes_keep_their_scale(tmp_path):
    for index, side in enumerate((20, 10)):
        Image.new("RGBA", (side, side), "red").save(tmp_path / f"{index}.png")
    view = anim.ImageSequence(tmp_path, frame_rate=12, width=20, height=20)
    assert await boxes(view, 2) == [(0, 0, 20, 20), (5, 5, 15, 15)]

    Image.new("RGBA", (30, 20), "red").save(tmp_path / "sheet.png")
    rects = [{"x": 0, "y": 0, "w": 20, "h": 20}, {"x": 20, "y": 0, "w": 10, "h": 10}]
    document = {"frames": [{"frame": rect} for rect in rects], "meta": {"image": "sheet.png"}}
    (tmp_path / "sheet.json").write_text(json.dumps(document))
    view = anim.SpriteSheet(tmp_path / "sheet.json", frame_rate=12, width=20, height=20)
    assert await boxes(view, 2) == [(0, 0, 20, 20), (5, 5, 15, 15)]


@pytest.fixture
def grid(tmp_path):
    """Three colored cells and an empty one."""
    image = Image.new("RGBA", (16, 16))
    for index, color in enumerate(COLORS):
        image.paste(color, (index % 2 * 8, index // 2 * 8, index % 2 * 8 + 8, index // 2 * 8 + 8))
    image.save(tmp_path / "grid.png")
    return tmp_path / "grid.png"


async def colors(view, count):
    async with view.session() as session:
        frames = [await session.frame(1 / 12 if index else 0) for index in range(count)]
    names = {(255, 0, 0, 255): "red", (0, 255, 0, 255): "lime", (0, 0, 255, 255): "blue"}
    return [names.get(frame.image().getpixel((4, 4))) for frame in frames]


async def test_grids_name_animations_and_leave_out_empty_cells(grid):
    options = {"frame_size": (8, 8), "width": 8, "height": 8}
    assert await colors(anim.SpriteSheet(grid, **options), 4) == ["red", "lime", "blue", None]
    view = anim.SpriteSheet(grid, frame_count=3, **options)
    assert await colors(view, 4) == ["red", "lime", "blue", "red"]
    named = {"back": [2, 1], "still": range(1)}
    view = anim.SpriteSheet(grid, animations=named, tag="back", **options)
    assert await colors(view, 3) == ["blue", "lime", "blue"]
    async with view.session() as session:
        assert set(session.info["animations"]) == {"back", "still"}
        frame = await session.frame(0, ("animation", "still", True))
        assert frame.state["animation"] == "still"


async def test_pixi_files_name_their_animations(grid):
    frames = {
        color: {"frame": {"x": index % 2 * 8, "y": index // 2 * 8, "w": 8, "h": 8}}
        for index, color in enumerate(COLORS)
    }
    document = {
        "frames": frames,
        "animations": {"blink": ["blue", "red", "blue"]},
        "meta": {"image": "grid.png"},
    }
    path = grid.with_suffix(".json")
    path.write_text(json.dumps(document))
    view = anim.SpriteSheet(path, tag="blink", frame_rate=12, width=8, height=8)
    assert await colors(view, 3) == ["blue", "red", "blue"]
    document["animations"]["blink"].append("gone")
    path.write_text(json.dumps(document))
    with pytest.raises(anim.RenderError, match="missing frame 'gone'"):
        await colors(anim.SpriteSheet(path), 1)


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ({"frame_count": 0}, "positive whole number"),
        ({"frame_count": 1.5}, "positive whole number"),
        ({"animations": ["a"]}, "must map names"),
        ({"animations": {"a": []}}, "at least one frame"),
        ({"animations": {"a": "01"}}, "at least one frame"),
        ({"animations": {"a": [-1]}}, "frame numbers from 0"),
    ],
)
def test_wrong_sheet_options_are_rejected_at_once(grid, options, message):
    with pytest.raises(ValueError, match=message):
        anim.SpriteSheet(grid, frame_size=(8, 8), **options)


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ({"frame_count": 5}, "has 4 cells, not 5"),
        ({"animations": {"a": [4]}}, "outside source: 'a'"),
        ({"tag": "b"}, "Unknown animation: b. There is none"),
    ],
)
async def test_options_that_do_not_fit_the_sheet_are_explained(grid, options, message):
    with pytest.raises(anim.RenderError, match=re.escape(message)):
        await colors(anim.SpriteSheet(grid, frame_size=(8, 8), **options), 1)


def test_pet_layouts_keep_sheet_options(grid):
    view = anim.SpriteSheet(
        grid, frame_size=(8, 8), frame_count=3, animations={"a": range(2)}, tag="a"
    )
    saved = json.loads(json.dumps({"frame_count": 3, "animations": view._options["animations"]}))
    assert _load_options(grid.parent, "sheet", saved) == {
        "frame_count": 3,
        "animations": {"a": [0, 1]},
    }


async def test_a_damaged_frame_does_not_enlarge_the_canvas(grid):
    frames = [{"frame": {"x": 0, "y": 0, "w": 8, "h": side}} for side in (8, 10**9)]
    path = grid.with_suffix(".json")
    path.write_text(json.dumps({"frames": frames, "meta": {"image": "grid.png"}}))
    async with anim.SpriteSheet(path, width=8, height=8).session() as session:
        assert (await session.frame()).image().getbbox() == (0, 0, 8, 8)
        with pytest.raises(anim.RenderError, match="Sprite 1 is outside"):
            await session.frame(0.1)


def test_pet_layouts_reject_numbers_without_a_limit(grid):
    with pytest.raises(ValueError, match="Invalid sheet option: speed"):
        _load_options(grid.parent, "sheet", {"speed": 10**400})


def split_sheet(folder, style):
    """Frames walk_1 to walk_3 on two pages, in an order only their names tell."""
    records = []
    for page, colors_of_page in enumerate((("blue", "red"), ("lime",))):
        texture = Image.new("RGB", (16, 8))
        found = {}
        for place, color in enumerate(colors_of_page):
            texture.paste(Image.new("RGB", (8, 8), color), (place * 8, 0))
            name = f"walk_{COLORS.index(color) + 9}.png"
            found[name] = {"frame": {"x": place * 8, "y": 0, "w": 8, "h": 8}}
        texture.save(folder / f"page-{page}.png")
        records.append(found)
    if style == "phaser":
        pages = [
            {"image": f"page-{n}.png", "frames": [{"filename": k, **v} for k, v in found.items()]}
            for n, found in enumerate(records)
        ]
        (folder / "page-0.json").write_text(json.dumps({"textures": pages}))
    else:
        for n, found in enumerate(records):
            meta = {"image": f"page-{n}.png", "related_multi_packs": [f"page-{1 - n}.json"]}
            names = {"back": ["walk_11.png", "walk_10.png"]}
            document = {"frames": found, "meta": meta, "animations": names if n == 0 else {}}
            (folder / f"page-{n}.json").write_text(json.dumps(document))
    return folder / "page-0.json"


@pytest.mark.parametrize("style", ["phaser", "pixi"])
async def test_sheets_with_several_pages(tmp_path, style):
    path = split_sheet(tmp_path, style)
    assert anim.detect(path) == "sheet"
    view = anim.SpriteSheet(path, frame_rate=12, width=8, height=8)
    assert await colors(view, 3) == list(COLORS)
    # Every page belongs to the player, so an export must not replace it.
    with pytest.raises(FileExistsError, match="source file"):
        await view.export(tmp_path / "page-1.png", duration=0.1, overwrite=True)
    with pytest.raises(anim.RenderError, match="has several pages"):
        await colors(anim.SpriteSheet(tmp_path / "page-0.png", metadata=path), 1)


async def test_pages_share_animations_and_must_exist(tmp_path):
    path = split_sheet(tmp_path, "pixi")
    view = anim.SpriteSheet(path, tag="back", frame_rate=12, width=8, height=8)
    assert await colors(view, 2) == ["blue", "lime"]
    (tmp_path / "page-1.json").unlink()
    with pytest.raises(anim.RenderError, match=r"Missing page of the sprite sheet: page-1\.json"):
        await colors(anim.SpriteSheet(path), 1)


async def test_exports_end_when_pages_name_each_other(tmp_path):
    folder = tmp_path / "art"
    folder.mkdir()
    path = split_sheet(folder, "pixi")
    for n in (0, 1):
        page = folder / f"page-{n}.json"
        page.write_text(page.read_text().replace(f"page-{1 - n}.json", f"../art/page-{1 - n}.json"))
    target = tmp_path / "out.webp"
    target.write_bytes(b"old")
    await anim.SpriteSheet(path, width=8, height=8).export(target, duration=0.1, overwrite=True)
    assert target.read_bytes() != b"old"


async def test_a_damaged_frame_is_named(grid):
    good = {"frame": {"x": 0, "y": 0, "w": 8, "h": 8}}
    bad = {"frame": {"x": None, "y": 0, "w": 8, "h": 8}}
    path = grid.with_suffix(".json")
    path.write_text(json.dumps({"frames": [good, bad], "meta": {"image": "grid.png"}}))
    async with anim.SpriteSheet(path).session() as session:
        await session.frame()
        with pytest.raises(anim.RenderError, match=r"Could not draw frame 1 of grid\.json\. .*dam"):
            await session.frame(0.1)
