import importlib.util
import json
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest
from PIL import Image, ImageChops, ImageOps, ImageStat

import flet_anim as anim

BASE = Path(__file__).resolve().parents[2] / "examples/samples"


@pytest.mark.parametrize(
    ("src", "kind", "duration"),
    [
        ("orbit.gif", "gif", 1.44),
        ("orbit.webp", "webp", 1.44),
        ("orbit.apng", "apng", 1.44),
        ("sprites.json", "sheet", 1.44),
        ("sequence", "sequence", 1),
        ("scout.aseprite", "aseprite", 1.08),
        ("ray_ske.json", "dragonbones", 2),
    ],
)
async def test_player_selection_and_playback(src, kind, duration):
    assert anim.detect(BASE / src) == kind
    model = anim.Player(BASE / src, width=243, height=195, loop=False)
    async with model.session() as s:
        assert s.pid is None
        assert s.info["duration"] == pytest.approx(duration)
        start = await s.frame(0)
        assert start.image().getbbox() and len(start.pixels) == 243 * 195 * 4
        next_pose = await s.frame(0.2)
        assert start.pixels != next_pose.pixels
        end = await s.frame(3)
        assert end.state["completed"]
        reset = await s.frame(0, ("restart",))
        assert start.pixels == reset.pixels
        assert not reset.state["completed"]
        a = await s.frame(0, ("seek", 0.2))
        assert a.pixels == next_pose.pixels
        b = await s.frame(0, ("view", 0.5, 0, 0))
        assert b.pixels != a.pixels
        hit = await s.frame(0, ("hit", -1, 0))
        assert not hit.events[0][1]["inside"]
    with pytest.raises(anim.RenderError):
        await s.frame()


@pytest.mark.parametrize("src", ["orbs.json", "orbs.tgs", "orbs.lottie"])
async def test_lottie(src):
    if not importlib.util.find_spec("rlottie_python"):
        pytest.skip("Install the lottie extra")
    assert anim.detect(BASE / src) == "lottie"
    async with anim.Player(BASE / src, width=256, height=256).session() as s:
        a = await s.frame(0)
        b = await s.frame(0.5)
        assert a.image().getbbox() and a.pixels != b.pixels
        assert s.info["duration"] == pytest.approx(2)
        half = await s.frame(0, ("animation", "Half", False))
        assert half.state["duration"] == pytest.approx(1)
        assert (await s.frame(2)).state["completed"]


def test_dotlottie_selection(tmp_path):
    from flet_anim.lottie import _document

    path = tmp_path / "two.lottie"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("manifest.json", json.dumps({"initial": {"animation": "two"}}))
        for name in ("one", "two"):
            archive.writestr(f"a/{name}.json", json.dumps({"nm": name}))
    assert _document(path, None)["nm"] == "two"
    assert _document(path, "one")["nm"] == "one"
    with pytest.raises(ValueError, match="Unknown dotLottie animation"):
        _document(path, "missing")


def test_rive_api():
    model = anim.Player(BASE / "orbit.riv")
    assert isinstance(model, anim.Rive)
    model.pause()
    assert model.paused and model.content.content.speed_multiplier == 0
    model.speed = 2
    model.resume()
    assert model.content.content.speed_multiplier == 2
    model.set_animation("Drift")
    assert model.content.content.animations == ["Drift"]
    model.stop()
    assert model.paused
    model.restart()
    assert not model.paused


async def test_dragonbones_skin_animation_and_mask():
    async with anim.DragonBones(BASE / "ray_ske.json").session() as s:
        first = await s.frame()
        tinted = await s.frame(0, ("skin", "indigo"))
        assert first.pixels != tinted.pixels
        hidden = await s.frame(0, ("slot", "fin", False))
        assert hidden.pixels != tinted.pixels
        flick = await s.frame(0.4, ("animation", "Flick", True))
        assert flick.state["animation"] == "Flick" and flick.pixels != hidden.pixels
        bad = await s.frame(0, ("skin", "bad"))
        assert bad.events[0][0] == "error"


async def test_dragonbones_weighted_mesh(tmp_path):
    src = tmp_path / "mesh_ske.json"
    pic = Image.new("RGBA", (16, 16), "red")
    pic.save(tmp_path / "mesh.png")
    (tmp_path / "mesh_tex.json").write_text(
        json.dumps(
            {
                "imagePath": "mesh.png",
                "SubTexture": [{"name": "quad", "x": 0, "y": 0, "width": 16, "height": 16}],
            }
        )
    )
    part = {
        "name": "quad",
        "type": "mesh",
        "uvs": [0, 0, 1, 0, 1, 1, 0, 1],
        "vertices": [0, 0, 16, 0, 16, 16, 0, 16],
        "triangles": [0, 1, 2, 0, 2, 3],
        "weights": [1, 0, 1] * 4,
        "bonePose": [0, 1, 0, 0, 1, 0, 0],
    }
    arm = {
        "name": "mesh",
        "aabb": {"x": 0, "y": 0, "width": 64, "height": 64},
        "bone": [{"name": "root"}],
        "slot": [{"name": "panel", "parent": "root"}],
        "skin": [{"slot": [{"name": "panel", "display": [part]}]}],
        "animation": [
            {
                "name": "Slide",
                "duration": 24,
                "bone": [
                    {
                        "name": "root",
                        "translateFrame": [
                            {"x": 0, "duration": 12, "tweenEasing": 0},
                            {"x": 32, "duration": 12},
                        ],
                    }
                ],
            }
        ],
    }
    src.write_text(json.dumps({"armature": [arm]}))
    async with anim.Player(src, width=64, height=64).session() as s:
        assert (await s.frame(0)).image().getbbox() == (0, 0, 16, 16)
        assert (await s.frame(0.25)).image().getbbox() == (16, 0, 32, 16)


async def test_grid_and_json_match():
    async with (
        anim.Player(
            BASE / "sheet.png", frame_size=(144, 144), frame_rate=1000 / 60
        ).session() as grid,
        anim.Player(BASE / "sprites.json").session() as packed,
    ):
        for t in [0, 0.06, 0.5, 0.8]:
            assert (await grid.frame(t)).pixels == (await packed.frame(t)).pixels
        selected = await packed.frame(0.78, ("animation", "Bounce", True))
        assert selected.state["frame"] == 11


async def test_aseprite_tags_and_linked_cel():
    async with anim.Player(BASE / "scout.aseprite", width=48, height=48).session() as s:
        assert "Wink" in s.info["animations"]
        a = await s.frame(0)
        b = await s.frame(0, ("seek", 0.995))
        assert b.state["frame"] == 11
        assert b.image().getbbox()[1] < a.image().getbbox()[1]
        c = await s.frame(0.18, ("animation", "Wink", True))
        assert c.state["frame"] == 6 and c.state["animation"] == "Wink"


async def test_natural_and_explicit_sequence(tmp_path):
    for n in (10, 2, 4):
        Image.new("RGBA", (4, 4), (n, 0, 0, 255)).save(tmp_path / f"im{n}.png")
    async with anim.Player(tmp_path, width=4, height=4, frame_rate=10).session() as s:
        assert [(await s.frame(dt)).pixels[0] for dt in (0, 0.1, 0.1, 0.1)] == [2, 4, 10, 2]
    async with anim.Player(
        [tmp_path / "im10.png", tmp_path / "im2.png"], width=4, height=4
    ).session() as s:
        assert (await s.frame()).pixels[0] == 10


def test_detection_rejects_unknown(tmp_path):
    path = tmp_path / "model0.json"
    for obj, key in (
        ({"FileReferences": {"Moc": "a.moc3"}}, "live2d"),
        ({"model": "x.moc", "textures": ["x"]}, "live2d"),
        ({"skeleton": "abc", "atlases": [{}]}, "spine"),
    ):
        path.write_text(json.dumps(obj))
        assert anim.detect(path) == key
    path.write_text("{}")
    with pytest.raises(ValueError, match="Unknown animation"):
        anim.Player(path)
    with pytest.raises(ValueError):
        anim.Player(path, kind="bogus")


def test_no_eager_native_imports():
    code = "import sys, flet_anim; print({'OpenGL', 'numpy', 'glfw', 'rlottie_python'} & {*sys.modules})"
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    )
    assert result.stdout.strip() == "set()"


async def test_repeated_apng_scrubbing():
    async with anim.Player(BASE / "orbit.apng", width=144, height=144).session() as s:
        first = await s.frame(0)
        for time in (0.06, 0.12, 0.18, 0.24, 0.0, 0.24, 0.0, 0.4, 0.0):
            pose = await s.frame(0, ("seek", time))
            if time == 0:
                assert pose.pixels == first.pixels


def test_dragonbones_draw_order_and_deform():
    from flet_anim.dragonbones import _deform, _ordered

    assert _ordered(["front", "back", "hat"], [{"zOrder": [0, 2]}], 0) == ["back", "hat", "front"]
    original = {"vertices": [2, 4, 8, 10]}
    track = {
        "frame": [
            {"duration": 6, "tweenEasing": 0, "vertices": [4, 4]},
            {"duration": 6, "offset": 2, "vertices": [2, 6]},
        ]
    }
    assert _deform(original, track, 3, 12, True)["vertices"] == [4, 6, 9, 13]
    assert original["vertices"] == [2, 4, 8, 10]


@pytest.mark.parametrize("bend", [True, False])
def test_dragonbones_two_link_ik(bend):
    from flet_anim.dragonbones import IDENTITY, _ik, _point

    bones = {"upper": IDENTITY, "lower": (1, 0, 0, 1, 10, 0), "target": (1, 0, 0, 1, 10, 10)}
    definitions = {"upper": {}, "lower": {"parent": "upper", "length": 10}, "target": {}}
    _ik(
        bones,
        definitions,
        [{"bone": "lower", "target": "target", "bendPositive": bend, "chain": 1}],
    )
    assert _point(bones["lower"], 10, 0) == pytest.approx((10, 10))
    assert bones["lower"][4] == pytest.approx(10 if bend else 0)


def test_defensive_asset_checks(tmp_path):
    from flet_anim.aseprite import AsepriteSource
    from flet_anim.images import SheetSource

    truncated = tmp_path / "cut.ase"
    truncated.write_bytes((BASE / "scout.aseprite").read_bytes()[:155])
    with pytest.raises(ValueError, match="Aseprite"):
        AsepriteSource(truncated, None)
    with pytest.raises(ValueError, match="divide"):
        SheetSource(BASE / "sheet.png", (53, 29), 12, None, None)
    with pytest.raises(ValueError, match="Unknown animation kind"):
        anim.available("unknown")


@pytest.mark.parametrize("zoom", [1, 0.5])
async def test_mirrored_frames_flip_exactly(zoom):
    async with anim.Gif(anim.sample("gif"), width=160, height=120).session() as s:
        plain = (await s.frame(0, ("view", zoom, 0.2, 0))).image()
        turned = (await s.frame(0, ("mirror", True), ("view", zoom, -0.2, 0))).image()
        difference = ImageChops.difference(ImageOps.mirror(turned), plain)
        assert max(ImageStat.Stat(difference).mean) < 0.5 and plain.getbbox()
    view = anim.Gif(anim.sample("gif"), mirrored=True)
    assert view.mirrored
    view.set_mirrored(False)
    assert not view.mirrored and view._take_commands() == [("mirror", False)]
