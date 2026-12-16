"""Field order, images and notes about missing features of generated Lottie files."""

import asyncio
import base64
import io
import json
import random
import zipfile

import pytest
from PIL import Image

import flet_anim as anim

pytestmark = pytest.mark.skipif(not anim.available("lottie"), reason="Needs rlottie")
RED, BLUE, EMPTY = (255, 0, 0), (0, 0, 255), (0, 0, 0)


def fixed(value):
    return {"a": 0, "k": value}


def moving(first, last):
    ease = {"i": {"x": [0.8], "y": [0.8]}, "o": {"x": [0.2], "y": [0.2]}}
    return {"a": 1, "k": [{**ease, "t": 0, "s": first}, {"t": 10, "s": last}]}


def place(**changes):
    still = {"o": 100, "r": 0, "p": [50, 50, 0], "a": [0, 0, 0], "s": [100, 100, 100]}
    return {key: fixed(value) for key, value in still.items()} | changes


def bar(*extra):
    """A red bar, 80 wide and 20 high."""
    box = {"ty": "rc", "p": fixed([0, 0]), "s": fixed([80, 20]), "r": fixed(0)}
    fill = {"ty": "fl", "c": fixed([1, 0, 0, 1]), "o": fixed(100)}
    move = {"ty": "tr", **place(p=fixed([0, 0]), a=fixed([0, 0]), s=fixed([100, 100]))}
    return [{"ty": "gr", "it": [box, *extra, fill, move]}]


def layer(kind=4, **fields):
    shapes = {"shapes": bar()} if kind == 4 else {}
    return {"ty": kind, "ind": 1, "ip": 0, "op": 10, "st": 0, "ks": place(), **shapes, **fields}


def document(*layers, **fields):
    size = {"v": "5.7.0", "fr": 10, "ip": 0, "op": 10, "w": 100, "h": 100}
    return {**size, "assets": [], "layers": list(layers), **fields}


def image(folder="", name="a.png", size=(40, 40), **fields):
    asset = {"id": "i", "w": size[0], "h": size[1], "u": folder, "p": name, "e": 0}
    corner = place(p=fixed([0, 0, 0]))
    return document(layer(2, refId="i", ks=corner), assets=[asset], **fields)


def picture(size=(40, 40), kind="PNG"):
    output = io.BytesIO()
    Image.new("RGB", size, BLUE).save(output, kind)
    return output.getvalue()


async def draw(path, *points, at=0.0):
    """Colors at the points and the facts about the file."""
    async with anim.Lottie(path, width=100, height=100).session() as session:
        frame = await session.frame()
        if at:
            frame = await session.frame(at)
        colors = []
        for x, y in points:
            start = (y * frame.width + x) * 4
            red, green, blue, _ = frame.pixels[start : start + 4]
            # The renderer rounds colors, so keep only whether a channel is on.
            colors.append(tuple(255 * (c > 127) for c in (red, green, blue)))
        return colors, session.info


def write(path, doc):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc), encoding="utf-8")
    return path


def shuffled(value, order):
    if isinstance(value, list):
        return [shuffled(item, order) for item in value]
    if isinstance(value, dict):
        items = [(key, shuffled(item, order)) for key, item in value.items()]
        order.shuffle(items)
        return dict(items)
    return value


async def test_layers_turn_without_the_optional_3d_field(tmp_path):
    path = write(tmp_path / "a.json", document(layer(ks=place(r=fixed(90)))))
    colors, _ = await draw(path, (50, 15), (15, 50))
    assert colors == [RED, EMPTY]


@pytest.mark.parametrize("seed", range(4))
async def test_the_order_of_fields_does_not_matter(tmp_path, seed):
    split = {"s": True, "x": moving([50], [50]), "y": fixed(50)}
    doc = document(layer(ks=place(r=moving([0], [90]), p=split)))
    path = write(tmp_path / "a.json", shuffled(doc, random.Random(seed)))
    assert (await draw(path, (50, 15), (15, 50)))[0] == [EMPTY, RED]
    assert (await draw(path, (50, 15), (15, 50), at=0.95))[0] == [RED, EMPTY]


@pytest.mark.parametrize(
    ("folder", "name", "kind"),
    [
        ("", "a.png", "PNG"),
        ("images/", "a.jpg", "JPEG"),
        ("/images/", "a.webp", "WEBP"),
        ("images\\", "a.gif", "GIF"),
        ("图片/", "人物.png", "PNG"),
    ],
)
async def test_images_beside_the_file(tmp_path, folder, name, kind):
    path = write(tmp_path / "a.json", image(folder, name))
    target = tmp_path / folder.strip("/\\") / name
    target.parent.mkdir(exist_ok=True)
    target.write_bytes(picture(kind=kind))
    colors, info = await draw(path, (20, 20), (60, 60))
    assert colors == [BLUE, EMPTY] and not info["unsupported"]


@pytest.mark.parametrize("size", [(10, 10), (160, 80)])
async def test_images_fill_the_size_of_their_asset(tmp_path, size):
    path = write(tmp_path / "a.json", image())
    (tmp_path / "a.png").write_bytes(picture(size))
    assert (await draw(path, (2, 2), (37, 37), (45, 20)))[0] == [BLUE, BLUE, EMPTY]


async def test_archives_of_the_official_tool(tmp_path):
    path = tmp_path / "a.lottie"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("manifest.json", json.dumps({"animations": [{"id": "one"}]}))
        z.writestr("animations/one.json", json.dumps(image("/images/", "a.webp")))
        z.writestr("images/a.webp", picture(kind="WEBP"))
    assert (await draw(path, (20, 20)))[0] == [BLUE]


async def test_missing_and_remote_images(tmp_path):
    path = write(tmp_path / "a.json", image("images/"))
    with pytest.raises(anim.RenderError, match="Missing Lottie image: images/a.png"):
        await draw(path)
    write(path, image("https://example.com/"))
    with pytest.raises(anim.RenderError, match="cannot come from the web"):
        await draw(path)
    # An image that no layer shows is no reason to fail.
    doc = image("images/")
    doc["layers"] = [layer()]
    assert (await draw(write(path, doc), (50, 50)))[0] == [RED]


async def test_unreadable_images_are_left_out(tmp_path):
    svg = base64.b64encode(b"<svg/>").decode()
    doc = image(name=f"data:image/svg+xml;base64,{svg}")
    doc["layers"].append(layer(ind=2))
    colors, info = await draw(write(tmp_path / "a.json", doc), (50, 50))
    assert colors == [RED] and info["unsupported"] == ["some images"]


@pytest.mark.parametrize(
    ("fields", "expected"),
    [
        ({}, []),
        ({"ty": 5, "t": {}}, ["text"]),
        ({"bm": 1}, ["blend modes"]),
        ({"ef": [{"ty": 21, "ef": []}]}, ["effects"]),
        ({"ef": [{"ty": 21, "en": 0}, {"ty": 5}]}, []),
        ({"ks": place(r={"a": 0, "k": 0, "x": "time * 90"})}, ["expressions"]),
        ({"ks": place(sk=fixed(0), sa=fixed(0))}, []),
        ({"ks": place(sk=fixed(20))}, ["skew"]),
        ({"shapes": bar({"ty": "mm", "mm": 3}, {"ty": "pb"})}, ["merge paths", "pucker and bloat"]),
        ({"hd": True, "bm": 1}, []),
    ],
)
async def test_missing_features_are_named(tmp_path, fields, expected):
    path = write(tmp_path / "a.json", document(layer(**fields)))
    assert (await draw(path))[1]["unsupported"] == expected


async def test_broken_markers_do_not_stop_the_animation(tmp_path):
    good = {"cm": "wave", "tm": 2, "dr": 4}
    bad = [5, {"cm": ["x"], "tm": 0, "dr": 1}, {"cm": "late", "tm": "1", "dr": 1}]
    path = write(tmp_path / "a.json", document(layer(), markers=[*bad, good]))
    colors, info = await draw(path, (50, 50))
    assert colors == [RED] and list(info["animations"]) == ["wave"]
    write(path, document(layer(), markers=None))
    assert (await draw(path, (50, 50)))[0] == [RED]


async def test_wrong_documents(tmp_path):
    for doc in (document(), document(5), document(layer(), op="10"), document(layer(), op=0)):
        with pytest.raises(anim.RenderError, match="Expected a Lottie timeline"):
            await draw(write(tmp_path / "a.json", doc))


async def test_missing_features_reach_the_log(tmp_path, caplog):
    class Output:
        def __init__(self):
            self.loop = asyncio.get_running_loop()
            self.showing = asyncio.Event()
            self.showing.set()

        async def present(self, frame):
            pass

        def playback_ended(self, error):
            pass

    view = anim.Lottie(write(tmp_path / "a.json", document(layer(bm=1))), width=16, height=16)
    output = Output()
    view._attach_output(output)
    try:
        await view.flush(timeout=20)
    finally:
        view._detach_output(output)
        await view.wait_closed()
    assert "Lottie leaves out parts of the file: blend modes" in caplog.text
