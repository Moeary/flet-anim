"""Integration tests. Use pixi run native to enable all four Spine families."""

import asyncio
import os
from pathlib import Path

import pytest

from examples.make_sample import generate
from flet_anim import Live2D, Spine, available
from flet_anim.core import RenderError
from flet_anim.spine.runtime import PINS


def require(family):
    if not available("spine", family=family):
        if os.environ.get("REQUIRE_SPINE"):
            pytest.fail(f"Missing runtime {family}")
        pytest.skip(f"Build the {family} Spine runtime to enable this test")


@pytest.mark.parametrize("family", list(PINS))
async def test_render_animation_skin_seek_and_hit(tmp_path, family, assert_same_pose):
    require(family)
    view = Spine(generate(tmp_path / "样例", family), width=384, height=384, fit=0.74)
    session = view.session()
    async with session as s:
        assert s.pid and set(s.info["skins"]) == {"default", "peach"}
        assert s.info["version"] == family
        assert "idle" in s.info["animations"]
        first = await s.frame(0)
        assert first.image().getbbox() and first.image().getpixel((0, 0))[3] == 0
        assert first.state["vertices"] == 108
        changed = await s.frame(0.4)
        assert changed.pixels != first.pixels
        reset = await s.frame(0, ("seek", 0))
        assert reset.state["time"] == 0
        assert_same_pose(reset, first)
        hidden = await s.frame(0, ("hit", 192, 120), ("slot", "slot-body", False))
        assert hidden.state["vertices"] == 102
        assert hidden.events[0][1]["slot"] == "slot-body"
        restored = await s.frame(0, ("hit", 192, 120), ("slot", "slot-body", True))
        assert restored.events[0][1]["slot"] is None
        assert_same_pose(restored, first)
        pink = await s.frame(0, ("skin", "peach"))
        assert pink.pixels != first.pixels
        assert pink.image().getpixel((192, 100))[0] > first.image().getpixel((192, 100))[0]
        end = await s.frame(2, ("animation", "wave", False))
        assert end.state["animation"] == "wave"
        assert end.state["time"] == pytest.approx(1.6)
        a, b = await asyncio.gather(s.frame(0, ("skin", "bad")), s.frame(0, ("seek", 0.25)))
        assert a.events == [["error", "Unknown skin: bad. Available: default, peach"]]
        assert b.state["time"] == pytest.approx(0.25)
    assert session.pid is None
    with pytest.raises(RuntimeError, match="new session"):
        async with session:
            pass


async def test_failed_renderer_is_closed(tmp_path):
    session = Live2D(tmp_path / "missing.model3.json").session()
    expected = (
        "missing.model3.json" if available("live2d") else "flet-anim\\[live2d\\]|build-live2d"
    )
    with pytest.raises(RenderError, match=expected):
        async with session:
            pass
    assert not session.pid


async def test_independent_instances_and_native_failure(tmp_path):
    require("4.2")
    path = generate(tmp_path)
    async with Spine(path).session() as a, Spine(path).session() as b:
        assert a.pid != b.pid
        await asyncio.gather(a.frame(0), b.frame(0))
        # Only terminate the dedicated worker we just created for this test.
        a._process.kill()
        await asyncio.to_thread(a._process.join, 3)
        with pytest.raises(RenderError):
            await a.frame(0)
        assert (await b.frame(0)).image().getbbox()


async def test_user_live2d_model():
    if not available("live2d"):
        pytest.skip("Live2D extra not installed")
    src = os.getenv("LIVE2D_MODEL")
    if not src:
        pytest.skip("Set LIVE2D_MODEL to an authorized model JSON")
    assert Path(src).is_file()
    async with Live2D(src, width=384, height=448).session() as s:
        assert s.info["version"] in (2, 3)
        frame = await s.frame(0)
        assert frame.image().getbbox() is not None
        next_frame = await s.frame(0.1, ("drag", 190, 200), ("hit", 192, 224), ("view", 0.7, 0, 0))
        assert next_frame.events[0][0] == "hit"
        assert set(next_frame.events[0][1]["areas"]) <= set(s.info["hit_areas"])
        assert next_frame.pixels != frame.pixels
        if s.info["lip_sync_ids"]:
            pose = await s.frame(0, ("lip_sync", 0.5))
            assert pose.state["lip_sync"] == 0.5
            assert set(pose.state["parameters"]) == set(s.info["lip_sync_ids"])
            assert not (await s.frame(0, ("lip_sync", None))).state["parameters"]
        if s.info["motions"]:
            key = next(k for k, n in s.info["motions"].items() if n > 0)
            result = await s.frame(0.05, ("motion", key, 0, False))
            kind, start = result.events[0]
            assert kind == "motion_start" and (start["group"], start["index"]) == (key, 0)
            stopped = await s.frame(0, ("stop_motion",))
            assert any(name == "motion_end" for name, _ in result.events + stopped.events)
        if s.info["parameters"]:
            name, (_, maximum, _) = next(iter(s.info["parameters"].items()))
            assert not (await s.frame(0, ("parameter", name, maximum))).events
            assert not (await s.frame(0, ("parameter", name, None))).events
        bad = await s.frame(0.01, ("motion", "__missing__", 999, False))
        assert bad.events[0][0] == "error"


async def test_user_spine_model():
    if not available("spine"):
        pytest.skip("Spine extra not installed")
    src = os.getenv("SPINE_MODEL")
    if not src:
        pytest.skip("Set SPINE_MODEL to an authorized skeleton or ViewerEX wrapper")
    async with Spine(src, atlas=os.getenv("SPINE_ATLAS")).session() as s:
        assert (await s.frame(0)).image().getbbox()
        assert (await s.frame(0.25)).state["vertices"] > 0


@pytest.mark.parametrize("family", list(PINS))
async def test_weighted_mesh_and_slot_clipping(tmp_path, family):
    """A left-half clip over a generated, single-weighted textured quad."""
    import json

    require(family)
    path = generate(tmp_path, family)
    header = json.loads(path.read_text(encoding="utf-8"))["skeleton"]
    mesh = {
        "type": "mesh",
        "path": "aqua_bell",
        "uvs": [0, 1, 1, 1, 1, 0, 0, 0],
        "triangles": [0, 1, 2, 0, 2, 3],
        "hull": 4,
        "vertices": [1, 0, -128, -98, 1, 1, 0, 128, -98, 1, 1, 0, 128, 98, 1, 1, 0, -128, 98, 1],
    }
    clip = {
        "type": "clipping",
        "vertexCount": 4,
        "end": "panel",
        "vertices": [-150, -120, -150, 120, 0, 120, 0, -120],
    }
    model = {
        "skeleton": header,
        "bones": [{"name": "root"}],
        "slots": [
            {"name": "mask", "bone": "root", "attachment": "clip"},
            {"name": "panel", "bone": "root", "attachment": "mesh"},
        ],
        "skins": [
            {"name": "default", "attachments": {"mask": {"clip": clip}, "panel": {"mesh": mesh}}}
        ],
    }
    path.write_text(json.dumps(model), encoding="utf-8")
    async with Spine(path, width=320, height=320, fit=0.55).session() as s:
        clipped = await s.frame(0)
        full = await s.frame(0, ("slot", "mask", False))
        left = clipped.image().getbbox()
        both = full.image().getbbox()
        assert left and both
        assert both[2] - left[2] > 60
        assert full.state["vertices"] == 6
        assert not full.events
