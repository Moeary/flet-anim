"""Live2D playback controls against a recording SDK, plus an optional authorized model."""

import json
import math
import os
import struct
import wave
from pathlib import Path

import pytest

import flet_anim as anim
from flet_anim import Live2D
from flet_anim.core import tint
from flet_anim.live2d.opacity import Curve, channels, pose_ids
from flet_anim.live2d.resources import discover, motion_timing
from flet_anim.live2d.speech import level_at, read_levels

np = pytest.importorskip("numpy", reason="Model extras are not installed")
from test_live2d import make_sdk, shown  # noqa: E402

from flet_anim.live2d._native import ADD, ADD_AFTER_PHYSICS, HOLD  # noqa: E402
from flet_anim.live2d.renderer import Renderer  # noqa: E402

MODEL = os.getenv("LIVE2D_MODEL")


def motion(path, duration=1.0, events=()):
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = [{"Time": t, "Value": v} for t, v in events]
    path.write_text(json.dumps({"Meta": {"Duration": duration}, "UserData": rows}))
    return path


def tone(path, levels, *, rate=8000, width=2, channels=1):
    """One 0.25 second block of a sine wave per requested amplitude."""
    with wave.open(str(path), "wb") as out:
        out.setnchannels(channels)
        out.setsampwidth(width)
        out.setframerate(rate)
        frames = bytearray()
        for level in levels:
            for i in range(rate // 4):
                value = level * math.sin(i * 0.8)
                if width == 1:
                    sample = bytes([round(value * 127) + 128])
                else:
                    sample = struct.pack("<i", round(value * (2**31 - 1)))[4 - width :]
                frames += sample * channels
        out.writeframes(bytes(frames))
    return path


@pytest.fixture
def rig(tmp_path):
    """Two idle motions, a tap with sound and user data, two parts and three ArtMeshes."""
    motion(tmp_path / "idle0.motion3.json", 2.0)
    motion(tmp_path / "idle1.motion3.json", 3.0)
    motion(tmp_path / "tap.motion3.json", 1.0, [(0.75, "land"), (0.25, "jump"), (1.0, "end")])
    tone(tmp_path / "tap.wav", [0.0, 0.8])
    (tmp_path / "physics.json").write_text(
        json.dumps({"PhysicsSettings": [{"Output": [{"Destination": {"Id": "Hair"}}]}]})
    )
    (tmp_path / "notes.json").write_text(
        json.dumps({"UserData": [{"Target": "ArtMesh", "Id": "face", "Value": "note"}]})
    )
    (tmp_path / "rig.moc3").write_bytes(b"MOC3")
    for name in ("Smile", "Wink", "Blush"):
        (tmp_path / f"{name}.exp3.json").write_text("{}")
    src = tmp_path / "rig.model3.json"
    src.write_text(
        json.dumps(
            {
                "FileReferences": {
                    "Moc": "rig.moc3",
                    "Textures": [],
                    "Expressions": [
                        {"Name": name, "File": f"{name}.exp3.json"}
                        for name in ("Smile", "Wink", "Blush")
                    ],
                    "Physics": "physics.json",
                    "UserData": "notes.json",
                    "Motions": {
                        "Idle": [{"File": "idle0.motion3.json"}, {"File": "idle1.motion3.json"}],
                        "Tap": [{"File": "tap.motion3.json", "Sound": "tap.wav"}],
                    },
                },
                "Groups": [{"Target": "Parameter", "Name": "LipSync", "Ids": ["Jaw"]}],
            }
        )
    )
    corners = [(-1, -1), (1, -1), (-1, 1)]
    sdk, model = make_sdk(
        parameters=("Jaw", "Angle", "Hair"),
        parts=("Body", "Arm"),
        layers=[("face", "Body", corners), ("torso", "Body", corners), ("hand", "Arm", corners)],
    )
    engines = []

    def make(**options):
        engines.append(Renderer(64, 64, src=src, sdk=sdk, **options))
        return engines[-1]

    yield make, model, src
    for engine in engines:
        engine.close()


def calls(model, *names):
    return [(c[0], *c.args) for c in model.mock_calls if c[0] in names]


def test_opacity_samples_steps_beziers_and_single_points():
    curve = Curve.read([0, 0.2, 2, 0.25, 0.5, 3, 0.5, 0.75, 0, 1, 1.25], False)
    assert [curve.at(t) for t in (0.0, 0.249, 0.25, 0.49, 0.5, 0.75, 1.0)] == [
        0.2,
        0.2,
        0.75,
        0.75,
        0.75,
        1.0,
        1.0,
    ]
    assert Curve.read([0.4, 0.5], False).at(0) == 0.5
    points = [0, 0, 1, 0, 1 / 3, 0, 2 / 3, 1, 1]
    assert Curve.read(points, False).at(0.125) == pytest.approx(0.5)
    assert Curve.read(points, True).at(0.125) == pytest.approx(0.125)
    for raw in ([], [0, 1, 9, 1, 1], [0, 1, 1], [0, math.inf], [1, 0, 0, 0.5, 0]):
        with pytest.raises(ValueError, match="opacity"):
            Curve.read(raw, False)
    posed = pose_ids(b'{"Groups":[[{"Id":"a","Link":["b"]}]]}')
    assert posed == {"a", "b"}
    rows = [{"Target": "PartOpacity", "Id": key, "Segments": [0, 0.4]} for key in "abcd"]
    _, direct = channels(json.dumps({"Curves": rows}).encode(), {"a": 0, "b": 1, "c": 2}, posed)
    assert list(direct) == [2]


def test_motion_opacity_composes_with_tint_and_restores_parts(rig):
    make, model, src = rig
    path = src.parent / "idle0.motion3.json"
    data = json.loads(path.read_text())
    data["Curves"] = [
        {"Target": "Model", "Id": "Opacity", "Segments": [0, 0, 0, 2, 1]},
        {"Target": "PartOpacity", "Id": "Arm", "Segments": [0, 1, 0, 2, 0]},
    ]
    path.write_text(json.dumps(data))
    engine = make()
    engine.command("motion", "Idle", 0, True)
    engine.command("tint", [1, 0.8, 0.7, 0.5], [1, 0.4, 0.2])
    assert engine.draw(0.5)["model_opacity"] == 0.25
    assert engine.tint == ((1, 0.8, 0.7, 0.125), [1, 0.4, 0.2])
    model.set_part_opacity.assert_called_with(1, 0.75)
    engine.command("part", "Arm", 0.4)
    engine.command("seek", 1.5)
    assert engine.draw(0)["model_opacity"] == 0.75
    model.set_part_opacity.assert_called_with(1, 0.4)
    engine.command("part", "Arm", None)
    engine.draw(0)
    model.set_part_opacity.assert_called_with(1, 0.25)
    engine.command("motion", "Idle", 1, True)
    assert engine.draw(0)["model_opacity"] == 1.0
    assert engine.tint == ([1, 0.8, 0.7, 0.5], [1, 0.4, 0.2])
    model.set_part_opacity.assert_called_with(1, engine.structure.parts[1].opacity)
    assert Live2D(src).model_opacity == 1.0


def test_motion_start_carries_sound_and_duration_and_user_data_is_timed(rig):
    make, model, src = rig
    engine = make()
    assert engine.info["events"] == ["end", "jump", "land"]
    assert engine.info["user_data"] == {"face": "note"}
    assert engine.info["motion_durations"] == {"Idle": [2.0, 3.0], "Tap": [1.0]}
    assert engine.info["motion_sounds"] == [["Tap", 0, str(src.parent / "tap.wav")]]
    engine.command("motion", "Tap", 0, False)
    state = engine.draw(0.1)
    assert state["duration"] == 1.0
    assert state["_events"] == [
        [
            "motion_start",
            {
                "group": "Tap",
                "index": 0,
                "duration": 1.0,
                "sound": str(src.parent / "tap.wav"),
            },
        ]
    ]
    assert [(k, v["name"]) for k, v in engine.draw(0.2)["_events"]] == [("animation_event", "jump")]
    assert not engine.draw(0.1)["_events"]
    # A long final step still reports everything, before the end of the motion.
    model.motion_finished.return_value = True
    kinds = [(k, v.get("name")) for k, v in engine.draw(5)["_events"]]
    assert kinds == [("animation_event", "land"), ("animation_event", "end"), ("motion_end", None)]
    assert not engine.draw(1)["_events"]


def test_priority_decides_whether_a_request_interrupts(rig):
    make, model, _ = rig
    engine = make()
    engine.command("motion", "Idle", 0, True, 1)
    engine.command("motion", "Tap", 0, False, 1)
    assert engine.draw(0)["motion"] == ("Idle", 0)
    engine.command("motion", "Tap", 0, False, 2)
    engine.command("motion", "Idle", 1, False, 2)
    assert engine.draw(0)["motion"] == ("Tap", 0)
    engine.command("motion", "Idle", 1, False)
    assert engine.draw(0)["motion"] == ("Idle", 1)
    engine.command("motion", "Tap", 0, False)
    engine.draw(0.1)
    # Restarting is not a competing request.
    engine.command("stop_motion")
    engine.command("motion", "Idle", 1, False, 1)
    engine.draw(0.5)
    model.reset_mock()
    engine.command("restart")
    assert engine.draw(0)["time"] == 0 and model.start_motion.called
    engine.command("motion", "Tap", 0, False, 2)
    assert engine.draw(0)["motion"] == ("Tap", 0)
    # Nothing blocks a low priority once the motion has ended.
    model.motion_finished.return_value = True
    engine.draw(0.1)
    model.motion_finished.return_value = False
    engine.command("motion", "Idle", 0, False, 1)
    assert engine.draw(0)["motion"] == ("Idle", 0)


def test_shuffle_changes_motion_each_loop_and_survives_a_reaction(rig):
    make, model, _ = rig
    engine = make(shuffle="Idle")
    seen = [engine.draw(0)["motion"]]
    model.motion_finished.return_value = True
    engine.draw(0.1)
    for _ in range(4):
        state = engine.draw(0.1)
        seen.append(state["motion"])
        assert state["shuffle"] == "Idle" and state["loop"]
    assert set(seen) == {("Idle", 0), ("Idle", 1)}
    assert all(a != b for a, b in zip(seen, seen[1:], strict=False))
    model.motion_finished.return_value = False
    engine.command("one_shot", "Tap", 0, None)
    assert engine.draw(0)["shuffle"] == "Idle"
    model.motion_finished.return_value = True
    engine.draw(0.1)
    model.motion_finished.return_value = False
    state = engine.draw(0.1)
    assert state["motion"][0] == "Idle" and state["shuffle"] == "Idle" and state["loop"]
    engine.command("motion", "Tap", 0, False)
    assert engine.draw(0)["shuffle"] is False
    with pytest.raises(ValueError, match="Unknown motion group"):
        engine.command("random", "Missing", False)


def test_seek_replays_the_motion_and_skips_passed_events(rig):
    make, model, _ = rig
    engine = make()
    with pytest.raises(ValueError, match="seekable"):
        engine.command("seek", 0.5)
    engine.command("motion", "Tap", 0, False)
    engine.draw(0)
    model.reset_mock()
    engine.command("seek", 0.5)
    steps = [c.args[0] for c in model.advance.call_args_list]
    assert steps[0] == 0 and sum(steps) == pytest.approx(0.5)
    # Gaze and expressions hold still meanwhile.
    assert {c.kwargs["face"] for c in model.advance.call_args_list} == {0.0}
    order = [c[0] for c in calls(model, "stop_motions", "reset_parameters", "start_motion")]
    assert order == ["stop_motions", "reset_parameters", "start_motion"]
    state = engine.draw(0)
    assert state["time"] == 0.5 and not state["_events"]
    assert [v["name"] for _, v in engine.draw(0.3)["_events"]] == ["land"]
    engine.command("motion", "Idle", 0, True)
    engine.command("seek", 4.5)
    assert engine.draw(0)["time"] == pytest.approx(0.5)


def test_reset_dynamics_keeps_motion_and_manual_parameters(rig):
    make, model, _ = rig
    model.can_reset_dynamics = True
    engine = make()
    assert engine.info["reset_dynamics"]
    engine.command("motion", "Tap", 0, False)
    engine.command("parameter", "Angle", 0.4)
    engine.draw(0.2)
    model.reset_mock()
    engine.command("reset_dynamics")
    assert calls(model, "reset_dynamics", "reset_parameters", "stop_motions") == [
        ("reset_dynamics",)
    ]
    assert engine.draw(0)["time"] == pytest.approx(0.2)
    assert engine.parameters["Angle"] == pytest.approx(0.4)


def test_render_size_follows_pixel_ratio_independently_of_layout():
    player = Live2D("model.model3.json", width=128, height=96, pixel_ratio=1.5)
    assert player.render_size == (192, 144)
    assert player.clone(pixel_ratio=1).render_size == (128, 96)


def test_timeline_follows_the_motion_duration():
    view = anim.Live2D("a.model3.json")
    timeline = anim.AnimationTimeline(view)
    assert not timeline.visible
    view._state = {"duration": 4.0, "time": 1.0, "motion": ["Idle", 0]}
    timeline.refresh()
    assert timeline.visible and timeline.progress == 0.25
    timeline.seek(0.5)
    assert view._take_commands() == [("seek", 2.0)]


def test_timeline_steps_at_the_asset_rate_and_accumulates_unacknowledged_steps(rig):
    make, _model, src = rig
    path = src.parent / "idle0.motion3.json"
    path.write_text(json.dumps({"Meta": {"Duration": 2, "Fps": 24}}))
    engine = make()
    engine.command("motion", "Idle", 0, True)
    view = anim.Live2D(src, fps=60, speed=0.25)
    view._state = engine.draw(0.27)
    assert view.motion_fps == 24
    control = anim.AnimationTimeline(view)
    assert control.step(1) == pytest.approx(7 / 24)
    assert control.step(1) == pytest.approx(8 / 24)
    assert view.paused
    assert view._take_commands() == [("seek", pytest.approx(8 / 24))]
    assert control.step(-1) == pytest.approx(7 / 24)
    engine.command("motion", "Idle", 1, True)
    view._state = engine.draw(0.01)
    assert view.motion_fps is None
    assert control.step(-1) == 0
    assert control.step(1, fps=25) == pytest.approx(1 / 25)
    with pytest.raises(ValueError):
        control.step(0)
    for bad in (True, -1, math.nan, math.inf, 1001):
        with pytest.raises(ValueError):
            control.step(1, fps=bad)
    control.bind(None)
    with pytest.raises(RuntimeError):
        control.step(1)


@pytest.mark.parametrize("rate", [True, 0, -2, 10**320, "25", 2000, None])
def test_bad_authored_rate_does_not_hide_the_motion(rig, rate):
    make, _model, src = rig
    (src.parent / "idle0.motion3.json").write_text(
        json.dumps({"Meta": {"Duration": 2, "Fps": rate}})
    )
    engine = make()
    engine.command("motion", "Idle", 0, True)
    state = engine.draw(0)
    assert state["duration"] == 2 and state["motion_fps"] is None


def test_held_values_precede_physics_and_offsets_are_not_applied_twice(rig):
    make, model, _ = rig
    engine = make(auto_breath=False, auto_blink=False)
    engine.command("parameter", "Angle", 0.5)
    engine.command("offset", "Hair", 0.25)
    engine.command("offset", "Jaw", 0.1)
    engine.command("offset", "Angle", 0.1)
    state = engine.draw(0.1)
    delta, changes = model.advance.call_args.args
    assert delta == 0.1 and changes == [
        (1, HOLD, 0.5),
        (2, ADD_AFTER_PHYSICS, 0.25),
        (0, ADD, 0.1),
    ]
    assert state["parameter_offsets"] == {"Hair": 0.25, "Jaw": 0.1, "Angle": 0.1}
    engine.command("physics", False)
    assert engine.draw(0.1)["physics"] is False
    # Without physics, its outputs are ordinary parameters.
    assert (2, ADD, 0.25) in model.advance.call_args.args[1]
    assert model.advance.call_args.kwargs["physics"] is False


def test_automatic_effects_can_be_switched(rig):
    make, model, _ = rig
    engine = make(auto_breath=False)
    engine.draw(0.1)
    flags = model.advance.call_args.kwargs
    assert flags["blink"] and not flags["breath"] and flags["face"] == 0.1
    engine.command("blink", False)
    engine.command("breath", True)
    engine.draw(0.1)
    flags = model.advance.call_args.kwargs
    assert flags["breath"] and not flags["blink"]


def test_expressions_combine_and_release_individually(rig):
    make, model, _ = rig
    engine = make(expression=["Smile", "Wink"])
    # Channels 1 to 3 combine, channel 0 is for a single expression.
    assert shown(model) == [(1, 0), (2, 1)]
    model.show_expression.reset_mock()
    engine.command("expression", ["Wink", "Blush"])
    assert shown(model) == [(1, 3), (3, 2)]  # Smile fades to an empty one, number 3.
    model.show_expression.reset_mock()
    engine.command("expression", "Smile", 0.5)
    assert engine.draw(0)["expression"] == ["Wink", "Blush"]
    assert shown(model) == [(2, 3), (3, 3), (0, 0)]
    engine.draw(0.5)
    assert shown(model)[3:] == [(0, 3), (2, 1), (3, 2)]
    engine.command("expression", "Smile")
    with pytest.raises(ValueError, match="Unknown expression"):
        engine.command("expression", ["Smile", "Nope"])
    assert engine.draw(0)["expression"] == "Smile"


def test_part_and_layer_colors_compose_in_call_order(rig):
    make, model, _ = rig
    engine = make()
    engine.command("color", "layer", "hand", [0, 1, 0])
    model.reset_mock()
    engine.command("color", "part", "Arm", [1, 0, 0], [0, 0, 1])
    # A Part colors its children, so single ArtMeshes always follow.
    assert calls(model, "color") == [
        ("color", "part", 1, None, None),
        ("color", "part", 1, [1, 0, 0], [0, 0, 1]),
        ("color", "layer", 2, [0, 1, 0], None),
    ]
    model.reset_mock()
    engine.command("color", "layer", "hand", None)
    assert calls(model, "color") == [
        ("color", "layer", 2, None, None),
        ("color", "part", 1, [1, 0, 0], [0, 0, 1]),
    ]
    for kind in ("part", "layer"):
        with pytest.raises(ValueError, match="Unknown"):
            engine.command("color", kind, "Missing", [1, 1, 1])


def test_unreadable_motions_are_reported_and_shuffle_skips_them(rig):
    make, model, src = rig

    def load(data, *fades):
        if b"3.0" in data:
            raise ValueError("bad curve")
        return 0

    model.add_motion.side_effect = load
    engine = make(shuffle="Idle")
    events = []
    for _ in range(12):
        model.motion_finished.return_value = True
        state = engine.draw(0.1)
        events += state["_events"]
        assert state["motion"] == ("Idle", 0)
    errors = [data for name, data in events if name == "error"]
    assert len(errors) <= 1 and all("idle1.motion3.json: bad curve" in e for e in errors)
    with pytest.raises(ValueError, match="idle1.motion3.json: bad curve"):
        engine.command("motion", "Idle", 1, False)
    assert engine.draw(0)["motion"] == ("Idle", 0)
    (src.parent / "tap.motion3.json").unlink()
    with pytest.raises(ValueError, match="Missing Live2D asset: tap.motion3.json"):
        engine.command("motion", "Tap", 0, False)


def test_extra_files_extend_the_inventory_and_are_discovered(rig):
    make, model, src = rig
    (src.parent / "more").mkdir()
    wave_file = motion(src.parent / "more/wave.motion3.json", 4.0)
    angry = src.parent / "more/Angry.exp3.json"
    angry.write_text("{}")
    assert discover(src) == ([wave_file], {"Angry": angry})
    view = Live2D(src, discover=True)
    assert [a.label for a in view.actions][-1] == "Extra[0] · wave"
    options = view.session().options
    assert options["extra_motions"] == {"Extra": [str(wave_file.resolve())]}
    engine = make(extra_motions={"Idle": [wave_file]}, extra_expressions={"Angry": angry})
    assert engine.info["motions"] == {"Idle": 3, "Tap": 1}
    assert engine.info["motion_labels"]["Idle"] == ["idle0", "idle1", "wave"]
    assert engine.info["motion_durations"]["Idle"] == [2.0, 3.0, 4.0]
    assert engine.info["expressions"][-1] == "Angry"
    engine.command("motion", "Idle", 2, False)
    assert engine.draw(0)["duration"] == 4.0
    with pytest.raises(ValueError, match="Cannot load"):
        make(extra_motions={"Idle": [src.parent / "absent.motion3.json"]})
    with pytest.raises(ValueError, match="list of files"):
        Live2D(src, extra_motions={"Idle": "one.motion3.json"})


@pytest.mark.parametrize("content", ["", "[]", '{"Meta": 3, "UserData": {"a": 1}}'])
def test_unreadable_motion_metadata_is_ignored(tmp_path, content):
    path = tmp_path / "bad.motion3.json"
    path.write_text(content)
    assert motion_timing(path) == (None, [])
    assert motion_timing(tmp_path / "old.mtn") == (None, [])


@pytest.mark.parametrize("width", [1, 2, 3, 4])
def test_wav_levels_follow_loudness(tmp_path, width):
    path = tone(tmp_path / "speech.wav", [0, 0.1, 0.4, 0], width=width, channels=2)
    levels = read_levels(path)
    assert len(levels) == 60
    assert level_at(levels, 0.1) == pytest.approx(0, abs=0.02)
    assert level_at(levels, 0.35) == pytest.approx(0.25, abs=0.05)
    assert level_at(levels, 0.6) == pytest.approx(1, abs=0.05)
    assert level_at(levels, -1) == level_at(levels, 9) == 0
    # Background noise alone must not open the mouth.
    assert max(read_levels(tone(tmp_path / "hiss.wav", [0.001], width=4))) < 0.1


def test_speech_drives_the_mouth_and_reports_its_end(rig):
    make, _, src = rig
    engine = make()
    engine.command("speak", str(src.parent / "tap.wav"), 0.1, 1.0)
    quiet = engine.draw(0.2)
    assert quiet["speaking"] and quiet["parameters"]["Jaw"] == pytest.approx(-1, abs=0.05)
    engine.draw(0.25)
    loud = engine.draw(0)
    assert loud["mouth"] == pytest.approx(1, abs=0.05)
    engine.command("lip_sync", 0.5)
    assert engine.draw(0)["parameters"]["Jaw"] == 0
    engine.command("lip_sync", None)
    assert engine.draw(1)["_events"] == [["speech_end", {}]]
    end = engine.draw(0)
    assert not end["speaking"] and end["mouth"] is None and not end["parameters"]
    (src.parent / "song.mp3").write_bytes(b"ID3\x04" * 20)
    with pytest.raises(ValueError, match="PCM WAV"):
        engine.command("speak", str(src.parent / "song.mp3"), 0.0, 1.0)


def test_motion_sound_lip_sync_is_optional_and_ends_with_the_motion(rig):
    make, _, _ = rig
    engine = make()
    engine.command("motion", "Tap", 0, False)
    assert not engine.draw(0.3)["speaking"]
    engine = make(motion_lip_sync=True)
    engine.command("motion", "Tap", 0, False)
    engine.draw(0.3)
    assert engine.draw(0)["mouth"] == pytest.approx(1, abs=0.05)
    engine.command("seek", 0.1)
    assert engine.draw(0)["mouth"] == pytest.approx(0, abs=0.05)
    engine.draw(5)
    engine.command("seek", 0.3)
    assert engine.draw(0)["mouth"] == pytest.approx(1, abs=0.05)
    engine.command("motion", "Idle", 0, False)
    state = engine.draw(0)
    assert state["mouth"] is None and "speech_end" not in dict(state["_events"])


def test_mirror_keeps_pointer_and_queries_on_the_displayed_side(rig):
    make, model, _ = rig
    engine = make(mirrored=True)
    engine.command("view", 1, 0.25, 0.5)
    mirrored = engine.get_mesh("face").vertices
    engine.command("drag", 10, 20)
    assert model.gaze.call_args.args == pytest.approx((0.6875, 0.375))
    right = engine.command("hit", 63, 40)
    assert right["x"] == 63 and right["drawables"] == ["hand", "torso", "face"]
    assert not engine.command("hit", 10, 40)["drawables"]
    engine.command("mirror", False)
    plain = engine.get_mesh("face").vertices
    # The offset still moves the displayed model by a quarter of the view.
    assert [(80 - x, y) for x, y in mirrored] == list(plain)
    assert engine.command("hit", 10, 40)["drawables"] == ["hand", "torso", "face"]
    assert plain[0] == (8, 48)
    # The remainder of a fade is as invisible as zero.
    model.opacities, model.part_opacities = [1, 1e-4, 1], [1, 0]
    hit = engine.command("hit", 9, 47)
    assert hit["drawables"] == ["hand", "face"] and hit["parts"] == ["Body"]
    pose = engine.get_pose()
    assert [(item.order, item.visible) for item in pose.layers] == [
        (0, True),
        (1, False),
        (2, True),
    ]
    model.parameters = [0.1, 0.2, 0.3]
    assert engine.get_parameters() == {"Jaw": 0.1, "Angle": 0.2, "Hair": 0.3}
    frame = bytearray(range(24))
    tint.mirror(frame, 3)
    assert list(frame[:12]) == [8, 9, 10, 11, 4, 5, 6, 7, 0, 1, 2, 3]


def test_frame_tint_multiplies_fades_and_screens():
    frame = bytearray([200, 100, 50, 255, 0, 0, 0, 0, 64, 64, 64, 128])
    tint.apply(frame, (1.0, 0.5, 0.0, 1.0), None)
    assert list(frame) == [200, 50, 0, 255, 0, 0, 0, 0, 64, 32, 0, 128]
    tint.apply(frame, (1.0, 1.0, 1.0, 0.5), None)
    assert list(frame) == [100, 25, 0, 128, 0, 0, 0, 0, 32, 16, 0, 64]
    tint.apply(frame, None, (1.0, 1.0, 1.0))
    assert list(frame) == [128, 128, 128, 128, 0, 0, 0, 0, 64, 64, 64, 64]
    before = np.random.default_rng(1).integers(0, 256, 4096, np.uint8).tobytes()
    same = bytearray(before)
    tint.apply(same, (1.0, 1.0, 1.0, 1.0), None)
    assert same == before


def test_public_commands_and_clone():
    view = Live2D("a.model3.json", expression=["Smile", "Wink"], shuffle="Idle", physics=False)
    assert view.session().options["expression"] == ["Smile", "Wink"]
    view.play_random(loop=True, priority="idle")
    view.play_motion("Tap", 1, priority="normal")
    view.set_color("#ff8000", screen="#102030")
    view.set_part_color("Arm", (1, 0, 0))
    view.set_part_color("Arm", None)
    view.set_physics(True)
    view.offset_parameter("Angle", 4)
    view.seek(2)
    view.reset_dynamics()
    view.reset_dynamics()
    sent = view._take_commands()
    assert sent.count(("reset_dynamics",)) == 1
    assert ("random", True, True, 1) in sent and ("motion", "Tap", 1, False, 2) in sent
    assert ("color", "part", "Arm", None, None) in sent and ("seek", 2.0) in sent
    assert ("offset", "Angle", 4.0) in sent and ("physics", True) in sent
    assert next(c for c in sent if c[0] == "tint")[1] == [1, 128 / 255, 0, 1]
    view._state = {"shuffle": "Idle", "motion": ["Idle", 1], "expression": ["Smile", "Wink"]}
    view._state |= {"auto_blink": True, "auto_breath": True, "physics": False, "loop": True}
    copy = view.clone()
    assert copy._options["shuffle"] == "Idle" and copy._options["motion"] is None
    assert copy._options["physics"] is False
    other = view.clone(motion=("Tap", 0))
    assert other._options["shuffle"] is False and other._options["motion"] == ("Tap", 0)
    with pytest.raises(TypeError, match="not both"):
        Live2D("a.model3.json", motion=("Idle", 0), shuffle=True)
    for bad in (
        lambda: view.play_motion("Tap", priority="high"),
        lambda: view.seek(-1),
        lambda: view.set_color("no-color"),
        lambda: view.offset_parameter("Angle", math.inf),
        lambda: view.set_expression([]),
        lambda: view.set_expression(["Smile", "Wink"], duration=1),
    ):
        with pytest.raises(ValueError):
            bad()


@pytest.mark.skipif(not MODEL, reason="Set LIVE2D_MODEL to an authorized model JSON")
async def test_authorized_model_colors_seek_and_restore():
    view = Live2D(Path(MODEL or ""), width=200, height=260, auto_blink=False, auto_breath=False)
    async with view.session() as s:
        plain = await s.frame(0)
        white = await s.frame(0, ("tint", None, [1, 1, 1]))
        pixels = np.frombuffer(white.pixels, np.uint8).reshape(-1, 4)
        assert (pixels[:, :3] == pixels[:, 3:]).all() and pixels.any()
        assert (await s.frame(0, ("tint", None, None))).pixels == plain.pixels
        flipped = await s.frame(0, ("mirror", True))
        shape = (260, 200, 4)
        assert np.array_equal(
            np.frombuffer(flipped.pixels, np.uint8).reshape(shape)[:, ::-1],
            np.frombuffer(plain.pixels, np.uint8).reshape(shape),
        )
        await s.frame(0, ("mirror", False))
        values = await s.get_parameters()
        assert set(values) == set(s.info["parameters"])
        name, (_, top, _) = next(iter(s.info["parameters"].items()))
        await s.frame(0, ("parameter", name, top))
        assert (await s.get_parameters())[name] == pytest.approx(top)
        await s.frame(0, ("parameter", name, None))
        colored = await s.frame(0, *(("color", "part", p, [1, 0, 0]) for p in s.info["parts"]))
        assert colored.pixels != plain.pixels
        restored = await s.frame(0, *(("color", "part", p, None) for p in s.info["parts"]))
        assert restored.pixels == plain.pixels
        timed = [a for a in s.actions if a.duration and a.duration > 1]
        if timed:
            group, index = timed[0].motion
            await s.frame(0, ("motion", group, index, False))
            middle = await s.frame(0, ("seek", timed[0].duration / 2))
            assert middle.state["time"] == pytest.approx(timed[0].duration / 2)
            start = await s.frame(0, ("seek", 0))
            assert start.state["time"] == 0 and start.pixels != middle.pixels
            again = await s.frame(0, ("seek", timed[0].duration / 2))
            if s.info.get("reset_dynamics"):
                assert again.pixels == middle.pixels
            # Older bridges retain a little of the previous pose's momentum.
            a, b = (np.frombuffer(f.pixels, np.uint8).astype(int) for f in (again, middle))
            assert abs(a - b).mean() < 0.05 < abs(a - np.frombuffer(start.pixels, np.uint8)).mean()


@pytest.mark.skipif(not MODEL, reason="Set LIVE2D_MODEL to an authorized model JSON")
async def test_authorized_model_dynamics_rewind_after_scrubbing():
    view = Live2D(Path(MODEL or ""), width=192, height=192, auto_blink=False, auto_breath=True)
    async with view.session() as session:
        await session.frame(0)
        if not session.info.get("reset_dynamics"):
            return  # Old ABI 1, still able to seek.
        for action in [a for a in session.actions if a.duration and a.duration > 0.05][:12]:
            start = ("motion", *action.motion, False)
            await session.frame(0, start)
            seconds = action.duration * 0.381
            frame = await session.frame(0, ("seek", seconds))
            parameters = await session.get_parameters()
            for fraction in (0.97, 0.13, 0.67, 0.5, 0.0):
                await session.frame(0, ("seek", action.duration * fraction))
            again = await session.frame(0, ("seek", seconds))
            assert again.pixels == frame.pixels
            assert await session.get_parameters() == parameters
            reset = await session.frame(0, ("reset_dynamics",))
            assert reset.state["time"] == pytest.approx(seconds)
            assert reset.state["motion"] == frame.state["motion"]


def test_discovery_preserves_declared_and_explicit_expression_names(rig):
    _, _, src = rig
    root = src.parent
    doc = json.loads(src.read_text())
    doc["FileReferences"]["Expressions"].append({"Name": "Happy", "File": "other.json"})
    src.write_text(json.dumps(doc))
    happy = root / "Happy.exp3.json"
    happy.write_text("{}")
    custom = root / "Custom.exp3.json"
    custom.write_text("{}")
    wave = motion(root / "Wave.MOTION3.JSON")
    other = root / "more" / "Happy.EXP3.JSON"
    other.parent.mkdir()
    other.write_text("{}")
    motions, faces = discover(src)
    assert motions == [wave]
    assert faces == {"Happy (2)": happy, "Custom": custom, "more/Happy": other}
    with pytest.raises(ValueError, match="More than 3"):
        discover(src, limit=3)
    view = Live2D(src, discover=True, extra_expressions={"Happy (2)": custom})
    assert view.session().options["extra_expressions"] == {
        "Happy (2)": str(custom.resolve()),
        "Happy (3)": str(happy),
        "more/Happy": str(other),
    }


def test_nonzero_first_frame_anchors_motion_and_expression_once(rig):
    make, model, _ = rig
    engine = make()
    model.reset_mock()
    engine.command("motion", "Tap", 0, False)
    engine.command("expression", "Smile")
    state = engine.draw(0.3)
    assert [call.args[0] for call in model.advance.call_args_list] == [0.0, 0.3]
    assert state["time"] == 0.3
    assert [kind for kind, _ in state["_events"]] == ["motion_start", "animation_event"]
    engine.draw(0.2)
    assert model.advance.call_count == 3
    engine.command("expression", "Wink")
    engine.draw(0)
    engine.draw(0.1)
    assert model.advance.call_count == 5


def test_clone_uses_pending_look_without_consuming_commands():
    actor = Live2D("a.model3.json")
    actor._state = {"motion": ["Idle", 0], "auto_blink": True, "auto_breath": True}
    actor.play_motion("Tap", 1, loop=True)
    actor.set_expression("Smile")
    actor.set_physics(False)
    actor.set_lip_sync(0.75)
    copy = actor.clone()
    assert copy._options["motion"] == ("Tap", 1)
    assert copy._options["expression"] == "Smile"
    assert not copy._options["physics"]
    assert ("lip_sync", 0.75) in copy._changes()
    assert actor.clone(expression=None)._options["expression"] is None
    assert len(actor._take_commands()) == 4
    actor.play_random("Tap", loop=True)
    assert actor.clone()._options["shuffle"] == "Tap"


@pytest.mark.skipif(not MODEL or not anim.available("live2d"), reason="Needs LIVE2D_MODEL and SDK")
async def test_fade_multiplies_the_composited_pixels(tmp_path):
    path = tmp_path / "fade.motion3.json"
    path.write_text(
        json.dumps(
            {
                "Version": 3,
                "Meta": {
                    "Duration": 1,
                    "Loop": False,
                    "Fps": 30,
                    "UserDataCount": 0,
                    "TotalUserDataSize": 0,
                },
                "Curves": [{"Target": "Model", "Id": "Opacity", "Segments": [0, 0, 0, 1, 1]}],
            }
        )
    )
    actor = Live2D(
        MODEL,
        width=130,
        height=160,
        physics=False,
        auto_blink=False,
        auto_breath=False,
        extra_motions={"Fade": [path]},
    )
    async with actor.session() as session:
        original = await session.frame(0)
        start = await session.frame(0, ("motion", "Fade", 0, False))
        assert not any(start.pixels)
        middle = await session.frame(0.5)
        expected = bytearray(original.pixels)
        tint.apply(expected, (1.0, 1.0, 1.0, 0.5), None)
        assert middle.pixels == bytes(expected)
        assert middle.state["model_opacity"] == 0.5
        back = await session.frame(0, ("seek", 0.25))
        assert back.state["model_opacity"] == 0.25
        assert (await session.frame(0, ("stop_motion",))).pixels == original.pixels


@pytest.mark.skipif(not MODEL or not anim.available("live2d"), reason="Needs LIVE2D_MODEL and SDK")
async def test_single_key_motion_plays_as_a_hold_without_changing_the_source(tmp_path):
    path = tmp_path / "one.motion3.json"
    document = {
        "Version": 3,
        "Meta": {
            "Duration": 4,
            "Loop": False,
            "Fps": 30,
            "UserDataCount": 0,
            "TotalUserDataSize": 0,
        },
        "Curves": [{"Target": "Parameter", "Id": "ParamAngleX", "Segments": [0.75, 12]}],
    }
    raw = json.dumps(document).encode()
    path.write_bytes(raw)
    actor = Live2D(
        MODEL,
        width=160,
        height=180,
        physics=False,
        auto_blink=False,
        auto_breath=False,
        extra_motions={"Hold": [path]},
    )
    async with actor.session() as session:
        await session.frame(1.25, ("motion", "Hold", 0, False))
        limits = session.info["parameters"].get("ParamAngleX")
        if limits and limits[0] <= 12 <= limits[1]:
            assert (await session.get_parameters())["ParamAngleX"] == pytest.approx(12)
        await session.frame(0.5)
        assert path.read_bytes() == raw


@pytest.mark.skipif(not MODEL or not anim.available("live2d"), reason="Needs LIVE2D_MODEL and SDK")
async def test_first_delta_matches_explicit_zero_frame():
    actor = Live2D(MODEL, width=160, height=180, physics=False, auto_blink=False, auto_breath=False)
    async with actor.session() as session:
        action = next((a for a in session.actions if a.duration and a.duration > 1), None)
        if action is None:
            pytest.skip("No timed motion")
        await session.frame(0.8, action.command())
        direct = await session.get_parameters()
    async with actor.session() as session:
        await session.frame(0, action.command())
        await session.frame(0.8)
        assert await session.get_parameters() == pytest.approx(direct, abs=1e-5)


@pytest.mark.skipif(not MODEL or not anim.available("live2d"), reason="Needs LIVE2D_MODEL and SDK")
async def test_export_starts_at_the_scrubbed_pose(tmp_path):
    from PIL import Image

    actor = Live2D(MODEL, width=160, height=180, physics=False, auto_blink=False, auto_breath=False)
    async with actor.session() as session:
        action = next((a for a in session.actions if a.duration and a.duration > 1), None)
        if action is None:
            pytest.skip("No timed motion")
        await session.frame(0, action.command())
        expected = (await session.frame(0, ("seek", 0.8))).image()
    output = await actor.export(
        tmp_path / "clip.png", commands=[action.command()], start=0.8, duration=0.2, fps=10
    )
    with Image.open(output) as decoded:
        assert decoded.convert("RGBA").tobytes() == expected.tobytes()


def test_paused_expression_finishes_fade_without_moving_the_clock(rig):
    make, model, src = rig
    (src.parent / "Smile.exp3.json").write_text('{"FadeInTime":2.5}')
    engine = make()
    engine.command("motion", "Tap", 0, False)
    engine.draw(0.2)
    model.reset_mock()
    actor = Live2D(src, autoplay=False)
    actor.set_expression("Smile")
    commands = actor._take_commands()
    assert commands == [("expression", "Smile"), ("settle_expression",)]
    for command in commands:
        engine.command(*command)
    frame = engine.draw(0.0)
    assert frame["time"] == pytest.approx(0.2)
    assert frame["expression"] == "Smile"
    assert [c.kwargs["face"] for c in model.advance.call_args_list] == [0, 2.5, 0]
    assert all(c.args[0] == 0 for c in model.advance.call_args_list)
    assert actor._changes() == []
    actor.resume()
    actor.set_expression("Wink")
    assert actor._take_commands() == [("expression", "Wink")]
