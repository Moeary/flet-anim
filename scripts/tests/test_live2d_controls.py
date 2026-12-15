"""Live2D playback controls against a recording SDK, plus an optional authorized model."""

import json
import math
import os
import struct
import wave
from pathlib import Path

import pytest
from test_live2d import make_sdk

import flet_anim as anim
from flet_anim import Live2D
from flet_anim.core import tint
from flet_anim.live2d.renderer import Renderer
from flet_anim.live2d.resources import discover, motion_timing
from flet_anim.live2d.speech import level_at, read_levels

np = pytest.importorskip("numpy", reason="Model extras are not installed")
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
    src = tmp_path / "rig.model3.json"
    src.write_text(
        json.dumps(
            {
                "FileReferences": {
                    "Moc": "rig.moc3",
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
    sdk, model = make_sdk()
    model.GetParamIds.return_value = ["Jaw", "Angle", "Hair"]
    model.GetMotionGroups.return_value = {"Idle": 2, "Tap": 1}
    model.GetPartIds.return_value = ["Body", "Arm"]
    model.GetDrawableIds.return_value = ["face", "torso", "hand"]
    model.GetDrawableVertexCount.return_value = 3
    model.GetDrawableVertexIndexCount.return_value = 3
    model.GetExpressions.return_value = ["Smile", "Wink", "Blush"]
    counts = {"Idle": 2, "Tap": 1}

    def load(group, path):
        counts[group] = counts.get(group, 0) + 1
        return counts[group] - 1

    model.LoadExtraMotion.side_effect = load
    engines = []

    def make(**options):
        engines.append(Renderer(64, 64, src=src, sdk=sdk, **options))
        return engines[-1]

    yield make, model, src
    for engine in engines:
        engine.close()


def calls(model, *names):
    return [(c[0], *c.args) for c in model.mock_calls if c[0] in names]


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
    model.IsMotionFinished.return_value = True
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
    assert engine.draw(0)["time"] == 0 and model.StartMotion.called
    engine.command("motion", "Tap", 0, False, 2)
    assert engine.draw(0)["motion"] == ("Tap", 0)
    # Nothing blocks a low priority once the motion has ended.
    model.IsMotionFinished.return_value = True
    engine.draw(0.1)
    model.IsMotionFinished.return_value = False
    engine.command("motion", "Idle", 0, False, 1)
    assert engine.draw(0)["motion"] == ("Idle", 0)


def test_shuffle_changes_motion_each_loop_and_survives_a_reaction(rig):
    make, model, _ = rig
    engine = make(shuffle="Idle")
    seen = [engine.draw(0)["motion"]]
    model.IsMotionFinished.return_value = True
    engine.draw(0.1)
    for _ in range(4):
        state = engine.draw(0.1)
        seen.append(state["motion"])
        assert state["shuffle"] == "Idle" and state["loop"]
    assert set(seen) == {("Idle", 0), ("Idle", 1)}
    assert all(a != b for a, b in zip(seen, seen[1:], strict=False))
    model.IsMotionFinished.return_value = False
    engine.command("one_shot", "Tap", 0, None)
    assert engine.draw(0)["shuffle"] == "Idle"
    model.IsMotionFinished.return_value = True
    engine.draw(0.1)
    model.IsMotionFinished.return_value = False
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
    steps = [c[1] for c in calls(model, "UpdateMotion")]
    assert steps[0] == 0 and sum(steps) == pytest.approx(0.5)
    assert not any(c[1] for c in calls(model, "UpdateExpression", "UpdateDrag"))
    state = engine.draw(0)
    assert state["time"] == 0.5 and not state["_events"]
    assert [v["name"] for _, v in engine.draw(0.3)["_events"]] == ["land"]
    engine.command("motion", "Idle", 0, True)
    engine.command("seek", 4.5)
    assert engine.draw(0)["time"] == pytest.approx(0.5)


def test_timeline_follows_the_motion_duration():
    view = anim.Live2D("a.model3.json")
    timeline = anim.AnimationTimeline(view)
    assert not timeline.visible
    view._state = {"duration": 4.0, "time": 1.0, "motion": ["Idle", 0]}
    timeline.refresh()
    assert timeline.visible and timeline.progress == 0.25
    timeline.seek(0.5)
    assert view._take_commands() == [("seek", 2.0)]


def test_held_values_precede_physics_and_offsets_are_not_applied_twice(rig):
    make, model, _ = rig
    engine = make(auto_breath=False, auto_blink=False)
    engine.command("parameter", "Angle", 0.5)
    engine.command("offset", "Hair", 0.25)
    engine.command("offset", "Jaw", 0.1)
    engine.command("offset", "Angle", 0.1)
    model.reset_mock()
    state = engine.draw(0.1)
    order = calls(
        model, "SaveParameters", "SetParamById", "AddParamById", "UpdatePhysics", "UpdatePose"
    )
    assert order == [
        ("SaveParameters",),
        ("SetParamById", "Angle", 0.5, 1.0),
        ("AddParamById", "Jaw", 0.1),
        ("UpdatePhysics", 0.1),
        ("AddParamById", "Hair", 0.25),
        ("UpdatePose", 0.1),
        ("SetParamById", "Angle", 0.5, 1.0),
    ]
    assert state["parameter_offsets"] == {"Hair": 0.25, "Jaw": 0.1, "Angle": 0.1}
    engine.command("physics", False)
    model.reset_mock()
    assert engine.draw(0.1)["physics"] is False
    assert not model.UpdatePhysics.called
    # Without physics, its outputs are ordinary parameters.
    assert ("AddParamById", "Hair", 0.25) in calls(model, "AddParamById")


def test_blink_only_runs_between_motions(rig):
    make, model, _ = rig
    engine = make(auto_breath=False)
    model.UpdateMotion.return_value = True
    engine.draw(0.1)
    assert not model.UpdateBlink.called and not model.UpdateBreath.called
    model.UpdateMotion.return_value = False
    engine.draw(0.1)
    assert model.UpdateBlink.called
    engine.command("blink", False)
    engine.command("breath", True)
    model.reset_mock()
    engine.draw(0.1)
    assert not model.UpdateBlink.called and model.UpdateBreath.called


def test_cubism_2_uses_the_combined_update(rig):
    make, model, _ = rig
    model.Version.return_value = 2
    engine = make()
    engine.command("offset", "Hair", 0.2)
    engine.draw(0.1)
    model.Update.assert_called_once_with(0.1)
    assert not model.UpdateMotion.called
    for command in (("physics", False), ("expression", ["Smile", "Wink"])):
        with pytest.raises(ValueError, match="Cubism 3"):
            engine.command(*command)


def test_expressions_combine_and_release_individually(rig):
    make, model, _ = rig
    engine = make(expression=["Smile", "Wink"])
    names = ("AddExpression", "RemoveExpression", "SetExpression", "ResetExpression")
    assert calls(model, *names) == [
        ("ResetExpression",),
        ("AddExpression", "Smile"),
        ("AddExpression", "Wink"),
    ]
    model.reset_mock()
    engine.command("expression", ["Wink", "Blush"])
    assert calls(model, *names) == [
        ("RemoveExpression", "Smile"),
        ("ResetExpression",),
        ("AddExpression", "Blush"),
    ]
    engine.command("expression", "Smile", 0.5)
    assert engine.draw(0)["expression"] == ["Wink", "Blush"]
    model.reset_mock()
    engine.command("expression", "Smile")
    assert calls(model, *names) == [
        ("RemoveExpression", "Wink"),
        ("RemoveExpression", "Blush"),
        ("SetExpression", "Smile", -1.0),
    ]
    with pytest.raises(ValueError, match="Unknown expression"):
        engine.command("expression", ["Smile", "Nope"])
    assert engine.draw(0)["expression"] == "Smile"


def test_part_and_layer_colors_compose_in_call_order(rig):
    make, model, _ = rig
    engine = make()
    engine.command("color", "part", "Arm", [1, 0, 0])
    assert calls(model, "SetPartMultiplyColor") == [("SetPartMultiplyColor", 1, 1, 0, 0, 1.0)]
    model.reset_mock()
    # Without a Core the parent is unknown, so every Part is enabled in white first.
    engine.command("color", "layer", "torso", [0, 1, 0])
    assert calls(model, "SetPartMultiplyColor", "SetDrawableMultiplyColor") == [
        ("SetPartMultiplyColor", 1, 1.0, 1.0, 1.0, 1.0),
        ("SetPartMultiplyColor", 0, 1.0, 1.0, 1.0, 1.0),
        ("SetPartMultiplyColor", 1, 1, 0, 0, 1.0),
        ("SetDrawableMultiplyColor", 1, 0, 1, 0, 1.0),
    ]
    engine.command("color", "part", "Arm", None)
    model.reset_mock()
    engine.command("color", "layer", "torso", None)
    assert calls(model, "SetDrawableMultiplyColor") == [
        ("SetDrawableMultiplyColor", 1, 1.0, 1.0, 1.0, 1.0)
    ]
    assert {c[1:] for c in calls(model, "SetPartMultiplyColor")} == {
        (0, 1.0, 1.0, 1.0, 1.0),
        (1, 1.0, 1.0, 1.0, 1.0),
    }
    for kind in ("part", "layer"):
        with pytest.raises(ValueError, match="Unknown"):
            engine.command("color", kind, "Missing", [1, 1, 1])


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
    engine.command("view", 2, 0.25, 0.5)
    model.SetOffset.assert_called_with(-0.25, 0.5)
    engine.command("drag", 10, 20)
    model.Drag.assert_called_with(54, 20)
    assert engine.command("hit", 10, 20)["x"] == 10
    model.HitDrawable.assert_called_with(54, 20, False)
    engine.command("mirror", False)
    model.SetOffset.assert_called_with(0.25, 0.5)
    model.GetParamValueByIndex.side_effect = [0.1, 0.2, 0.3]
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
    sent = view._take_commands()
    assert ("random", True, True, 1) in sent and ("motion", "Tap", 1, False, 2) in sent
    assert ("color", "part", "Arm", None) in sent and ("seek", 2.0) in sent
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
        lambda: view.set_color("red"),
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
        if timed and s.info["version"] == 3:
            group, index = timed[0].motion
            await s.frame(0, ("motion", group, index, False))
            middle = await s.frame(0, ("seek", timed[0].duration / 2))
            assert middle.state["time"] == pytest.approx(timed[0].duration / 2)
            start = await s.frame(0, ("seek", 0))
            assert start.state["time"] == 0 and start.pixels != middle.pixels
            again = await s.frame(0, ("seek", timed[0].duration / 2))
            # Physics keeps a trace of its earlier momentum, invisible but not bit-identical.
            a, b = (np.frombuffer(f.pixels, np.uint8).astype(int) for f in (again, middle))
            assert abs(a - b).mean() < 0.05 < abs(a - np.frombuffer(start.pixels, np.uint8)).mean()
