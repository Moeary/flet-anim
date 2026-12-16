"""A player that leaves the page and returns gets a new renderer with its earlier state."""

import asyncio
import json
import os
import signal
from contextlib import suppress
from types import SimpleNamespace

import pytest
from PIL import Image, ImageChops

import flet_anim as anim
from flet_anim.core import view
from flet_anim.pet import _profile

pytest.importorskip("numpy", reason="Model extras are not installed")
from test_spine_controls import FAMILIES, rig  # noqa: E402

MODEL = os.getenv("LIVE2D_MODEL")


async def leave_and_return(stage):
    await stage.unmount()
    stage.mount()
    stage.show()
    return await stage.player.flush(timeout=20)


def spine(folder, family, **options):
    if not anim.available("spine", family=family):
        pytest.skip(f"Needs Spine {family}")
    options = {"animation": "still", "width": 320, "height": 200, "fit": 0.8, **options}
    return anim.Spine(rig(folder, family), autoplay=False, **options)


@pytest.mark.parametrize("family", FAMILIES)
async def test_spine_keeps_its_look(tmp_path, family, open_stage, assert_same_pose):
    stage = await open_stage(spine(tmp_path, family))
    player = stage.player
    stage.show()
    plain = await player.flush(timeout=20)
    player.set_animation("lift", loop=True, mix=0)
    player.set_skin(["left-red", "right-red"])
    player.set_attachment("left", "alt")
    player.set_slot_color("right", "#00ff00")
    player.set_bone("left", scale_x=1.5)
    player.set_slot_visible("tip", False)
    player.set_constraint("reach", mix=0.5)
    player.set_mirrored()
    player.set_view(1.2, 0.1, 0)
    changed = await player.flush(timeout=20)
    assert changed.pixels != plain.pixels

    again = await leave_and_return(stage)
    assert_same_pose(again, changed)
    for key in ("animation", "skin", "hidden_slots", "loop"):
        assert again.state[key] == changed.state[key]
    assert_same_pose(await leave_and_return(stage), changed)
    assert not stage.errors

    # Undone changes do not come back, and neither do the ones before a reload.
    player.reset_bone("left")
    player.reset_attachment("left")
    changed = await player.flush(timeout=20)
    assert_same_pose(await leave_and_return(stage), changed)
    player.set_view()
    player.set_mirrored(False)
    player.reload()
    stage.show()
    assert_same_pose(await player.flush(timeout=20), plain)
    assert not stage.errors


@pytest.mark.parametrize("family", FAMILIES[-1:])
async def test_changes_around_leaving(tmp_path, family, open_stage):
    stage = await open_stage(spine(tmp_path, family))
    player = stage.player
    stage.show()
    await player.flush(timeout=20)
    # One rejected name neither repeats nor takes its neighbours along.
    player.set_skin("left-red")
    player.set_attachment("left", "nope")
    await player.flush(timeout=20)
    assert len(stage.errors) == 1
    # Still pending when the player leaves.
    player.set_slot_visible("tip", False)
    await stage.unmount()
    player.set_animation("lift")
    stage.mount()
    stage.show()
    frame = await player.flush(timeout=20)
    assert frame.state["skin"] == "left-red" and frame.state["hidden_slots"] == ["tip"]
    assert frame.state["animation"] == "lift" and len(stage.errors) == 1
    assert "_rejected" not in frame.state


@pytest.mark.parametrize("family", FAMILIES[-1:])
async def test_unknown_pointer_bone_does_not_stop_the_next_renderer(tmp_path, family, open_stage):
    stage = await open_stage(spine(tmp_path, family))
    player = stage.player
    stage.show()
    await player.flush(timeout=20)
    player.follow_pointer("nope")
    await player.flush(timeout=20)
    assert stage.errors == ["Unknown bone: nope. Available: root, left, right, arm, goal"]
    assert (await leave_and_return(stage)).state["follow"] is None
    player.follow_pointer("left")
    await player.flush(timeout=20)
    assert (await leave_and_return(stage)).state["follow"] == "left"
    assert len(stage.errors) == 1


def test_names_are_checked_where_they_are_passed(tmp_path):
    actor = spine(tmp_path, "4.2")
    live = anim.Live2D(tmp_path / "hero.model3.json")
    for call in (
        lambda: actor.set_animation(None),
        lambda: actor.queue_animation(""),
        lambda: actor.set_overlay(1, 3),
        lambda: actor.set_attachment(None, "alt"),
        lambda: actor.set_bone(["left"], x=1),
        lambda: actor.move_bone(None, 1, 1),
        lambda: actor.set_slot_visible(0, False),
        lambda: live.set_part_visible(None, False),
        lambda: live.set_part_color("", "#ff0000"),
        lambda: live.play_motion(None),
        lambda: live.play_motion("Tap", "1"),
    ):
        with pytest.raises(ValueError, match="name"):
            call()
    assert not actor._changes() and not live._changes()
    actor.set_overlay(1, None)
    live.play_motion("", 0)  # Cubism exports may leave the group name empty.


@pytest.mark.parametrize("family", FAMILIES[-1:])
async def test_returns_to_the_repeating_animation(tmp_path, family, open_stage):
    stage = await open_stage(spine(tmp_path, family))
    player = stage.player
    stage.show()
    await player.flush(timeout=20)
    player.set_animation("slide", loop=False)
    player.queue_animation("lift", loop=True)
    await player.flush(timeout=20)
    frame = await leave_and_return(stage)
    assert (frame.state["animation"], frame.state["loop"]) == ("lift", True)
    player.set_animation("still", loop=True)
    player.queue_animation("lift", loop=True)
    await player.flush(timeout=20)
    player.clear_queue()
    await player.flush(timeout=20)
    assert (await leave_and_return(stage)).state["animation"] == "still"
    assert not stage.errors


def test_copy_of_a_player_that_was_not_shown_yet(tmp_path):
    actor = spine(tmp_path, "4.2", loop=False)
    actor.set_skin("left-red")
    actor.set_animation("lift", loop=True)
    options = actor.clone().session().options
    assert (options["skin"], options["animation"], options["loop"]) == ("left-red", "lift", True)
    assert actor.clone(skin="right-red").session().options["skin"] == "right-red"

    live = anim.Live2D(tmp_path / "hero.model3.json")
    live.play_motion("Tap", 1, loop=True)
    live.set_expression("smile")
    live.set_auto_blink(False)
    options = live.clone().session().options
    assert options["motion"] == ("Tap", 1) and options["expression"] == "smile"
    assert options["auto_blink"] is False and options["auto_breath"] is True
    live.stop_motion()
    assert live.clone().session().options["motion"] is None


async def test_finished_player_plays_again(open_stage):
    player = anim.Gif(anim.sample("gif"), width=32, height=32, fps=60, loop=False, speed=8)
    stage = await open_stage(player)
    stage.show()

    async def finish():
        async with asyncio.timeout(10):
            while not player._completed:
                await asyncio.sleep(0.01)

    await finish()
    assert player.paused
    await stage.unmount()
    stage.mount()
    stage.show()
    assert not player.paused and not player._completed
    await finish()

    # A pause by the application stays.
    player.restart()
    player.pause()
    await stage.unmount()
    stage.mount()
    assert player.paused


@pytest.mark.skipif(
    not MODEL or not anim.available("live2d"), reason="Set LIVE2D_MODEL to an authorized model JSON"
)
async def test_live2d_keeps_its_look(open_stage):
    player = anim.Live2D(
        MODEL, width=200, height=260, autoplay=False, auto_blink=False, auto_breath=False
    )
    stage = await open_stage(player)
    stage.show()
    await player.flush(timeout=30)
    plain = player.snapshot()
    name, (_, top, _) = next(iter(player.info["parameters"].items()))
    player.set_parameter(name, top)
    player.set_color("#80ff80")
    player.set_physics(False)
    player.set_part_visible(player.info["parts"][0], False)
    if player.expressions:
        player.set_expression(player.expressions[0])
    await player.flush(timeout=30)
    frame = await leave_and_return(stage)
    assert frame.image().tobytes() != plain.tobytes()
    assert not stage.errors
    assert (await player.get_parameters())[name] == pytest.approx(top)
    if player.expressions:
        assert frame.state["expression"] == player.expressions[0]
    player.reset_parameters()
    player.set_color(None)
    await player.flush(timeout=30)
    await leave_and_return(stage)
    assert not any(key[0] in ("parameter", "tint") for key in player._held)


@pytest.mark.skipif(not anim.available("spine", family="4.2"), reason="Needs Spine 4.2")
async def test_lost_renderer_is_replaced_once(tmp_path, open_stage, monkeypatch):
    stage = await open_stage(spine(tmp_path, "4.2"))
    player = stage.player
    stage.show()
    player.set_skin("left-red")
    before = await player.flush(timeout=20)

    async def crash():
        pid = player.renderer_pid
        os.kill(pid, getattr(signal, "SIGKILL", signal.SIGTERM))
        with suppress(RuntimeError, TimeoutError):
            await player.flush(timeout=20)
        return pid

    monkeypatch.setattr(view, "_STABLE", 0.0)
    pid = await crash()
    after = await player.flush(timeout=20)
    assert player.renderer_pid not in (None, pid) and not stage.errors
    assert after.state["skin"] == "left-red" and after.pixels == before.pixels

    # Another failure soon after is not a coincidence.
    await crash()
    assert len(stage.errors) == 1 and "rig" in stage.errors[0]
    assert player.renderer_pid is None

    # Neither is one right after loading.
    monkeypatch.setattr(view, "_STABLE", 60.0)
    player._recovered = None
    player.reload()
    stage.show()
    await player.flush(timeout=20)
    await crash()
    assert len(stage.errors) == 2


@pytest.mark.parametrize("family", FAMILIES[-1:])
async def test_copies_layouts_and_exports_keep_the_look(tmp_path, family, assert_same_pose):
    player = spine(tmp_path, family)
    player.set_skin("left-red")
    player.set_slot_color("right", "#00ff00")
    player.set_bone("left", rotation=30)
    player.set_slot_visible("tip", False)
    player.set_animation("lift")

    async def look(actor, *commands):
        async with actor.session() as session:
            await session.frame(0)
            frame = await session.frame(0, *actor._changes(), *commands)
            assert not [e for e in frame.events if e[0] == "error"], frame.events
            return frame

    expected = await look(player)
    copy = player.clone(skin="left-red", animation="lift")
    assert_same_pose(await look(copy), expected)
    copy.set_slot_color("right", None)
    assert_same_pose(await look(player), expected)

    path = tmp_path / "pets.json"
    options = SimpleNamespace(player=player, settings=anim.PetSettings())
    data = _profile.snapshot({"one": options}, path)
    _profile.write_profile(path, data)
    restored, _ = _profile.load_profile(path)["one"]
    assert_same_pose(
        await look(restored, ("skin", "left-red"), ("animation", "lift", True)), expected
    )

    out = await player.export(tmp_path / "look.png", duration=0.1, fps=10, current=True)
    with Image.open(out) as shown:
        assert ImageChops.difference(shown.convert("RGBA"), expected.image()).getbbox() is None
    plain = await player.export(tmp_path / "plain.png", duration=0.1, fps=10)
    assert plain.read_bytes() != out.read_bytes()


def test_damaged_options_in_a_layout_are_rejected(tmp_path):
    path = tmp_path / "pets.json"
    pet = SimpleNamespace(player=spine(tmp_path, "4.2"), settings=anim.PetSettings())
    data = _profile.snapshot({"one": pet}, path)
    behavior = {"taps": [], "interval": None, "choices": [], "seed": None}
    for key, value in (("pixel_ratio", 1e308), ("behavior", behavior | {"idle": 99})):
        broken = json.loads(json.dumps(data))
        broken["pets"][0]["options"][key] = value
        path.write_text(json.dumps(broken))
        with pytest.raises(ValueError, match="Invalid options of pet one"):
            _profile.load_profile(path)


@pytest.mark.parametrize(
    "changes",
    [
        "tint",
        [[]],
        [["speak", "/etc/hosts", 0, 1]],
        [["tint", ["a"], [1, 1, 1], None]],
        [["track", 0, 5]],
        [["overlay"]],
    ],
)
def test_damaged_changes_in_a_layout_are_rejected(tmp_path, changes):
    player = spine(tmp_path, "4.2")
    path = tmp_path / "pets.json"
    data = _profile.snapshot(
        {"one": SimpleNamespace(player=player, settings=anim.PetSettings())}, path
    )
    assert "changes" not in data["pets"][0]
    data["pets"][0]["changes"] = changes
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="Invalid changes of pet one"):
        _profile.load_profile(path)
