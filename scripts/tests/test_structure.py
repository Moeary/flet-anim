"""Inventory contracts for raw JSON, isolated SDK readers and live model sessions."""

import json
import multiprocessing as mp
import os
import subprocess
import sys
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

import flet_anim as anim
from examples.make_sample import generate
from flet_anim.live2d.inspection import labels
from flet_anim.spine.runtime import PINS


def _write(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False), "utf-8-sig")
    return path


def _cli(*args):
    return subprocess.run(
        [sys.executable, "-m", "flet_anim", "inspect", *args],
        capture_output=True,
        timeout=55,
    )


def test_setup_inventory_without_atlas_or_runtime(tmp_path, monkeypatch):
    monkeypatch.setenv("FLET_SPINE_HOME", str(tmp_path / "empty"))
    path = tmp_path / "水母.json"
    path.write_bytes(anim.sample().read_bytes())
    before = {p.pid for p in mp.active_children()}
    model = anim.inspect_model(path)
    assert before == {p.pid for p in mp.active_children()}
    assert model.kind == "spine" and model.version.startswith("4.2")
    assert len(model.layers) == 18 and len(model.bones) == 19
    assert model.bone("body").parent == "root"
    assert model.bone("body").y == 65 and model.bone("root").parent is None
    assert [b.name for b in model.list_bones(root="arm0")] == ["arm0", "arm0b", "arm0c"]
    assert len(model.list_layers(bone="arm0", recursive=False)) == 1
    assert [s.id for s in model.list_layers("ARM0", top_first=True)] == [
        "slot-arm0c",
        "slot-arm0b",
        "slot-arm0",
    ]
    assert len(model.list_layers("peach_bell")) == 1
    assert model.layer("slot-body").attachment == "bell"
    assert model.attachments_for("slot-body", skin="peach")[0].path == "peach_bell"
    assert [r.id for r in model.tree("slot-arm0c")] == [
        "root",
        "body",
        "arm0",
        "arm0b",
        "arm0c",
        "slot-arm0c",
    ]
    assert anim.ModelStructure.from_dict(json.loads(json.dumps(model.to_dict()))) == model
    with pytest.raises(FrozenInstanceError):
        model.layers[0].order = 123
    with pytest.raises(KeyError):
        model.list_layers(bone="missing")
    with pytest.raises(KeyError):
        model.attachments_for("slot-body", skin="missing")
    with pytest.raises(ValueError, match="does not match"):
        anim.inspect_model(path, family="3.8")


def test_legacy_skin_map_and_wrapper_preserve_ids(tmp_path):
    path = _write(
        tmp_path / "骨架.json",
        {
            "skeleton": {"spine": "3.8.99"},
            "bones": [{"name": "根"}, {"name": "Arm", "parent": "根", "length": 33, "scaleX": -2}],
            "slots": [{"name": "Arm", "bone": "Arm", "attachment": "手", "blend": "additive"}],
            "skins": {"default": {"Arm": {"手": {"name": "掌"}}}},
        },
    )
    wrapper = _write(
        tmp_path / "wrap.json", {"skeleton": path.name, "atlases": [{"atlas": "unused.atlas"}]}
    )
    model = anim.inspect_model(wrapper)
    assert model.bone("Arm").scale_x == -2
    assert model.layer("Arm").blend == "additive"
    assert model.attachments_for("Arm")[0].path == "掌"
    assert [r.kind for r in model.tree()] == ["bone", "bone", "slot"]


@pytest.mark.parametrize(
    "doc",
    [
        {"bones": [{"name": "loop", "parent": "loop"}]},
        {"bones": [{"name": "b"}, {"name": "b"}]},
        {"bones": [{"name": "b", "x": float("nan")}]},
        {"bones": [{"name": "root"}], "slots": [{"name": "bad", "bone": "missing"}]},
    ],
)
def test_spine_rejects_invalid_structure(tmp_path, doc):
    with pytest.raises(ValueError):
        anim.inspect_model(_write(tmp_path / "broken.json", doc))


def test_live2d_display_information_and_annotations(tmp_path):
    data = {
        "Version": 3,
        "Parts": [{"Id": "PartBody", "Name": "身体"}],
        "Parameters": [{"Id": "Open", "Name": "开合", "GroupId": "Mouth"}],
        "ParameterGroups": [{"Id": "Mouth", "Name": "口部"}],
    }
    path = _write(tmp_path / "actor.cdi3.json", data)
    model = anim.inspect_model(path)
    assert model.parameters[0].name == "开合" and model.parameters[0].group == "口部"
    assert model.list_parts("身体")[0].id == "PartBody"
    assert not model.bones and not model.layers
    _write(
        tmp_path / "actor.user3.json",
        {"UserData": [{"Target": "ArtMesh", "Id": "Mesh01", "Value": "左眼"}]},
    )
    raw = anim.ModelStructure(
        "live2d",
        "3",
        "display-info",
        (anim.Layer("Mesh01", "Mesh01", 0, "artmesh"),),
        parts=(anim.Part("PartBody", "PartBody", 0),),
    )
    inventory = labels(
        raw, tmp_path / "actor.model3.json", {"FileReferences": {"UserData": "actor.user3.json"}}
    )
    assert inventory.layer("Mesh01").name == "左眼"
    assert inventory.list_layers("左眼")[0].id == "Mesh01"
    assert inventory.parts[0].name == "身体"
    assert labels(raw, tmp_path / "actor.moc3", {}).part("PartBody").name == "身体"
    with pytest.raises(ValueError, match="display info"):
        inventory.list_layers(part="PartBody")
    with pytest.raises(ValueError, match="order"):
        inventory.list_layers(top_first=True)


def test_cli_tree_ids_and_filtered_json():
    raw = _cli("--tree", "--search", "slot-arm0c")
    assert raw.returncode == 0, raw.stderr
    assert raw.stdout.decode().splitlines()[0] == "bone  root"
    assert b"slot-arm0c" in raw.stdout and b"slot-arm1" not in raw.stdout
    result = _cli("--bones", "--layers", "--attachments", "--bone", "arm0")
    data = json.loads(result.stdout)
    assert len(data["layers"]) == len(data["bones"]) == 3
    assert len(data["attachments"]) == 6
    invalid = _cli("--layers", "--bone", "missing")
    assert invalid.returncode == 1 and b"missing" in invalid.stderr and not invalid.stdout


def test_picker_search_and_copy_without_touching_system_clipboard():
    model = anim.inspect_model(anim.sample())
    panel = anim.ModelInspector(model, page_size=5)
    assert len(panel.rows) == 37 and len(panel._rows.controls) == 5
    panel.set_mode("groups")
    assert len(panel.rows) == 19
    panel.select_bone("arm1b")
    assert panel.selection.id == "arm1b"
    panel.set_mode("layers")
    assert len(panel.rows) == 18 and panel.rows[0].id == "slot-body"
    panel.search("arm0")
    assert len(panel.rows) == 3
    panel.select_layer("slot-arm4c")
    assert panel.selection.id == "slot-arm4c" and len(panel.rows) == 18
    panel.bind(None)
    assert not panel.rows and panel.selection is None
    with pytest.raises(ValueError, match="Bind"):
        panel.select_layer("unknown")


async def test_inspector_copy_id_and_real_callback_shape(monkeypatch):
    panel = anim.ModelInspector(anim.inspect_model(anim.sample()))
    copied = []
    import flet as ft

    async def fake_set(self, value):
        copied.append(value)

    monkeypatch.setattr(ft.Clipboard, "set", fake_set)
    panel.select_layer("slot-body")
    await panel._copy_id(None)
    assert copied == ["slot-body"]


@pytest.mark.parametrize("family", list(PINS))
async def test_spine_setup_binary_api_pose_and_overlays(family, tmp_path, assert_same_pose):
    if not anim.available("spine", family=family):
        pytest.skip(f"Needs {family}")
    path = generate(tmp_path, family)
    data = json.loads(path.read_text(encoding="utf8"))
    data["bones"][1]["length"] = 52
    path.write_text(json.dumps(data), encoding="utf8")
    parsed = anim.inspect_model(path)
    player = anim.Spine(path, width=304, height=264)
    with pytest.raises(anim.RenderError, match="on_ready"):
        _ = player.structure
    assert player.list_layers() == parsed.layers
    assert player.list_bones() == parsed.bones
    async with player.session() as s:
        assert s.structure.bones == parsed.bones and s.structure.layers == parsed.layers
        assert set(s.structure.attachments) == set(parsed.attachments)
        assert s.info["bones"] == [b.name for b in parsed.bones]
        with pytest.raises(anim.RenderError, match="frame"):
            await s.get_pose()
        frame = await s.frame(0.25)
        pose = await s.get_pose()
        assert pose.time == frame.state["time"] and len(pose.bones) == 19
        assert pose == await s.get_pose()
        assert pose.bone("body").end != pose.bone("body").start
        assert pose.layers[-1].id == "slot-body"
        mesh = await s.get_mesh("slot-body")
        assert len(mesh.triangles) == 2 and mesh.bounds == pose.layer("slot-body").bounds
        assert pose.layer("slot-body").attachment == "bell"
        with pytest.raises(ValueError, match="Unknown slot"):
            await s.get_mesh("bogus")
        assert (await s.get_pose()).time == pose.time
        # Compare two paused draws. Apple Software Renderer can round the
        # first, time-advancing raster differently from a zero-delta redraw.
        paused = await s.frame(0)
        assert paused.state["time"] == frame.state["time"]
        assert await s.get_pose() == pose
        assert await s.get_mesh("slot-body") == mesh
        marked = await s.frame(0, ("bones", True, "body"), ("highlight", "slot-body"))
        assert marked.pixels != paused.pixels
        cleared = await s.frame(0, ("bones", False, None), ("highlight", None))
        assert await s.get_pose() == pose
        assert await s.get_mesh("slot-body") == mesh
        assert_same_pose(cleared, paused)
        hidden = await s.frame(
            0, ("slot", "slot-arm0", False), ("bone_visible", "arm0", False, True)
        )
        assert len(hidden.state["hidden_slots"]) == 3
        assert not (await s.get_mesh("slot-arm0c")).vertices
        assert not (await s.get_pose()).layer("slot-arm0c").visible
        after = await s.frame(0, ("bone_visible", "arm0", True, True))
        assert after.state["hidden_slots"] == ["slot-arm0"]
        restored = await s.frame(0, ("reset_visibility",))
        assert await s.get_pose() == pose
        assert await s.get_mesh("slot-body") == mesh
        assert_same_pose(restored, paused)
        invalid = await s.frame(0, ("bones", True, "bogus"))
        assert invalid.events[0][0] == "error"
        await s.frame(0.3)
        assert (await s.get_pose()).bone("body").start != pose.bone("body").start
    with pytest.raises(anim.RenderError):
        await s.get_pose()


def test_real_spine_wrapper_inventory():
    src = os.getenv("SPINE_MODEL")
    if not src or not anim.available("spine"):
        pytest.skip("Requires an authorized external Spine skeleton")
    model = anim.inspect_model(src, atlas=os.getenv("SPINE_ATLAS"))
    assert model.bones and model.layers
    assert all(model.bone(layer.bone) for layer in model.layers)
    assert all(model.layer(a.slot) for a in model.attachments)
    assert not [p for p in mp.active_children() if p.name == "FletAnim-inventory"]


async def test_live2d_inventory_and_projected_vertices():
    src = os.getenv("LIVE2D_MODEL")
    if not src or not anim.available("live2d"):
        pytest.skip("Requires an authorized external Live2D model")
    setup = anim.inspect_model(src)
    async with anim.Live2D(
        src, width=320, height=368, auto_blink=False, auto_breath=False
    ).session() as s:
        assert setup == s.structure
        base = await s.frame()
        pose = await s.get_pose()
        assert len(pose.layers) == len(setup.layers) and not pose.bones
        layer = max(setup.layers, key=lambda x: x.vertices or 0)
        mesh = await s.get_mesh(layer.id)
        assert mesh.bounds == pose.layer(layer.id).bounds
        assert len(mesh.vertices) == layer.vertices and len(mesh.triangles) == layer.triangles
        with pytest.raises(ValueError, match="Unknown ArtMesh"):
            await s.get_mesh("does-not-exist")
        assert (await s.get_pose()).time == pose.time
        result = await s.frame(0, ("highlight", layer.id))
        assert result.state["highlight"] == layer.id and not result.events
        restored = await s.frame(0, ("highlight", None))
        assert restored.state["highlight"] is None
        assert (await s.get_pose()).time == base.state["time"]


def test_optional_cubism_core_relationships():
    core, src = os.getenv("FLET_ANIM_TEST_CORE"), os.getenv("FLET_ANIM_TEST_LARGE")
    if not core or not src:
        pytest.skip("Requires an authorized Core and external V3 model with part links")
    model = anim.inspect_model(src, core=core)
    assert model.source == "cubism-core"
    assert (
        model.layers and model.parts and len(model.tree()) == len(model.layers) + len(model.parts)
    )
    assert all(mesh.part is None or model.part(mesh.part) for mesh in model.layers)
    assert all(model.layer(mask) for layer in model.layers for mask in layer.masks or ())
    assert model.list_layers(top_first=True)[0].order == max(layer.order for layer in model.layers)
    owner = next(lay.part for lay in model.layers if lay.part)
    assert model.list_layers(part=owner)
    assert not model.bones


async def test_draw_order_and_attachment_are_current(tmp_path):
    if not anim.available("spine", family="4.2"):
        pytest.skip("Requires Spine 4.2")
    path = generate(tmp_path)
    data = json.loads(path.read_text("utf8"))
    data["animations"]["test-order"] = {
        "drawOrder": [{"time": 0, "offsets": [{"slot": "slot-body", "offset": -1}]}],
        "slots": {"slot-arm0": {"attachment": [{"time": 0, "name": None}]}},
    }
    path.write_text(json.dumps(data), encoding="utf8")
    async with anim.Spine(path, width=184, height=230, pixel_ratio=2).session() as session:
        await session.frame(0, ("animation", "test-order", True))
        pose = await session.get_pose()
        assert (pose.width, pose.height) == (368, 460)
        assert session.structure.layers[-1].id == "slot-body"
        assert pose.layers[-2].id == "slot-body" and pose.layers[-2].order == 16
        assert pose.layer("slot-arm0").attachment is None
        assert session.structure.layer("slot-arm0").attachment == "link"
        assert not pose.layer("slot-arm0").visible
        await session.frame(0, ("view", 1, 0.25, 0.5))
        moved = await session.get_pose()
        x, y = pose.bone("body").start
        assert moved.bone("body").start == pytest.approx((x + 46, y - 115))


def test_queries_and_visibility_coalesce_without_reordering_reset():
    actor = anim.Spine(anim.sample())
    actor.show_bones()
    actor.show_bones(selected="body")
    actor.highlight_layer("slot-body")
    actor.set_bone_visible("root", False)
    actor.set_slot_visible("slot-body", False)
    actor.reset_visibility()
    actor.set_bone_visible("arm0", False, recursive=False)
    assert actor._take_commands() == [
        ("bones", True, "body"),
        ("highlight", "slot-body"),
        ("bone_visible", "root", False, True),
        ("slot", "slot-body", False),
        ("reset_visibility",),
        ("bone_visible", "arm0", False, False),
    ]
    live = anim.Live2D("actor.model3.json")
    live.set_part_opacity("PartFace", 0.4)
    live.set_part_visible("PartFace", False)
    live.reset_visibility()
    assert live._take_commands() == [
        ("part", "PartFace", 0.4),
        ("part_visible", "PartFace", False),
        ("reset_visibility",),
    ]


async def test_real_part_hides_do_not_erase_opacity():
    src, core = os.getenv("FLET_ANIM_TEST_LARGE"), os.getenv("FLET_ANIM_TEST_CORE")
    if not src or not core or not anim.available("live2d"):
        pytest.skip("Needs a trusted Core and a model with visible parts")
    view = anim.Live2D(src, width=400, height=440, auto_blink=False, auto_breath=False, core=core)
    async with view.session() as s:
        base = await s.frame()
        groups = sorted(
            (len(s.structure.list_layers(part=part.id)), part.id)
            for part in s.structure.parts
            if part.opacity and part.opacity > 0
        )
        assert groups
        for _, name in reversed(groups):
            off = await s.frame(0, ("part_visible", name, False))
            restored = await s.frame(0, ("reset_visibility",))
            if off.pixels != base.pixels:
                assert restored.pixels == base.pixels
                partial = await s.frame(0, ("part", name, 0.45))
                hidden = await s.frame(0, ("part_visible", name, False))
                visible = await s.frame(0, ("part_visible", name, True))
                assert visible.pixels == partial.pixels != hidden.pixels
                break
        else:
            pytest.fail("Expected at least one visibly animated part")


@pytest.mark.parametrize("family", list(PINS))
def test_detached_native_loader_matches_setup_metadata(tmp_path, family):
    from flet_anim.spine._native import inspect_source

    if not anim.available("spine", family=family):
        pytest.skip(f"Needs {family}")
    path = generate(tmp_path, family)
    static = anim.inspect_model(path)
    native = inspect_source(path.read_bytes(), family, binary=False)
    assert native.bones == static.bones
    assert native.layers == static.layers
    assert set(native.attachments) == set(static.attachments)


def test_standalone_skel_does_not_require_atlas(tmp_path):
    from flet_anim.spine.source import resolve_source

    src = os.getenv("SPINE_MODEL")
    if not src or not anim.available("spine"):
        pytest.skip("Requires a binary Spine fixture")
    source = resolve_source(src, os.getenv("SPINE_ATLAS"))
    if not source.binary:
        pytest.skip("The provided model uses JSON")
    bare = tmp_path / "standalone.skel"
    bare.write_bytes(source.skeleton)
    actual = anim.inspect_model(bare)
    assert list(tmp_path.iterdir()) == [bare]
    with pytest.raises(ValueError, match="does not match"):
        anim.inspect_model(bare, family="4.2" if source.version != "4.2" else "3.8")
    full = anim.inspect_model(src, atlas=os.getenv("SPINE_ATLAS"))
    assert actual == full
    assert actual.bones and actual.layers and actual.attachments
    assert anim.inspect_model(src, atlas=None) == actual


def test_raw_moc3_and_missing_textures_are_inspectable(tmp_path):
    source = os.getenv("LIVE2D_MODEL")
    if not source or not anim.available("live2d"):
        pytest.skip("Needs a local V3 model")
    src = Path(source)
    config = json.loads(src.read_text("utf-8-sig"))
    relative = config.get("FileReferences", {}).get("Moc")
    if not relative or not relative.lower().endswith(".moc3"):
        pytest.skip("V3-only single-file inspection")
    moc = tmp_path / "模型 独立.moc3"
    moc.write_bytes((src.parent / relative).read_bytes())
    alone = anim.inspect_model(moc)
    assert alone.layers and list(tmp_path.iterdir()) == [moc]
    settings = _write(
        tmp_path / "裸模型.model3.json",
        {
            "Version": 3,
            "FileReferences": {"Moc": moc.name, "Textures": ["unavailable.png"]},
        },
    )
    assert anim.inspect_model(settings) == alone
    from flet_anim.live2d.resources import validate_source

    with pytest.raises(FileNotFoundError, match="unavailable.png"):
        validate_source(str(settings))


def test_invalid_moc_is_rejected_without_calling_sdk(tmp_path):
    source = tmp_path / "invalid.moc3"
    source.write_bytes(b"not a model")
    with pytest.raises(anim.RenderError, match="MOC3 header"):
        anim.inspect_model(source)


async def test_cancelled_pose_read_does_not_close_playback(monkeypatch):
    import asyncio

    if not anim.available("spine", family="4.2"):
        pytest.skip("Requires Spine 4.2")
    async with anim.Spine(anim.sample(), width=120, height=120).session() as s:
        await s.frame(0.1)
        initial_pid = s.pid
        sent, resume = asyncio.Event(), asyncio.Event()
        exchange = s._request

        async def delayed(payload):
            if payload and "query" in json.loads(payload):
                sent.set()
                await resume.wait()
            return await exchange(payload)

        monkeypatch.setattr(s, "_request", delayed)
        reader = asyncio.create_task(s.get_pose())
        await asyncio.wait_for(sent.wait(), 2)
        reader.cancel()
        with pytest.raises(asyncio.CancelledError):
            await reader
        drawing = asyncio.create_task(s.frame(0.2))
        await asyncio.sleep(0)
        assert not drawing.done()
        resume.set()
        result = await asyncio.wait_for(drawing, 5)
        assert result.state["time"] == pytest.approx(0.3)
        assert s.pid == initial_pid and s._query_task is None
        assert (await s.get_pose()).time == result.state["time"]
