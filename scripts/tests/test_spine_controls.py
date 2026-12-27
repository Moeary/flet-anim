"""Runtime controls on one generated rig, identical for every Spine family."""

import asyncio
import json
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from PIL import Image

import flet_anim as anim
from flet_anim.spine.runtime import PINS
from flet_anim.spine.source import resolve_source

np = pytest.importorskip("numpy", reason="Model extras are not installed")
FAMILIES = list(PINS)
WHITE, RED = (255, 255, 255, 255), (255, 0, 0, 255)


def rig(folder, family, *, atlas_lines=("filter: Linear,Linear", "repeat: none")):
    """A root with a left and a right square, an IK arm, events, a hit box and a point."""
    folder.mkdir(parents=True, exist_ok=True)
    sheet = Image.new("RGBA", (64, 32), WHITE)
    sheet.paste(RED, (32, 0, 64, 32))
    sheet.save(folder / "rig.png")
    regions = []
    for name, x in (("white", 2), ("red", 34)):
        regions += [name, "  rotate: false", f"  xy: {x},2", "  size: 28,28"]
        regions += ["  orig: 28,28", "  offset: 0,0", "  index: -1"]
    header = ["rig.png", "size: 64,32", "format: RGBA8888", *atlas_lines]
    (folder / "rig.atlas").write_text("\n".join([*header, *regions]) + "\n", encoding="ascii")

    def square(path, **extra):
        return {"type": "region", "path": path, "width": 40, "height": 40, **extra}

    def skin(name, slots):
        return {"name": name, "attachments": slots}

    ik = {"name": "reach", "target": "goal", "bones": ["arm"]}
    wind = {"name": "sway", "bone": "left", "x": 1, "rotate": 0, "inertia": 0.5, "strength": 60}
    angle = "angle" if family == "3.8" else "value"
    doc = {
        "skeleton": {"spine": family + ".02" if family == "4.3" else family + ".20"},
        "bones": [
            {"name": "root"},
            {"name": "left", "parent": "root", "x": -60},
            {"name": "right", "parent": "root", "x": 60},
            {"name": "arm", "parent": "root", "y": 40, "length": 50},
            {"name": "goal", "parent": "root", "x": 80, "y": 40},
        ],
        "slots": [
            {"name": "left", "bone": "left", "attachment": "face"},
            {"name": "right", "bone": "right", "attachment": "face"},
            {"name": "box", "bone": "right", "attachment": "body"},
            {"name": "tip", "bone": "arm", "attachment": "muzzle"},
        ],
        "skins": [
            skin(
                "default",
                {
                    "left": {"face": square("white"), "alt": square("red")},
                    "right": {"face": square("white")},
                    "box": {
                        "body": {
                            "type": "boundingbox",
                            "vertexCount": 4,
                            "vertices": [-20, -20, 20, -20, 20, 20, -20, 20],
                        }
                    },
                    "tip": {"muzzle": {"type": "point", "x": 50}},
                },
            ),
            skin("left-red", {"left": {"face": square("red")}}),
            skin("right-red", {"right": {"face": square("red")}}),
        ],
        "events": {"step": {"int": 3, "float": 0.5, "string": "toe", "audio": "step.wav"}},
        "animations": {
            "still": {"bones": {"root": {"rotate": [{angle: 0}, {"time": 1, angle: 0}]}}},
            "slide": {
                "bones": {"right": {"translate": [{"y": 0}, {"time": 1, "y": 40}]}},
                "events": [{"time": 0.5, "name": "step"}, {"time": 0.9, "name": "step", "int": 9}],
            },
            "lift": {"bones": {"left": {"translate": [{"y": 30}, {"time": 1, "y": 30}]}}},
        },
    }
    if family == "4.3":
        doc["constraints"] = [{"type": "ik", **ik}, {"type": "physics", **wind}]
    else:
        doc["ik"] = [ik]
        if family == "4.2":
            doc["physics"] = [{"order": 1, **wind}]
    path = folder / "rig.json"
    path.write_text(json.dumps(doc), encoding="utf-8")
    return path


@asynccontextmanager
async def stage(tmp_path, family, **options):
    if not anim.available("spine", family=family):
        pytest.skip(f"Needs Spine {family}")
    options = {"animation": "still", "width": 320, "height": 200, "fit": 0.8, **options}
    async with anim.Spine(rig(tmp_path, family), **options).session() as session:
        assert session.info["controls"]
        yield session


async def send(session, *commands, delta=0):
    frame = await session.frame(delta, *commands)
    assert not [e for e in frame.events if e[0] == "error"], frame.events
    return frame


async def center(session, slot):
    pose = await session.get_pose()
    x0, y0, x1, y1 = next(layer.bounds for layer in pose.layers if layer.id == slot)
    return (x0 + x1) / 2, (y0 + y1) / 2


async def color(session, slot, frame):
    x, y = await center(session, slot)
    return frame.image().getpixel((round(x), round(y)))


@pytest.mark.parametrize("family", FAMILIES)
async def test_keyed_events_and_track_lifecycle(tmp_path, family):
    async with stage(tmp_path, family, on_track_event=print) as s:
        assert s.info["events"] == ["step"]
        first = await send(s, ("animation", "slide", False))
        assert ["track_event", {"type": "start", "track": 0, "animation": "slide"}] in first.events
        seen = []
        for _ in range(11):
            seen += (await send(s, delta=0.1)).events
        steps = [data for kind, data in seen if kind == "animation_event"]
        assert [(e["name"], e["int"]) for e in steps] == [("step", 3), ("step", 9)]
        assert steps[0]["time"] == pytest.approx(0.5) and steps[0]["float"] == 0.5
        assert steps[0]["string"] == "toe" and steps[0]["audio"] == "step.wav"
        assert steps[0]["animation"] == "slide" and steps[0]["track"] == 0
        assert [d["type"] for k, d in seen if k == "track_event"] == ["complete"]
        # Scrubbing across both keys is not playback.
        await send(s, ("seek", 0))
        assert not (await send(s, ("seek", 0.95))).events
    async with stage(tmp_path, family) as s:
        quiet = await send(s, ("animation", "slide", True), delta=0.6)
        assert {kind for kind, _ in quiet.events} == {"animation_change", "animation_event"}


@pytest.mark.parametrize("family", FAMILIES)
async def test_skins_attachments_and_colors(tmp_path, family, assert_same_pose):
    async with stage(tmp_path, family) as s:
        plain = await send(s)
        assert await color(s, "left", plain) == await color(s, "right", plain) == WHITE
        both = await send(s, ("skin", ["left-red", "right-red"]))
        assert both.state["skin"] == ["left-red", "right-red"]
        assert await color(s, "left", both) == await color(s, "right", both) == RED
        # Replace a composed skin while it is in use, then return to a plain one.
        one = await send(s, ("skin", ["right-red"]))
        assert await color(s, "left", one) == WHITE and await color(s, "right", one) == RED
        assert_same_pose(await send(s, ("skin", "default")), plain)

        held = await send(s, ("attachment", "left", "alt"))
        assert await color(s, "left", held) == RED
        assert await color(s, "left", await send(s, delta=0.3)) == RED
        empty = await send(s, ("attachment", "left", None))
        assert empty.state["vertices"] == plain.state["vertices"] - 6
        assert_same_pose(await send(s, ("attachment", "left", None, True)), plain)
        bad = await s.frame(0, ("attachment", "left", "nope"), ("skin", ["nope"]))
        assert [kind for kind, _ in bad.events] == ["error", "error"]

        tinted = await send(s, ("tint", "left", [0, 1, 0, 1], None))
        assert await color(s, "left", tinted) == (0, 255, 0, 255)
        assert await color(s, "right", tinted) == WHITE
        # A repeated frame must not multiply the color into the pose again.
        faded = await send(s, ("tint", "left", None, None), ("tint", None, [1, 1, 1, 0.5], None))
        faded = await send(s, delta=0.1)
        assert (await color(s, "left", faded))[3] in (127, 128)
        flash = await send(s, ("skin", "left-red"), ("tint", None, [1, 1, 1, 1], [1, 1, 1]))
        assert await color(s, "left", flash) == WHITE
        assert_same_pose(await send(s, ("tint", None, None, None), ("skin", "default")), plain)


@pytest.mark.parametrize("family", FAMILIES)
async def test_bones_ik_and_pointer(tmp_path, family, assert_same_pose):
    async with stage(tmp_path, family) as s:
        plain = await send(s)
        x, y = await center(s, "left")
        moved = await send(s, ("bone", "left", {"y": 20}, "add"))
        x1, y1 = await center(s, "left")
        assert x1 == pytest.approx(x) and y1 < y
        # Sticky edits apply to the animated pose once per frame.
        for _ in range(3):
            assert_same_pose(await send(s, delta=0.1), moved)
        assert_same_pose(await send(s, ("bone", "left", None)), plain)
        await send(s, ("bone", "left", {"scale_x": 2}, "set"))
        pose = await s.get_pose()
        box = next(layer.bounds for layer in pose.layers if layer.id == "left")
        assert box[2] - box[0] == pytest.approx(2 * (box[3] - box[1]), rel=0.01)
        await send(s, ("bone", "left", None))

        # The IK arm points at its goal, so the muzzle follows a moved goal bone.
        async def muzzle():
            return next(shape for shape in await s.get_shapes() if shape.name == "muzzle")

        before = await muzzle()
        assert before.kind == "point" and before.rotation == pytest.approx(0, abs=0.5)
        assert ["reach", "ik", "goal"] in s.info["constraints"]
        root = before.points[0][0] - 50 * (box[3] - box[1]) / 40
        await send(s, ("move_bone", "goal", root, 0))
        up = await muzzle()
        assert up.points[0][1] < before.points[0][1] and up.rotation == pytest.approx(90, abs=2)
        # With the constraint's mix at zero the arm ignores the goal.
        await send(s, ("constraint", "reach", {"mix": 0}))
        assert (await muzzle()).rotation == pytest.approx(0, abs=0.5)
        await send(s, ("constraint", "reach", None))
        assert (await muzzle()).rotation == pytest.approx(90, abs=2)
        assert_same_pose(await send(s, ("bone", "goal", None)), plain)

        await send(s, ("drag", 10, 10))  # Nothing follows yet.
        followed = await send(s, ("follow", "left"), ("drag", 100, 60))
        assert followed.state["follow"] == "left"
        assert await center(s, "left") == pytest.approx((100, 60), abs=0.6)
        assert_same_pose(await send(s, ("follow", None)), plain)
        bad = await s.frame(
            0,
            ("bone", "nope", {"x": 1}, "set"),
            ("follow", "nope"),
            ("constraint", "nope", {"mix": 1}),
            ("constraint", "reach", {"gravity": 1}),
        )
        assert [kind for kind, _ in bad.events] == ["error"] * 4


@pytest.mark.parametrize("family", FAMILIES)
async def test_hit_boxes_and_tap_rules(tmp_path, family):
    async with stage(tmp_path, family) as s:
        await send(s)
        x, y = await center(s, "right")
        hit = await s.hit_test(x, y)
        assert hit["slot"] == "right" and hit["boxes"] == ["body"]
        assert (await s.hit_test(*await center(s, "left")))["boxes"] == []
        box = next(shape for shape in await s.get_shapes() if shape.kind == "box")
        assert len(box.points) == 4 and box.slot == "box"
        await send(s, ("slot", "right", False))
        hidden = await s.hit_test(x, y)
        assert hidden["slot"] is None and hidden["boxes"] == ["body"]
    view = anim.Spine(rig(tmp_path, family))
    view.on_tap("body", motion="slide")
    assert view.behavior.react({"slot": None, "boxes": ["body"]}).motion == "slide"


@pytest.mark.parametrize("family", FAMILIES)
async def test_reusing_additive_track_does_not_change_default_blend(
    tmp_path, family, assert_same_pose
):
    async with stage(tmp_path, family) as s:
        plain = await send(s, ("animation", "lift", True))
        additive = await send(s, ("overlay", 2, "lift", True, 0, 1, {"additive": True}))
        assert additive.image().tobytes() != plain.image().tobytes()
        restored = await send(
            s, ("overlay", 2, None, True, 0, 1), ("overlay", 1, "lift", True, 0, 1)
        )
        assert_same_pose(plain, restored)


@pytest.mark.parametrize("family", FAMILIES)
async def test_local_pose_snapshots(tmp_path, family, assert_same_pose):
    async with stage(tmp_path, family, animation="slide") as s:
        frame = await send(s, ("seek", 0.25))
        if not s.info["local_pose"]:
            with pytest.raises(ValueError, match="Spine runtime"):
                await s.get_local_pose()
            return
        first = await s.get_local_pose()
        assert isinstance(first, anim.LocalPose)
        assert first.bones[2].name == "right"
        assert first.bones[2].y == pytest.approx(10)
        assert first.bones[1].x == pytest.approx(-60)
        assert dict(first.constraints[0].values)["mix"] == 1
        assert [row.name for row in first.slots] == ["left", "right", "box", "tip"]
        assert first.slots[0].deform is None
        assert first.slots[0].color == (1, 1, 1, 1)
        assert first.slots[0].dark is None
        assert first.slots[0].sequence == -1
        assert_same_pose(frame, await send(s))
        overlay = ("overlay", 2, "lift", True, 0, 0.5)
        latest = await send(s, overlay, ("seek", 0.75), ("bone", "right", {"y": -20}, "set"))
        second = await s.get_local_pose(deform=True)
        assert second.bones[1].y == pytest.approx(15)
        assert second.bones[2].y == pytest.approx(30)
        assert second.slots[0].deform == ()
        assert first.bones[2].y == pytest.approx(10)
        assert (await s.get_local_pose(deform=True)) == second
        assert_same_pose(latest, await send(s))
        assert not (await send(s)).events


@pytest.mark.parametrize("family", FAMILIES)
async def test_seek_overlays(tmp_path, family, assert_same_pose):
    async with stage(tmp_path, family) as s:
        await send(s, ("overlay", 1, "slide", True, 0, 1.0))
        start = await send(s, ("overlay", 31, "lift", True, 0, 1.0))
        if not s.info["seek_overlays"]:
            failure = await s.frame(0, ("seek", 0.5, [(1, 0.75)]))
            assert failure.events[0][0] == "error" and "bridge" in failure.events[0][1]
            assert_same_pose(start, await send(s, ("seek", 0.25)))
            return
        early = await send(s, delta=0.25)
        late = await send(s, delta=0.5)
        assert early.image().tobytes() != late.image().tobytes()
        await send(s, ("queue", "still", True, 0))
        moved = await send(s, ("seek", 0.1, [(1, 0.25), (31, 0.75)]))
        assert moved.state["time"] == pytest.approx(0.1)
        assert not moved.events and moved.state["queue"]
        assert_same_pose(early, moved)
        # Unlisted overlays are untouched. An invalid track rejects the whole jump.
        assert_same_pose(early, await send(s, ("seek", 0.8, [(31, 0.1)])))
        bad = await s.frame(0, ("seek", 0.5, [(1, 0.75), (2, 0)]))
        assert bad.events[0][0] == "error" and bad.state["time"] == pytest.approx(0.8)
        assert_same_pose(early, bad)
        jumped = await send(s, ("seek", 0.3, [(1, 0.75)]))
        assert not jumped.events
        assert_same_pose(late, jumped)
        assert not (await send(s, delta=0.02)).events


def test_seek_coalesces_by_track(tmp_path):
    player = anim.Spine(rig(tmp_path, "4.2"))
    player.seek(0.2, overlays={1: 0.8, 2: 0.4})
    player.seek(0.3, overlays={2: 0.5})
    player.seek(0.6)
    assert player._take_commands() == [("seek", 0.6, [(1, 0.8), (2, 0.5)])]
    for bad in ({0: 0}, {32: 0.5}, {True: 0.5}, {1: float("nan")}, {1: -1}, {1: 1e100}):
        with pytest.raises(ValueError):
            player.seek(0.3, overlays=bad)
    assert not player._take_commands()


@pytest.mark.parametrize("family", FAMILIES)
async def test_track_rates_additive_and_mix_table(tmp_path, family, assert_same_pose):
    async with stage(tmp_path, family) as s:
        fast = await send(s, ("animation", "slide", True, None, 2.0), delta=0.25)
        assert fast.state["speed"] == 2 and fast.state["time"] == pytest.approx(0.5)
        reference = await send(s, ("animation", "slide", True), delta=0.5)
        assert_same_pose(fast, reference)
        # A queued clip starts after the remaining real time at this speed.
        await send(s, ("animation", "slide", False, None, 2.0), ("queue", "still", True, 0))
        assert (await send(s, delta=0.4)).state["animation"] == "slide"
        assert (await send(s, delta=0.2)).state["time"] == pytest.approx(0.1)
        slowed = await send(s, ("track", 0, {"speed": 0.5}), delta=0.2)
        assert slowed.state["time"] == pytest.approx(0.2)

        backwards = await s.frame(0, ("animation", "slide", True, None, 1.0, True))
        if family == "3.8":
            assert backwards.events[0][0] == "error" and not backwards.state["reverse"]
            assert backwards.state["animation"] == "still"
        else:
            late = await send(s, delta=0.25)
            mirrored = await send(s, ("animation", "slide", True), ("seek", 0.75))
            assert_same_pose(late, mirrored)

        # Nothing else keys the left bone. The offset must stay constant.
        await send(s, ("animation", "still", True))
        _, y = await center(s, "left")
        await send(s, ("overlay", 1, "lift", True, 0, 1.0, {"additive": True}))
        lifted = [(await center(s, "left"))[1]]
        for _ in range(3):
            await send(s, delta=0.1)
            lifted.append((await center(s, "left"))[1])
        assert lifted[0] < y and max(lifted) - min(lifted) < 0.01
        assert (await s.frame(0, ("track", 7, {"alpha": 0.5}))).events[0][0] == "error"

        await send(s, ("mix", "still", "slide", 0.4), ("mix", None, None, 0.2))
        for name, expected in (("slide", 0.4), ("lift", 0.2)):
            changed = await send(s, ("animation", name, True))
            assert changed.events[0][1]["mix"] == expected
        assert (await send(s, ("animation", "still", True, 0))).events[0][1]["mix"] == 0


@pytest.mark.parametrize("family", FAMILIES)
async def test_physics(tmp_path, family, assert_same_pose):
    async with stage(tmp_path, family) as s:
        plain = await send(s)
        if family < "4.2":
            assert (await s.frame(0, ("physics_move", 20, 0))).events[0][0] == "error"
            return
        assert ["sway", "physics", ""] in s.info["constraints"]
        x, _ = await center(s, "left")
        await send(s, ("physics_move", 40, 0))
        await send(s, delta=0.05)
        assert abs((await center(s, "left"))[0] - x) > 2
        assert_same_pose(await send(s, ("physics", True, True)), plain)
        await send(s, ("physics", False), ("physics_move", 40, 0), delta=0.05)
        assert (await center(s, "left"))[0] == pytest.approx(x)


async def test_control_commands_and_validation(tmp_path):
    view = anim.Spine(rig(tmp_path, "4.2"), skin=["left-red", "right-red"], follow="left")
    assert view._options["skin"] == ["left-red", "right-red"] and view._tracking
    view.set_bone("left", x=1)
    view.set_bone("left", rotation=30, add=True)
    view.set_slot_color("left", "#ff000080")
    view.set_color((1, 1, 1), dark="#ffffff")
    view.set_animation("still")
    view.set_animation("slide", speed=2)
    view.set_overlay(1, "lift", additive=True, speed=0.5)
    commands = view._take_commands()
    assert commands[3:] == [
        ("animation", "still", True),
        ("animation", "slide", True, None, 2.0, False),
        ("overlay", 1, "lift", True, 0.0, 1.0, {"speed": 0.5, "additive": True}),
    ]
    assert ("bone", "left", {"rotation": 30.0}, "add") in commands
    assert ("tint", "left", pytest.approx([1, 0, 0, 128 / 255]), None) in commands
    assert ("tint", None, [1, 1, 1, 1], [1, 1, 1]) in commands
    # An attachment belongs to the skin that was selected before it.
    view.set_attachment("left", "box")
    view.set_skin("left-red")
    assert [name for name, *_ in view._take_commands()] == ["attachment", "skin"]
    for invalid in (
        lambda: view.set_attachment("left", Path("box")),
        lambda: view.follow_pointer(object()),
        lambda: view.set_bone("left"),
        lambda: view.set_bone("left", x=float("nan")),
        lambda: view.set_color("no-color"),
        lambda: view.set_color((2, 0, 0)),
        lambda: view.set_skin([]),
        lambda: view.set_constraint("reach", strange=1),
        lambda: view.set_track(0),
        lambda: view.set_track(0, additive=True),
        lambda: view.set_animation("still", speed=-1),
        lambda: anim.Spine(rig(tmp_path, "4.2"), texture_filter="cubic"),
    ):
        with pytest.raises(ValueError):
            invalid()
    copy = view.clone()
    assert copy._options["skin"] == view._options["skin"] and copy._options["follow"] == "left"
    view.follow_pointer(None)
    assert view._options["follow"] is None and not view._tracking
    remove = view.subscribe("track_event", lambda e: None)
    assert ("track_events", True) in view._take_commands() and view._options["track_events"]
    remove()


async def test_atlas_sampling_is_respected(tmp_path):
    assert resolve_source(str(rig(tmp_path / "a", "4.2"))).sampling == (
        ("Linear", "Linear", "none"),
    )
    sharp = rig(tmp_path / "b", "4.2", atlas_lines=("filter: Nearest, Nearest", "repeat: xy"))
    assert resolve_source(str(sharp)).sampling == (("Nearest", "Nearest", "xy"),)
    # The current format omits default values.
    bare = rig(tmp_path / "c", "4.2", atlas_lines=())
    assert resolve_source(str(bare)).sampling == (("Nearest", "Nearest", "none"),)
    if not anim.available("spine", family="4.2"):
        pytest.skip("Needs Spine 4.2")

    async def colors(path, **options):
        async with anim.Spine(path, width=640, height=400, **options).session() as s:
            return len((await s.frame(0)).image().getcolors(100000))

    mipmapped = ("filter: MipMapLinearLinear,Linear", "repeat: none")
    await asyncio.gather(
        colors(rig(tmp_path / "d", "4.2", atlas_lines=mipmapped)),
        colors(sharp, texture_filter="mipmap"),
    )
    assert await colors(sharp) <= await colors(sharp, texture_filter="linear")


async def test_skin_without_attachments_does_not_stop_3_8(tmp_path):
    path = rig(tmp_path, "3.8")
    doc = json.loads(path.read_text(encoding="utf-8"))
    doc["skins"].append({"name": "bones-only", "bones": ["left"]})
    path.write_text(json.dumps(doc), encoding="utf-8")
    original = path.read_bytes()
    if not anim.available("spine", family="3.8"):
        pytest.skip("Needs Spine 3.8")
    async with anim.Spine(path).session() as s:
        assert "bones-only" in s.info["skins"] and (await s.frame(0)).image().getbbox()
    assert path.read_bytes() == original


@pytest.mark.parametrize("family", FAMILIES)
async def test_blank_default_skin_starts_with_the_fullest(tmp_path, family):
    if not anim.available("spine", family=family):
        pytest.skip(f"Needs Spine {family}")
    path = rig(tmp_path, family)
    doc = json.loads(path.read_text(encoding="utf-8"))
    full = doc["skins"][0]
    doc["skins"] = [
        {"name": "default", "attachments": {}},
        doc["skins"][1],
        {"name": "full", "attachments": full["attachments"]},
    ]
    path.write_text(json.dumps(doc), encoding="utf-8")
    async with anim.Spine(path).session() as s:
        assert (await s.frame(0)).state["skin"] == "full"
    async with anim.Spine(path, skin="default").session() as s:
        frame = await s.frame(0)
        assert frame.state["skin"] == "default" and not frame.image().getbbox()


async def test_previous_bridge_reports_missing_controls(tmp_path, monkeypatch):
    if not anim.available("spine", family="4.2"):
        pytest.skip("Needs Spine 4.2")
    from flet_anim.spine._native import Skeleton

    skeleton = Skeleton(resolve_source(str(rig(tmp_path, "4.2"))))
    try:
        skeleton.can_control = False
        assert list(skeleton.drain_events()) == [] and list(skeleton.shapes()) == []
        with pytest.raises(ValueError, match="build-spine 4.2"):
            skeleton.require_control()
    finally:
        skeleton.close()


@pytest.mark.parametrize("family", FAMILIES)
async def test_mirror_flips_picture_queries_and_pointer(tmp_path, family):
    async with stage(tmp_path, family, skin="left-red") as s:
        plain = np.asarray((await send(s)).image()).astype(int)
        x, y = await center(s, "left")
        flipped = np.asarray((await send(s, ("mirror", True))).image()).astype(int)
        assert abs(flipped - plain[:, ::-1]).mean() < 1 < abs(flipped - plain).mean()
        assert await center(s, "left") == pytest.approx((320 - x, y), abs=0.1)
        assert (await s.hit_test(320 - x, y))["slot"] == "left"
        muzzle = next(shape for shape in await s.get_shapes() if shape.name == "muzzle")
        assert muzzle.rotation == pytest.approx(180, abs=0.5)
        await send(s, ("follow", "left"), ("drag", 100, 60))
        assert await center(s, "left") == pytest.approx((100, 60), abs=0.6)
