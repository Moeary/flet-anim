"""Live2D contract tests independent of proprietary model assets."""

import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from flet_anim import Live2D
from flet_anim.live2d.renderer import Renderer, _interaction_info


def test_lip_sync_uses_model_groups_and_named_areas():
    settings = {
        "Groups": [
            {"Target": "Parameter", "Name": "EyeBlink", "Ids": ["Eyes"]},
            {"Target": "Parameter", "Name": "LipSync", "Ids": ["Jaw", "Jaw", "Unknown"]},
        ],
        "HitAreas": [{"Name": "Head"}, None, {"Name": "Head"}, {"Name": "Body"}],
    }
    info = _interaction_info(settings, ["Eyes", "Jaw", "ParamMouthOpenY"])
    assert info == {"lip_sync_ids": ["Jaw"], "hit_areas": ["Head", "Body"]}
    legacy = _interaction_info({"hit_areas": [{"name": "Face"}]}, ["PARAM_MOUTH_OPEN_Y"])
    assert legacy == {"lip_sync_ids": ["PARAM_MOUTH_OPEN_Y"], "hit_areas": ["Face"]}


def test_pose_commands_coalesce_and_validate_before_queueing():
    control = Live2D("test.json", lip_sync_ids=["jaw", "jaw"])
    assert control.session().options["lip_sync_ids"] == ["jaw"]
    control.set_parameters({"x": 0.1, "y": None})
    control.set_parameters({"x": 0.6})
    control.set_lip_sync(0.2)
    control.set_lip_sync(0.7)
    with pytest.raises(ValueError):
        control.set_parameters({"x": 0.2, "y": float("nan")})
    assert control._take_commands() == [
        ("parameter", "x", 0.6),
        ("parameter", "y", None),
        ("lip_sync", 0.7),
    ]
    control.set_lip_sync(1)
    control.set_parameter("x", 0.3)
    control.reset_parameters()
    control.set_expression("smile", duration=0.5)
    assert control._take_commands() == [("reset_parameters",), ("expression", "smile", 0.5)]
    with pytest.raises(ValueError):
        Live2D("test.json", lip_sync_ids="jaw")
    with pytest.raises(ValueError):
        control.set_lip_sync(1.001)
    with pytest.raises(ValueError):
        control.set_expression(None, duration=0.5)


def make_sdk():
    model = Mock()
    model.GetDrawableIds.return_value = []
    model.Version.return_value = 3
    model.GetParamIds.return_value = ["Jaw"]
    model.GetParamMinByIndex.return_value = -1
    model.GetParamMaxByIndex.return_value = 1
    model.GetParamDefaultByIndex.return_value = 0
    model.GetExpressions.return_value = ["Smile"]
    model.GetMotionGroups.return_value = {"Idle": 1}
    model.GetPartIds.return_value = []
    model.IsMotionFinished.return_value = False
    model.IsAreaHit.side_effect = lambda name, *_: name == "Body"
    return SimpleNamespace(Model=lambda: model, __version__="fixture"), model


def test_temporary_expression_lip_sync_precedence_and_loops(tmp_path):
    src = tmp_path / "fixture.json"
    src.write_text(json.dumps({"HitAreas": [{"Name": "Head"}, {"Name": "Body"}]}))
    sdk, model = make_sdk()
    engine = Renderer(32, 32, src=src, sdk=sdk, lip_sync_ids=["Jaw"])
    engine.command("expression", "Smile", 0.75)
    model.SetExpression.assert_called_once_with("Smile", 750)
    engine.command("lip_sync", 0.75)
    assert engine.draw(0)["parameters"] == {"Jaw": 0.5}
    model.SetParamById.assert_called_with("Jaw", 0.5, 1.0)
    engine.command("parameter", "Jaw", 2)
    assert engine.draw(0)["parameters"] == {"Jaw": 1}
    engine.command("parameter", "Jaw", None)
    assert engine.draw(0)["parameters"] == {"Jaw": 0.5}
    engine.command("lip_sync", None)
    assert engine.draw(0)["parameters"] == {}
    assert engine.command("hit", 0, 0)["areas"] == ["Body"]
    engine.command("motion", "Idle", 0, True)
    model.IsMotionFinished.return_value = True
    assert engine.draw(0.3)["iterations"] == 1
    next_loop = engine.draw(0.2)
    assert next_loop["iterations"] == 2 and next_loop["time"] == pytest.approx(0.2)
    engine.command("stop_motion")
    assert engine.draw(0)["iterations"] == 0
    engine.close()


def test_no_mouth_parameter_fails_explicitly(tmp_path):
    src = tmp_path / "fixture.json"
    src.write_text("{}")
    sdk, _ = make_sdk()
    engine = Renderer(32, 32, src=src, sdk=sdk)
    with pytest.raises(ValueError, match="No lip sync"):
        engine.command("lip_sync", 0.4)
    engine.close()
    with pytest.raises(ValueError, match="Unknown lip sync"):
        Renderer(32, 32, src=src, sdk=sdk, lip_sync_ids=["missing"])


def test_reaction_repeats_return_to_the_same_loop(tmp_path):
    src = tmp_path / "reactions.model3.json"
    src.write_text("{}")
    sdk, m = make_sdk()
    m.GetMotionGroups.return_value = {"Idle": 1, "Tap": 2}
    engine = Renderer(160, 160, src=src, sdk=sdk, motion=("Idle", 0), loop=True)
    try:
        engine.command("one_shot", "Tap", 0, None)
        engine.command("one_shot", "Tap", 1, None)
        frame = engine.draw(0.03)
        assert frame["return_to"] == ("Idle", 0) and frame["motion"] == ("Tap", 1)
        with pytest.raises(ValueError):
            engine.command("one_shot", "Tap", 0, ["Missing", 0])
        assert engine.draw(0)["motion"] == ("Tap", 1)
        m.IsMotionFinished.return_value = True
        complete = engine.draw(0.25)
        assert complete["motion_finished"] and complete["loops_crossed"] == 0
        m.IsMotionFinished.return_value = False
        resumed = engine.draw(0.12)
        assert resumed["motion"] == ("Idle", 0) and resumed["loop"] and not resumed["return_to"]
        engine.command("one_shot", "Tap", 0, ["Idle", 0])
        engine.command("stop_motion")
        assert not engine.draw(0.2)["motion"]
    finally:
        engine.close()


def test_normalized_target_and_motion_names():
    view = Live2D("actor.json", width=200, height=150, pixel_ratio=2)
    assert not view.motions and not view.expressions
    view._info = {"motions": {"Idle": 1, "Tap": 2}, "expressions": ["A", "B"]}
    assert view.motions == (("Idle", 0), ("Tap", 0), ("Tap", 1))
    assert view.expressions == ("A", "B")
    view.look_at(0.25, 0.75)
    view.look_at(0.5, 0.25)
    assert view._take_commands() == [("drag", 200, 75)]
    with pytest.raises(ValueError):
        view.look_at(float("nan"), 0.5)
    with pytest.raises(ValueError):
        view.play_once("Tap", 1, then=("Idle", -1))


def test_persistent_expression_is_distinct_from_temporary_reactions(tmp_path):
    src = tmp_path / "fixture.json"
    src.write_text("{}")
    sdk, m = make_sdk()
    m.GetExpressions.return_value = ["Smile", "Wink"]
    engine = Renderer(128, 128, src=src, sdk=sdk, expression="Smile")
    try:
        m.SetExpression.assert_called_with("Smile", -1.0)
        engine.command("expression", "Wink", 0.35)
        assert engine.draw(0.1)["expression"] == "Smile"
        engine.command("expression", None)
        assert engine.draw(0.1)["expression"] is None
    finally:
        engine.close()
