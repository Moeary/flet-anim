import json
from types import SimpleNamespace

import flet as ft
import pytest

import flet_anim as anim


def spine(**kwargs):
    player = anim.Spine(anim.sample(), **kwargs)
    player._info = {"animations": {"idle": 5, "wave": 2, "bow": 4}}
    player._state = {"animation": "idle", "loop": True}
    return player


async def test_priority_cooldown_and_public_callback_coexist():
    calls = []
    actor = spine(on_hit=calls.append)
    policy = actor.behavior.idle("idle")
    actor.on_tap("*", motion="bow")
    actor.on_tap("slot-head", motion="wave", cooldown=2)
    actor.on_tap("neck", motion="bow", priority=1, cooldown=3)
    hit = {"slot": "slot-head", "bone": "neck"}
    assert not policy.react({"slot": None})
    await actor._dispatch("hit", hit)
    assert actor._take_commands() == [("one_shot", "bow", "idle", 0.12)]
    assert calls[0].data == hit and calls[0].name == "hit"
    await actor._dispatch("hit", hit)
    assert not actor._take_commands() and len(calls) == 2
    policy._advance(3, busy=False)
    assert policy.react(hit).target == "neck"
    policy.remove_tap("neck")
    assert policy.react(hit).target == "slot-head"
    policy.remove_tap("slot-head")
    assert policy.react(hit).target == "*"
    policy.clear()
    assert not policy.react(hit)
    assert actor.content.on_tap_up


def test_live_motion_expression_order_and_tracking():
    player = anim.Live2D("test.model3.json", width=240, height=160, mouse_tracking=False)
    player._info = {"motions": {"Idle": 1, "Wave": 2}, "expressions": ["Smile"]}
    assert isinstance(player.content, ft.RawImage)
    player.behavior.idle("Idle").on_tap("Head", expression="Smile", duration=1.25)
    player.on_tap("Mesh", motion=("Wave", 1))
    assert isinstance(player.content, ft.GestureDetector)
    player.behavior.react({"areas": ["Head"], "drawables": ["Mesh"]})
    assert player._take_commands() == [("expression", "Smile", 1.25)]
    player.behavior.react({"drawables": ["Mesh"]})
    assert player._take_commands() == [("one_shot", "Wave", 1, ("Idle", 0))]
    player.follow_cursor()
    assert player.follows_cursor and player.content.on_hover
    player.follow_cursor(False)
    assert not player.follows_cursor and player.content.on_tap_up
    assert player._take_commands() == [("drag", 120, 80)]
    player.behavior.clear()
    assert isinstance(player.content, ft.RawImage)


def test_random_schedule_uses_visible_time_and_does_not_override_a_queue():
    actor = spine()
    policy = actor.behavior.idle("idle").random_motion("wave", interval=(2, 2), seed=4)
    frame = SimpleNamespace(events=[])
    actor.pause()
    actor._advance_behavior(30, frame, [])
    actor.play()
    actor._advance_behavior(1.95, frame, [])
    assert not actor._take_commands()
    actor._state["queue"] = ["bow"]
    actor._advance_behavior(2.5, frame, [])
    assert not actor._take_commands()
    actor._state["queue"] = []
    actor._advance_behavior(0.1, frame, [])
    assert actor._take_commands() == [("one_shot", "wave", "idle", 0.12)]
    actor._state.update(animation="bow", loop=False)
    actor._loop = False
    actor._advance_behavior(8, frame, [])
    assert not actor._take_commands()
    policy.stop_random()
    actor._loop = True
    actor._advance_behavior(25, frame, [])
    assert not actor._take_commands()


def test_policy_is_copied_without_timer_state_and_invalid_input_is_atomic():
    actor = spine()
    policy = actor.behavior.idle("idle").on_tap("body", motion="wave")
    policy.random_motion(interval=(10, 20), seed=0)
    policy.react({"bone": "body"})
    clone = actor.clone()
    assert clone.behavior.to_dict() == policy.to_dict()
    assert clone.behavior.react({"bone": "body"})
    assert policy.react({"bone": "body"}) is None
    clone.behavior.clear()
    assert len(policy.taps) == 1
    saved = json.loads(json.dumps(policy.to_dict()))
    invalid = dict(saved, taps=[*saved["taps"], {"target": "not a rule"}])
    with pytest.raises(ValueError):
        policy.configure(invalid)
    assert json.loads(json.dumps(policy.to_dict())) == saved
    policy.clear().configure(saved)
    assert json.loads(json.dumps(policy.to_dict())) == saved


@pytest.mark.parametrize(
    "options",
    [
        {},
        {"expression": "A"},
        {"motion": ("Idle", 0)},
        {"motion": "missing"},
        {"motion": "wave", "duration": 1},
        {"motion": "wave", "priority": True},
        {"motion": "wave", "cooldown": -1},
        {"motion": "wave", "cooldown": float("nan")},
    ],
)
def test_invalid_spine_rule(options):
    with pytest.raises(ValueError):
        spine().on_tap("body", **options)


@pytest.mark.parametrize("interval", [(2, 1), (0, 5), (None, 5), (1, float("inf")), True])
def test_invalid_intervals(interval):
    actor = spine()
    with pytest.raises(ValueError):
        actor.behavior.random_motion(interval=interval)
