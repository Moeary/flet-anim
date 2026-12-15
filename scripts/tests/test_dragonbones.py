"""What DragonBones files leave out or rarely use, as the official runtime reads it."""

import asyncio
import json

import pytest
from PIL import Image

import flet_anim as anim

RED, BLUE, CLEAR = (255, 0, 0, 255), (0, 0, 255, 255), (0, 0, 0, 0)


class Scene:
    """A 40 x 40 scene. The atlas has a red and a blue square of 8 x 8."""

    def __init__(self, folder):
        self.path, atlas = folder / "a_ske.json", Image.new("RGBA", (16, 8), "red")
        atlas.paste("blue", (8, 0, 16, 8))
        atlas.save(folder / "a.png")
        self.atlas = {
            "imagePath": "a.png",
            "SubTexture": [
                {"name": name, "x": x, "y": 0, "width": 8, "height": 8}
                for name, x in (("red", 0), ("blue", 8))
            ],
        }
        self.arm = {
            "name": "main",
            "aabb": {"x": 0, "y": 0, "width": 40, "height": 40},
            "bone": [{"name": "root"}],
            "slot": [{"name": "s", "parent": "root"}],
            "skin": [{"slot": [{"name": "s", "display": [{"name": "red", "pivot": {}}]}]}],
            "animation": [{"name": "go", "duration": 24, "bone": [], "slot": []}],
        }
        self.arms = [self.arm]

    def display(self, *displays, slot="s", skin=0):
        slots = self.arm["skin"][skin]["slot"]
        slots[:] = [s for s in slots if s["name"] != slot]
        slots.append({"name": slot, "display": list(displays)})

    def animate(self, kind, **track):
        self.arm["animation"][0].setdefault(kind, []).append(track)

    async def __call__(self, *times, command=None, loop=True):
        self.path.write_text(json.dumps({"frameRate": 24, "armature": self.arms}))
        self.path.with_name("a_tex.json").write_text(json.dumps(self.atlas))
        view = anim.DragonBones(self.path, width=40, height=40, loop=loop)
        async with view.session() as session:
            last, found = 0, []
            for time in times or (0,):
                frame = await session.frame((time - last) / 24, *([command] if command else []))
                assert not [e for e in frame.events if e[0] == "error"], frame.events
                found.append(frame.image())
                last = time
        return found if times else found[0]


@pytest.fixture
def scene(tmp_path):
    return Scene(tmp_path)


def spot(image):
    return image.getbbox()


async def test_a_key_without_a_value_shows_the_first_display(scene):
    scene.display({"name": "red"}, {"name": "blue"})
    scene.arm["slot"][0]["displayIndex"] = 1
    scene.animate("slot", name="s", displayFrame=[{"duration": 12}, {"duration": 12, "value": 1}])
    first, second = await scene(0, 12)
    assert first.getpixel((1, 1)) == RED and second.getpixel((1, 1)) == BLUE


async def test_colors_may_start_with_a_default_key(scene):
    keys = [{"duration": 12, "tweenEasing": 0}, {"duration": 12, "value": {"aM": 0}}]
    scene.animate("slot", name="s", colorFrame=keys)
    alphas = [image.getpixel((1, 1))[3] for image in await scene(0, 6, 12)]
    assert alphas == pytest.approx([255, 127, 0], abs=2)


async def test_color_offsets_are_animated(scene):
    scene.animate("slot", name="s", colorFrame=[{"duration": 24, "value": {"rM": 0, "bO": 255}}])
    assert (await scene()).getpixel((1, 1)) == BLUE


async def test_pivot_coordinates_default_to_zero(scene):
    scene.arm["bone"][0]["transform"] = {"x": 16, "y": 16}
    assert spot(await scene()) == (16, 16, 24, 24)
    scene.display({"name": "red", "pivot": {"y": 0.5}})
    assert spot(await scene()) == (16, 12, 24, 20)
    scene.display({"name": "red"})
    assert spot(await scene()) == (12, 12, 20, 20)


async def test_chained_curves_and_the_last_key(scene):
    # Two straight halves that meet at (0.5, 0): no movement, then all of it.
    curve = [0.2, 0, 0.4, 0, 0.5, 0, 0.6, 0.2, 0.8, 0.6]
    keys = [{"duration": 20, "curve": curve}, {"duration": 0, "x": 32}]
    scene.animate("bone", name="root", translateFrame=keys)
    still, half, end = await scene(0, 10, 20)
    assert spot(still)[0] == spot(half)[0] == 0 and spot(end)[0] == 32


async def test_the_last_key_returns_over_the_rest_of_the_animation(scene):
    keys = [{"duration": 4, "x": 0}, {"x": 20, "tweenEasing": 0}]
    scene.animate("bone", name="root", translateFrame=keys)
    assert [spot(image)[0] for image in await scene(4, 14)] == [20, 10]


async def test_null_easing_keeps_the_pose(scene):
    for easing in (None, "NaN"):
        scene.arm["animation"][0]["bone"] = []
        keys = [{"duration": 12, "tweenEasing": easing}, {"duration": 12, "x": 20}]
        scene.animate("bone", name="root", translateFrame=keys)
        assert [spot(image)[0] for image in await scene(6, 12)] == [0, 20]


async def test_skew_without_its_pair(scene):
    from flet_anim.dragonbones import _parts

    assert _parts({"skY": 30})["skew"] == -30
    assert _parts({"skX": 30})["skew"] == 30 and _parts({"rotate": 30})["skew"] == 0


@pytest.mark.parametrize(
    ("flag", "parent", "box"),
    [
        (None, {"skX": 90, "skY": 90}, (12, 8, 20, 16)),
        ("inheritRotation", {"skX": 90, "skY": 90}, (20, 8, 28, 16)),
        ("inheritTranslation", {"x": 4}, (8, 0, 16, 8)),
        ("inheritScale", {"scX": 2, "scY": 2}, (36, 0, 40, 8)),
    ],
)
async def test_what_a_bone_takes_from_its_parent(scene, flag, parent, box):
    child = {"name": "child", "parent": "root", "transform": {"x": 8}}
    if flag:
        child[flag] = False
    scene.arm["bone"] = [{"name": "root", "transform": {"x": 20} | parent}, child]
    scene.arm["slot"][0]["parent"] = "child"
    assert spot(await scene()) == box


def mesh(name, **options):
    return {
        "name": name,
        "type": "mesh",
        "path": "red",
        "uvs": [0, 0, 1, 0, 1, 1, 0, 1],
        "vertices": [0, 0, 16, 0, 16, 16, 0, 16],
        "triangles": [0, 1, 2, 0, 2, 3],
        **options,
    }


@pytest.mark.parametrize("follows", [True, False])
async def test_shared_meshes_and_their_deformation(scene, follows):
    other = {"name": "copy", "type": "mesh", "path": "blue", "share": "body"}
    other |= {} if follows else {"inheritDeform": False}
    scene.display(mesh("body"), other)
    scene.arm["slot"][0]["displayIndex"] = 1
    scene.animate("ffd", slot="s", name="body", frame=[{"duration": 24, "vertices": [0, 8, 0, 8]}])
    image = await scene()
    assert image.getpixel((8, 12)) == BLUE
    assert image.getpixel((8, 2)) == (CLEAR if follows else BLUE)
    other["share"] = "missing"
    with pytest.raises(anim.RenderError, match="'missing' is missing from skin"):
        await scene()


async def test_a_skin_falls_back_to_the_default_one(scene):
    scene.arm["slot"].append({"name": "t", "parent": "root"})
    scene.display({"name": "blue", "pivot": {}, "transform": {"x": 20}}, slot="t")
    scene.arm["skin"].append({"name": "hat", "slot": []})
    scene.display({"name": "blue", "pivot": {}}, skin=1)
    image = await scene(command=("skin", "hat"))
    assert image.getpixel((1, 1)) == image.getpixel((21, 1)) == BLUE


async def test_nested_armatures_play_their_own_animation(scene):
    inner = Scene(scene.path.parent)
    inner.arm |= {"name": "inner", "defaultActions": [{"gotoAndPlay": "jump"}]}
    keys = [{"duration": 6}, {"duration": 6, "x": 8}]
    moves = {"bone": [{"name": "root", "translateFrame": keys}]}
    inner.arm["animation"].append({"name": "jump", "duration": 12, "playTimes": 0, **moves})
    scene.arms.append(inner.arm)
    part = {"name": "inner", "type": "armature", "transform": {"x": 10, "y": 10}}
    scene.display(part)
    assert [spot(image)[0] for image in await scene(0, 6, 12, 18)] == [10, 18, 10, 18]
    scene.display(part | {"actions": [{"gotoAndPlay": "go"}]})
    assert [spot(image)[0] for image in await scene(0, 6)] == [10, 10]
    inner.display({"name": "main", "type": "armature"})
    with pytest.raises(anim.RenderError, match="contains itself"):
        await scene()


async def test_the_default_action_selects_the_animation(scene):
    scene.arm["animation"].append({"name": "idle", "duration": 24})
    scene.arm["defaultActions"] = [{"gotoAndPlay": "idle"}]
    await scene()
    async with anim.DragonBones(scene.path).session() as session:
        assert (await session.frame()).state["animation"] == "idle"


async def test_blend_modes_and_opacity(scene):
    scene.arm["slot"].append({"name": "t", "parent": "root", "blendMode": "add"})
    scene.display({"name": "blue", "pivot": {"x": -0.5}}, slot="t")
    image = await scene()
    assert image.getpixel((6, 4)) == (255, 0, 255, 255) and image.getpixel((10, 4)) == BLUE
    scene.arm["slot"][1]["alpha"] = 0.5
    scene.arm["bone"][0]["alpha"] = 0.5
    image = await scene()
    assert image.getpixel((2, 4))[3] == pytest.approx(127, abs=1)
    assert image.getpixel((10, 4))[3] == pytest.approx(63, abs=1)


async def test_scaled_atlases_keep_the_size_of_the_pictures(scene):
    scene.atlas["scale"] = 0.5
    assert spot(await scene()) == (0, 0, 16, 16)


async def test_animated_ik_weight(scene):
    scene.arm["bone"] += [{"name": "aim", "transform": {"x": 0, "y": 20}}]
    scene.arm["ik"] = [{"name": "look", "bone": "root", "target": "aim"}]
    scene.arm["bone"][0]["transform"] = {"x": 20, "y": 20}
    assert spot(await scene()) == (12, 12, 20, 20)
    scene.animate("ik", name="look", frame=[{"duration": 24, "weight": 0}])
    assert spot(await scene()) == (20, 20, 28, 28)


async def test_a_missing_picture_is_named(scene):
    scene.display({"name": "wing"})
    with pytest.raises(anim.RenderError, match="no region 'wing'"):
        await scene()


async def test_a_damaged_region_does_not_claim_memory(scene):
    scene.atlas["SubTexture"][0]["width"] = 10**9
    with pytest.raises(anim.RenderError, match="'red' is outside its texture"):
        await scene()


@pytest.mark.parametrize("named", [True, False])
async def test_numbered_atlases(scene, named):
    await scene()
    folder = scene.path.parent
    red, blue = scene.atlas["SubTexture"]
    for index, region in enumerate((red, blue)):
        page = {"imagePath": "a.png", "SubTexture": [region]}
        (folder / f"a_tex_{index}.json").write_text(json.dumps(page))
    (folder / "a_tex.json").unlink()
    scene.display({"name": "blue", "pivot": {}})
    document = {"frameRate": 24, "armature": scene.arms}
    scene.path.write_text(json.dumps(document))
    atlas = [folder / f"a_tex_{index}.json" for index in (0, 1)] if named else None
    view = anim.DragonBones(scene.path, atlas=atlas, width=40, height=40)
    async with view.session() as session:
        assert (await session.frame()).image().getpixel((1, 1)) == BLUE
    with pytest.raises(FileExistsError, match="source file of this player"):
        await view.export(folder / "a.png", overwrite=True)


async def test_incomplete_weights_are_an_error_and_not_a_wait(scene):
    scene.display(mesh("body", weights=[1, 0], bonePose=[0, 1, 0, 0, 1, 0, 0]))
    with pytest.raises(anim.RenderError, match="weights"):
        await asyncio.wait_for(scene(), 10)
