"""The same numeric selection works before mount, in a view and in a session."""

import json
import os
import subprocess
import sys

import pytest

import flet_anim as anim


def write(path, doc):
    path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8-sig")
    return path


def live(tmp_path):
    return write(
        tmp_path / "模型.model3.json",
        {
            "FileReferences": {
                "Moc": "missing.moc3",
                "Textures": ["missing.png"],
                "Motions": {
                    "招手": [
                        {"File": "a.motion3.json", "Name": "相同"},
                        {"File": "b.motion3.json", "Name": "相同"},
                    ],
                    "": [{"File": "preview/sub/idle.motion3.json"}],
                    "a[4]": [{"File": "a.motion3.json"}],
                    "Empty": [],
                },
                "Expressions": [{"Name": "Smile", "File": "Missing.exp3.json"}],
            }
        },
    )


def cli(*args):
    return subprocess.run(
        [sys.executable, "-m", "flet_anim", "actions", *args], capture_output=True, timeout=60
    )


def test_live_pairs_and_keys_without_opening_any_references(tmp_path, monkeypatch):
    path = live(tmp_path)
    from flet_anim import inspection

    def no_worker(*args, **kwargs):
        raise AssertionError("Native worker requested")

    monkeypatch.setattr(inspection, "_scan_native", no_worker)
    table = anim.list_actions(path)
    assert table.kind == "live2d"
    assert table.pairs() == ((0, ("招手", 0)), (1, ("招手", 1)), (2, ("", 0)), (3, ("a[4]", 0)))
    assert table.as_dict() == {"招手[0]": 0, "招手[1]": 1, "[0]": 2, "a[4][0]": 3}
    assert table[1] is table["招手[1]"] is table[("招手", 1)]
    assert table[1].group == "招手" and table[1].group_index == 1
    assert table[2].label == "[0] · idle" and table[3].label.endswith(" · a")
    assert table[:2] == (table[0], table[1])
    assert len({a.label for a in table}) == len(table)
    assert table.resolve(table[2]) == table[2]
    assert table[1].command(loop=False) == ("motion", "招手", 1, False)
    lookup = table.as_dict()
    lookup.clear()
    assert len(table) == 4
    assert json.loads(json.dumps(table.to_list()))[1]["motion"] == ["招手", 1]
    model = anim.Model.load(path)
    assert not model.validate().ok and model.actions.to_list() == table.to_list()
    assert model.actions is anim.list_actions(model)
    assert anim.list_actions(anim.find_models(tmp_path)[0]).pairs() == table.pairs()
    assert model.expressions == ("Smile",)
    assert model.player(action=1).session().options["motion"] == ("招手", 1)
    assert anim.Live2D(path, action=table[3]).session().options["motion"] == ("a[4]", 0)
    actor = anim.Player(path, action=table[2].key)
    assert actor.session().options["motion"] == ("", 0)
    assert actor.clone(action=1).session().options["motion"] == ("招手", 1)
    assert actor.actions is actor.actions and actor.actions.pairs() == table.pairs()
    actor.play_action(1)
    actor.play_action(table[0], once=True)
    actor.play_action(("", 0), loop=False)
    assert actor._take_commands() == [
        ("motion", "招手", 1, True),
        ("one_shot", "招手", 0, None),
        ("motion", "", 0, False),
    ]
    actor.behavior.idle(0).on_tap("*", motion=table[1])
    assert actor.behavior.idle_motion == ("招手", 0)
    assert actor.behavior.taps[0].motion == ("招手", 1)
    actor.on_tap("Head", motion=table[1].key)
    assert actor.behavior.taps[1].motion == ("招手", 1)


def test_live_legacy_and_empty_catalog(tmp_path):
    path = write(
        tmp_path / "model.json",
        {"model": "x.moc", "textures": ["x.png"], "motions": {"turn": [{"file": "left.mtn"}]}},
    )
    with pytest.raises(ValueError, match="Cubism 2"):
        anim.list_actions(path)
    quiet = write(
        tmp_path / "quiet.model3.json", {"FileReferences": {"Moc": "a.moc3", "Textures": ["x.png"]}}
    )
    empty = anim.list_actions(quiet)
    assert not empty and not empty.as_dict() and not empty.pairs()
    with pytest.raises(IndexError, match="no actions"):
        anim.Live2D(quiet, action=0)
    with pytest.raises(ValueError):
        anim.list_actions(quiet, family="4.2")
    with pytest.raises(ValueError):
        refs = {"Moc": "a.moc3", "Motions": {"x": 4}}
        anim.list_actions(write(tmp_path / "bad.json", {"FileReferences": refs}))


def test_spine_catalog_is_ordered_without_atlas_and_bound_to_native_values(tmp_path):
    doc = {
        "skeleton": {"spine": "4.2.40"},
        "bones": [{"name": "root"}],
        "animations": {"1": {}, "招手": {}, "run": {}},
    }
    path = write(tmp_path / "rig.json", doc)
    wrapper = write(
        tmp_path / "wrap.json", {"skeleton": path.name, "atlases": [{"atlas": "absent.atlas"}]}
    )
    model = anim.Model.load(wrapper)
    table = anim.list_actions(wrapper)
    assert table.pairs() == ((0, "1"), (1, "招手"), (2, "run"))
    assert table.as_dict() == {"1": 0, "招手": 1, "run": 2}
    assert table["1"].index == 0 and table[1].motion == "招手" and table[0].group is None
    assert table[1].command() == ("animation", "招手", True)
    assert table.pairs() == model.actions.pairs() and not model.validate().valid
    actor = model.player(action=0)
    assert actor.session().options["animation"] == "1"
    assert actor.clone(action=table[2]).session().options["animation"] == "run"
    actor.play_action(table[1].key)
    actor.play_action(2, once=True)
    assert actor._take_commands() == [("animation", "招手", True), ("one_shot", "run", None, 0.12)]
    actor.on_tap("body", motion=table[1])
    actor.behavior.idle(2)
    assert actor.behavior.idle_motion == "run"
    doc["animations"] = {"run": {}, "1": {}}
    write(path, doc)
    assert table[2].index == 2
    actor.reload()
    assert actor.actions.resolve(table[2]).index == 0
    with pytest.raises(KeyError):
        actor.play_action(table[1])
    assert model.refresh().actions.as_dict() == {"run": 0, "1": 1}


@pytest.mark.parametrize("kind", ["live2d", "spine"])
def test_players_reuse_one_inventory_until_reload(tmp_path, monkeypatch, kind):
    from flet_anim.core import model as core

    path = (
        live(tmp_path)
        if kind == "live2d"
        else write(
            tmp_path / "rig.json",
            {
                "skeleton": {"spine": "4.2.40"},
                "bones": [{"name": "root"}],
                "animations": {"first": {}, "second": {}},
            },
        )
    )
    calls = []
    read = core._file_actions

    def counted(*args, **kwargs):
        calls.append(1)
        return read(*args, **kwargs)

    monkeypatch.setattr(core, "_file_actions", counted)
    direct = anim.Player(path, action=0)
    original = direct.actions
    direct.behavior.idle(0)
    assert direct.actions is original and len(calls) == 1
    snapshot = anim.Model.load(path)
    one = snapshot.player(action=1)
    two = snapshot.player()
    one.on_tap("*", motion=snapshot.actions[0])
    assert one.actions is two.actions is snapshot.actions
    assert len(calls) == 1
    doc = json.loads(path.read_text(encoding="utf-8-sig"))
    if kind == "live2d":
        doc["FileReferences"]["Motions"] = {"new": [{"File": "new.motion3.json"}]}
    else:
        doc["animations"] = {"new": {}}
    write(path, doc)
    assert len(snapshot.actions) >= 2 and len(two.actions) >= 2
    one.reload()
    assert len(one.actions) == 1 and len(calls) == 2
    assert one.actions[0].key == ("new[0]" if kind == "live2d" else "new")
    assert two.actions is snapshot.actions and len(two.actions) >= 2
    assert snapshot.refresh().actions.pairs() == one.actions.pairs()


def test_invalid_references_do_not_enqueue_commands(tmp_path):
    actor = anim.Spine(anim.sample())
    table = actor.actions
    for value in (-1, len(table)):
        with pytest.raises(IndexError):
            actor.play_action(value)
    for ref in (True, 0.0, ("g", True), ("g", -1), ["g", 0]):
        with pytest.raises(TypeError):
            actor.play_action(ref)
    with pytest.raises(KeyError):
        actor.play_action("missing")
    with pytest.raises(ValueError):
        actor.play_action(anim.list_actions(live(tmp_path))[0])
    with pytest.raises(ValueError):
        anim.list_actions(anim.sample("gif"))
    with pytest.raises(TypeError):
        anim.Spine(anim.sample(), animation="idle", action=0)
    with pytest.raises(TypeError):
        anim.Live2D("a", motion=("m", 0), action=0)
    with pytest.raises(ValueError):
        anim.Player(anim.sample("gif"), action=0)
    assert actor._take_commands() == []


def test_cli_actions_formats(tmp_path):
    path = live(tmp_path)
    for fmt in ("list", "pairs", "dict"):
        result = cli(path, "--format", fmt)
        assert result.returncode == 0, result.stderr
        value = json.loads(result.stdout)
        if fmt == "list":
            assert value[2]["key"] == "[0]"
        if fmt == "pairs":
            assert value[1] == [1, ["招手", 1]]
        if fmt == "dict":
            assert value["招手[1]"] == 1
    failure = cli(tmp_path / "broken.skel")
    assert failure.returncode == 1 and not failure.stdout and b"Traceback" not in failure.stderr


@pytest.mark.parametrize("key", ["spine", "LIVE2D_MODEL", "SPINE_MODEL", "FLET_ANIM_TEST_LARGE"])
async def test_catalog_matches_actual_playback(key):
    if key == "spine":
        path = anim.sample()
    else:
        if not os.getenv(key):
            pytest.skip(f"Needs {key}")
        path = os.environ[key]
    model = anim.Model.load(path)
    if not anim.available(model.kind, family=model.family):
        pytest.skip("Optional model renderer")
    table = anim.list_actions(path)
    assert table and table.pairs() == model.actions.pairs()
    actor = model.player(width=120, height=120, action=table[0], loop=True)
    assert actor.actions is model.actions is model.player().actions
    async with actor.session() as session:
        assert session.actions.pairs() == table.pairs()
        assert anim.list_actions(session).as_dict() == table.as_dict()
        if model.kind == "spine":
            assert all(t.duration is not None for t in session.actions)
        for ref in table:
            frame = await session.frame(0.05, ref.command())
            assert not [ev for ev in frame.events if ev[0] == "error"]
            if model.kind == "live2d":
                assert tuple(frame.state["motion"]) == ref.motion
            else:
                assert frame.state["animation"] == ref.motion


def test_action_search_preserves_source_indices(tmp_path):
    path = live(tmp_path)
    table = anim.list_actions(path)
    assert table.search("  ") == tuple(table)
    assert table.search("相同 招手") == table[:2]
    assert table.search(" IdLe ") == (table[2],)
    assert table[2].matches("待机 idle", alias="待机")
    assert table.search("#3") == (table[3],)
    assert table.pairs(query="2") == ((2, ("", 0)),)
    assert table.as_dict(query="a[4]") == {"a[4][0]": 3}
    assert table.to_list(query="#2") == [table.to_list()[2]]
    assert not table.search("#99")
    for fmt, expected in (
        ("list", table.to_list()[2:3]),
        ("pairs", [[2, ["", 0]]]),
        ("dict", {"[0]": 2}),
    ):
        result = cli(path, "--format", fmt, "--search", "#2")
        assert result.returncode == 0, result.stderr
        assert json.loads(result.stdout) == expected
