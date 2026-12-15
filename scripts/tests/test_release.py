"""Release contract: local demo paths, offline exports and playback semantics."""

import asyncio
import json
from types import SimpleNamespace

import pytest
from PIL import Image

import flet_anim as anim
from examples.make_sample import generate
from flet_anim.samples import SAMPLES


def test_sample_catalog():
    for key in SAMPLES:
        path = anim.sample(key)
        kind = "lottie" if key in ("tgs", "dotlottie") else key
        assert path.exists() and anim.detect(path) == kind
    with pytest.raises(ValueError):
        anim.sample("private")


@pytest.mark.parametrize("ext", ["webp", "gif", "apng"])
async def test_export_standalone(tmp_path, ext):
    player = anim.Player(anim.sample("aseprite"), width=96, height=96)
    output = await player.export(tmp_path / ("demo." + ext), duration=0.6, fps=10)
    with Image.open(output) as image:
        assert image.n_frames >= 4 and image.size == (96, 96)
        image.seek(2)
        assert image.convert("RGBA").getbbox()
    with pytest.raises(FileExistsError):
        await player.export(output)
    with pytest.raises(ValueError, match="limit"):
        await player.export(tmp_path / "limit.gif", max_bytes=1)
    assert not (tmp_path / "limit.gif").exists()


async def test_completion_and_restart(monkeypatch):
    completed = asyncio.Event()
    player = anim.Player(
        anim.sample("gif"),
        loop=False,
        width=96,
        height=96,
        speed=16,
        on_complete=lambda _: completed.set(),
    )

    async def transfer(*args, **kwargs):
        pass

    monkeypatch.setattr(player._image, "render_rgba", transfer)
    assert player.renderer_pid is None
    with pytest.raises(RuntimeError):
        player.snapshot()
    task = asyncio.create_task(player._run(0))
    try:
        await asyncio.wait_for(completed.wait(), timeout=4)
        assert player.paused and player.snapshot().size == (96, 96)
        player.stop()
        async with asyncio.timeout(2):
            while player.current_time:
                await asyncio.sleep(0.02)
        assert player.paused
        player.play()
        assert not player.paused
    finally:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task


async def test_live2d_events_and_part_api():
    events = []
    c = anim.Live2D("model.json", on_motion_start=lambda e: events.append(e.data))
    await c._dispatch("motion_start", {"index": 1})
    assert events == [{"index": 1}]
    c.set_parameter("test", 1.0)
    c.reset_parameters()
    c.set_part_opacity("Body", 0.5)
    c.set_parameter("test", 0.5)
    assert c._take_commands() == [
        ("reset_parameters",),
        ("part", "Body", 0.5),
        ("parameter", "test", 0.5),
    ]
    with pytest.raises(ValueError):
        c.set_part_opacity("Body", 2)


async def test_multi_atlas_separate_directories(tmp_path):
    if not anim.available("spine", family="4.2"):
        pytest.skip("Needs the Spine 4.2 runtime")
    original = generate(tmp_path)
    atlas = (tmp_path / "lumi.atlas").read_text()
    header, regions = atlas.split("aqua_bell", 1)
    first, second = regions.split("peach_bell", 1)
    folders = [tmp_path / "blue", tmp_path / "pink"]
    for folder, text in zip(folders, ["aqua_bell" + first, "peach_bell" + second], strict=True):
        folder.mkdir()
        (folder / "common.atlas").write_text(
            header.replace("size: 512,416\n", "") + text, encoding="utf-8"
        )
        (folder / "lumi.png").write_bytes((tmp_path / "lumi.png").read_bytes())
    config = {
        "skeleton": original.name,
        "atlases": [{"atlas": f"{d.name}/common.atlas"} for d in folders],
    }
    wrapper = tmp_path / "model0.json"
    wrapper.write_text(json.dumps(config))
    paths = [d / "common.atlas" for d in folders]
    for model in [anim.Player(wrapper), anim.Spine(original, atlas=paths)]:
        async with model.session() as session:
            assert session.info["pages"] == 2
            first = await session.frame()
            second = await session.frame(0, ("skin", "peach"))
            assert first.image().getbbox()
            assert first.pixels != second.pixels


async def test_character_change_and_hit_mapping(tmp_path):
    if not anim.available("spine", family="4.2"):
        pytest.skip("Needs the Spine 4.2 runtime")
    control = anim.Player(
        generate(tmp_path), width=300, height=300, pixel_ratio=2, fit=0.74, on_hit=lambda e: None
    )
    control._tap(SimpleNamespace(local_position=SimpleNamespace(x=150, y=94)))
    async with control.session() as session:
        await session.frame(0)
        pose = await session.frame(0, *control._take_commands())
        assert pose.events[0][1]["slot"] == "slot-body"
        restarted = await session.frame(
            0, ("animation", "wave", False), ("seek", 1.59), ("restart",)
        )
        assert restarted.state["time"] == 0
        done = await session.frame(3)
        assert done.state["completed"] and done.state["duration"] == pytest.approx(1.6)


async def test_native_error_releases_mapping(tmp_path):
    session = anim.Spine(tmp_path / "bad.json").session()
    with pytest.raises(anim.RenderError):
        async with session:
            pass
    assert session.pid is None and session._pixels is None
