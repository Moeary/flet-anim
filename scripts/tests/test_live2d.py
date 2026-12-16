"""Live2D contract tests independent of proprietary model assets."""

import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from flet_anim import Live2D
from flet_anim.structure import Layer, ModelStructure, Parameter, Part

pytest.importorskip("numpy", reason="Model extras are not installed")
import numpy as np  # noqa: E402

from flet_anim.live2d._native import HOLD  # noqa: E402
from flet_anim.live2d.renderer import (  # noqa: E402
    Renderer,
    _contains,
    _eye_parameters,
    _hit_areas,
    _mouth_parameters,
)


def test_lip_sync_uses_model_groups_and_named_areas():
    settings = {
        "Groups": [
            {"Target": "Parameter", "Name": "EyeBlink", "Ids": ["Eyes"]},
            {"Target": "Parameter", "Name": "LipSync", "Ids": ["Jaw", "Jaw", "Unknown"]},
        ],
        "HitAreas": [{"Name": "Head"}, None, {"Name": "Head"}, {"Name": "Body"}],
    }
    names = ["Eyes", "Jaw", "ParamMouthOpenY", "ParamEyeLOpen"]
    assert _mouth_parameters(settings, names) == ["Jaw"]
    assert _eye_parameters(settings, names) == ["Eyes"]
    assert _hit_areas(settings, {}) == {"Head": [], "Body": []}
    settings["HitAreas"] = [{"Name": "Head", "Id": "B"}, {"Name": "Head", "Id": "A"}]
    assert _hit_areas(settings, {"A": 0, "B": 1}) == {"Head": [1, 0]}
    # Models exported without groups still have the standard parameters.
    assert _mouth_parameters({}, ["PARAM_MOUTH_OPEN_Y"]) == ["PARAM_MOUTH_OPEN_Y"]
    assert _eye_parameters({}, names) == ["ParamEyeLOpen"]
    empty = {"Groups": [{"Target": "Parameter", "Name": "EyeBlink", "Ids": []}]}
    assert _eye_parameters(empty, names) == []


def test_triangles_decide_hits_in_either_winding():
    points = np.array([[0, 0], [4, 0], [0, 4], [4, 4]], np.float32)
    for triangle in ([0, 1, 2], [2, 1, 0]):
        mesh = np.array([triangle], np.uint16)
        assert _contains(points, mesh, 1, 1) and _contains(points, mesh, 2, 2)
        assert not _contains(points, mesh, 3, 3) and not _contains(points, mesh, 5, 1)
    assert not _contains(points, np.empty((0, 3), np.uint16), 1, 1)
    # A collapsed triangle covers nothing.
    assert not _contains(points, np.array([[0, 1, 1]], np.uint16), 1, 0)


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
        ("parameter", "y", None),
        ("parameter", "x", 0.6),
        ("lip_sync", 0.7),
    ]
    control.set_lip_sync(1)
    control.set_parameter("x", 0.3)
    control.reset_parameters()
    control.set_expression("smile", duration=0.5)
    assert control._take_commands() == [
        ("lip_sync", 1.0),
        ("parameter", "x", 0.3),
        ("reset_parameters",),
        ("expression", "smile", 0.5),
    ]
    with pytest.raises(ValueError):
        Live2D("test.json", lip_sync_ids="jaw")
    with pytest.raises(ValueError):
        control.set_lip_sync(1.001)
    with pytest.raises(ValueError):
        control.set_expression(None, duration=0.5)


def make_sdk(*, parameters=("Jaw",), parts=(), layers=()):
    """A recording bridge model. Layers are (name, part, points) triples."""
    model = Mock()
    model.structure = ModelStructure(
        "live2d",
        "4.0",
        "cubism-core",
        tuple(
            Layer(name, name, i, "artmesh", i, part=part, vertices=len(points), triangles=1)
            for i, (name, part, points) in enumerate(layers)
        ),
        parts=tuple(Part(name, name, i, None, 1.0) for i, name in enumerate(parts)),
        parameters=tuple(
            Parameter(name, name, i, None, -1, 1, 0) for i, name in enumerate(parameters)
        ),
    )
    model.canvas = (2.0, 2.0, 0.0, 0.0)
    model.parameters = [0.0] * len(parameters)
    model.part_opacities = [1.0] * len(parts)
    model.opacities = [1.0] * len(layers)
    model.orders = list(range(len(layers)))
    model.vertices.side_effect = lambda i: np.array(layers[i][2], np.float32)
    model.triangles.side_effect = lambda i: np.array([[0, 1, 2]], np.uint16)
    model.motion_finished.return_value = False
    motions, faces = iter(range(99)), iter(range(99))
    model.add_motion.side_effect = lambda *_: next(motions)
    model.add_expression.side_effect = lambda *_: next(faces)
    return SimpleNamespace(model=lambda data: model, version="fixture"), model


def write_model(folder, motions=None, expressions=(), **settings):
    """Settings with empty but present resource files."""
    (folder / "a.moc3").write_bytes(b"MOC3")
    refs = {"Moc": "a.moc3", "Textures": [], "Motions": {}}
    for group, count in (motions or {}).items():
        refs["Motions"][group] = [{"File": f"{group}{i}.motion3.json"} for i in range(count)]
        for i in range(count):
            (folder / f"{group}{i}.motion3.json").write_text("{}")
    refs["Expressions"] = [{"Name": n, "File": n + ".exp3.json"} for n in expressions]
    for name in expressions:
        (folder / (name + ".exp3.json")).write_text('{"FadeOutTime": 0.25}')
    src = folder / "fixture.model3.json"
    src.write_text(json.dumps({"FileReferences": refs, **settings}))
    return src


def shown(model):
    return [c.args for c in model.show_expression.call_args_list]


def test_temporary_expression_lip_sync_precedence_and_loops(tmp_path):
    box = [(-1, -1), (1, -1), (-1, 1)]
    sdk, model = make_sdk(layers=[("face", None, box), ("far", None, [(5, 5), (6, 5), (5, 6)])])
    areas = [{"Name": "Head", "Id": "far"}, {"Name": "Body", "Id": "face"}]
    src = write_model(tmp_path, {"Idle": 1}, ["Smile"], HitAreas=areas)
    engine = Renderer(32, 32, src=src, sdk=sdk, lip_sync_ids=["Jaw"])
    engine.command("expression", "Smile", 0.75)
    assert shown(model) == [(0, 0)]
    engine.command("lip_sync", 0.75)
    assert engine.draw(0)["parameters"] == {"Jaw": 0.5}
    assert model.advance.call_args.args == (0, [(0, HOLD, 0.5)])
    engine.command("parameter", "Jaw", 2)
    assert engine.draw(0)["parameters"] == {"Jaw": 1}
    engine.command("parameter", "Jaw", None)
    assert engine.draw(0)["parameters"] == {"Jaw": 0.5}
    engine.command("lip_sync", None)
    assert engine.draw(0)["parameters"] == {}
    assert engine.command("hit", 0, 0)["areas"] == ["Body"]
    engine.command("motion", "Idle", 0, True)
    model.motion_finished.return_value = True
    assert engine.draw(0.3)["iterations"] == 1
    next_loop = engine.draw(0.2)
    assert next_loop["iterations"] == 2 and next_loop["time"] == pytest.approx(0.2)
    engine.command("stop_motion")
    assert engine.draw(0)["iterations"] == 0
    engine.close()


def test_no_mouth_parameter_fails_explicitly(tmp_path):
    src = write_model(tmp_path)
    sdk, _ = make_sdk(parameters=("Eye",))
    engine = Renderer(32, 32, src=src, sdk=sdk)
    with pytest.raises(ValueError, match="No lip sync"):
        engine.command("lip_sync", 0.4)
    engine.close()
    with pytest.raises(ValueError, match="Unknown lip sync"):
        Renderer(32, 32, src=src, sdk=sdk, lip_sync_ids=["missing"])


def test_reaction_repeats_return_to_the_same_loop(tmp_path):
    src = write_model(tmp_path, {"Idle": 1, "Tap": 2})
    sdk, m = make_sdk()
    engine = Renderer(160, 160, src=src, sdk=sdk, motion=("Idle", 0), loop=True)
    try:
        engine.command("one_shot", "Tap", 0, None)
        engine.command("one_shot", "Tap", 1, None)
        frame = engine.draw(0.03)
        assert frame["return_to"] == ("Idle", 0) and frame["motion"] == ("Tap", 1)
        with pytest.raises(ValueError):
            engine.command("one_shot", "Tap", 0, ["Missing", 0])
        assert engine.draw(0)["motion"] == ("Tap", 1)
        m.motion_finished.return_value = True
        complete = engine.draw(0.25)
        assert complete["motion_finished"] and complete["loops_crossed"] == 0
        m.motion_finished.return_value = False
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
    src = write_model(tmp_path, expressions=["Smile", "Wink"])
    sdk, m = make_sdk()
    engine = Renderer(128, 128, src=src, sdk=sdk, expression="Smile")
    try:
        assert shown(m) == [(0, 0)]
        engine.command("expression", "Wink", 0.35)
        assert engine.draw(0.2)["expression"] == "Smile"
        assert shown(m)[1:] == [(0, 1)]
        engine.draw(0.15)
        assert shown(m)[2:] == [(0, 0)]
        engine.command("expression", "Smile")
        assert len(shown(m)) == 3  # Already shown, so it does not fade in again.
        engine.command("expression", None)
        assert engine.draw(0.1)["expression"] is None
        # An empty expression takes over the fade-out time of the last one.
        assert shown(m)[3:] == [(0, 2)]
        assert json.loads(m.add_expression.call_args.args[0])["FadeInTime"] == 0.25
    finally:
        engine.close()
