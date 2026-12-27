"""An export never replaces a file that its own player reads."""

import asyncio
import json
import shutil
import threading
from pathlib import Path

import pytest
from PIL import Image

import flet_anim as anim
from flet_anim._sources import is_source


def picture(path, color="#ff0000"):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGBA", (8, 8), color).save(path)
    return path


def write(path, doc):
    path.write_text(json.dumps(doc))
    return path


def player(tmp_path, kind):
    """A player and an image it reads."""
    texture = picture(tmp_path / "art" / "hero.png")
    folder = texture.parent
    if kind == "spine":
        path = pytest.importorskip("test_spine_controls").rig(tmp_path / "art", "4.2")
        return anim.Spine(path), next(p for p in folder.glob("*.png") if p != texture)
    if kind == "live2d":
        refs = {"Moc": "a.moc3", "Textures": ["hero.png"]}
        return anim.Live2D(write(folder / "a.model3.json", {"FileReferences": refs})), texture
    if kind == "sheet":
        path = write(folder / "a.json", {"meta": {"image": "hero.png"}, "frames": {}})
        return anim.SpriteSheet(path), texture
    if kind == "dragonbones":
        write(folder / "a_tex.json", {"imagePath": "hero.png"})
        return anim.DragonBones(write(folder / "a_ske.json", {})), texture
    if kind == "lottie":
        path = write(tmp_path / "a.json", {"assets": [{"u": "/art/", "p": "hero.png"}]})
        return anim.Lottie(path), texture
    if kind == "files":
        return anim.ImageSequence([picture(tmp_path / "other" / "1.png"), texture]), texture
    return anim.ImageSequence(folder), texture


@pytest.mark.parametrize(
    "kind", ["spine", "live2d", "sheet", "dragonbones", "lottie", "files", "folder"]
)
async def test_source_images_are_never_replaced(tmp_path, kind):
    actor, texture = player(tmp_path, kind)
    before = texture.read_bytes()
    with pytest.raises(FileExistsError, match="source file of this player"):
        await actor.export(texture, duration=0.1, overwrite=True)
    with pytest.raises(FileExistsError, match="source file of this player"):
        await actor.save_frame(texture, snapshot=Image.new("RGBA", (8, 8)), overwrite=True)
    assert texture.read_bytes() == before

    # A file of the same name elsewhere belongs to somebody else.
    other = picture(tmp_path / "out" / texture.name)
    assert not is_source(other, Path(actor.src), actor._options)


async def test_save_frame_captures_click_time_and_preserves_old_output_on_failure(
    tmp_path, monkeypatch
):
    from flet_anim.core.session import Frame

    actor, _ = player(tmp_path, "live2d")
    output = tmp_path / "out" / "pose.png"
    with pytest.raises(RuntimeError, match="on_ready"):
        await actor.save_frame(output)
    actor._latest = Frame(2, 2, bytes([50, 100, 10, 128] * 4), {}, [])
    snapshot = await actor.capture()
    actor._latest = Frame(2, 2, bytes([255, 0, 0, 255] * 4), {}, [])
    saved = await actor.save_frame(output, snapshot=snapshot)
    with Image.open(saved) as check:
        assert check.mode == "RGBA" and check.tobytes() == snapshot.tobytes()
        assert not getattr(check, "is_animated", False)
    with pytest.raises(FileExistsError):
        await actor.save_frame(output)
    with pytest.raises(ValueError, match="png"):
        await actor.save_frame(output.with_suffix(".gif"))
    await actor.save_frame(output, overwrite=True)
    with Image.open(output) as check:
        assert check.tobytes() == actor.snapshot().tobytes()
    before = output.read_bytes()

    def fail(path, **kwargs):
        path.write_bytes(b"partial")
        raise OSError("disk full")

    monkeypatch.setattr(snapshot, "save", fail)
    with pytest.raises(OSError, match="disk full"):
        await actor.save_frame(output, snapshot=snapshot, overwrite=True)
    assert output.read_bytes() == before
    assert list(output.parent.iterdir()) == [output]


async def test_animated_size_is_independent_of_the_display_and_pixel_ratio(tmp_path):
    actor = anim.ImageSequence(
        [picture(tmp_path / "a.png"), picture(tmp_path / "b.png", "blue")],
        width=8,
        height=8,
        pixel_ratio=2,
        frame_rate=10,
    )
    target = tmp_path / "resized.apng"
    await actor.export(target, size=(32, 18), fps=10)
    with Image.open(target) as image:
        assert image.size == (32, 18) and image.n_frames == 2
        assert image.getpixel((0, 0))[3] == 0
        assert image.getpixel((16, 9)) == (255, 0, 0, 255)
    assert actor.render_size == (16, 16)
    async with actor.session() as session:
        assert (await session.frame()).image().size == (16, 16)
    for bad in ((0, 10), (1, True), (2.5, 5), (1, 4097), (5,), 20):
        with pytest.raises(ValueError):
            await actor.export(target, size=bad, overwrite=True)
    with pytest.raises(ValueError, match="memory"):
        await actor.export(target, size=(32, 18), overwrite=True, max_bytes=100)
    with Image.open(target) as image:
        assert image.size == (32, 18) and image.n_frames == 2


async def test_trim_keeps_faint_pixels_and_rejects_empty_poses(tmp_path):
    actor, _ = player(tmp_path, "live2d")
    frame = Image.new("RGBA", (11, 9))
    frame.putpixel((2, 3), (1, 2, 3, 1))
    frame.putpixel((7, 4), (4, 5, 6, 127))
    output = await actor.save_frame(tmp_path / "a.png", snapshot=frame, trim=True)
    before = output.read_bytes()
    with Image.open(output) as result:
        assert result.size == (6, 2) and result.tobytes() == frame.crop((2, 3, 8, 5)).tobytes()
    with pytest.raises(ValueError, match="entirely transparent"):
        await actor.save_frame(
            output, snapshot=Image.new("RGBA", (5, 4)), trim=True, overwrite=True
        )
    assert output.read_bytes() == before
    assert not list(tmp_path.glob(".flet-anim-*"))


@pytest.mark.parametrize("extension", ["png", "webp", "gif", "apng"])
async def test_cancel_during_encode_does_not_publish_later(tmp_path, monkeypatch, extension):
    actor = anim.ImageSequence(
        [picture(tmp_path / "a.png"), picture(tmp_path / "b.png", "blue")],
        width=8,
        height=8,
        frame_rate=10,
    )
    output = tmp_path / f"result.{extension}"
    output.write_bytes(b"old")
    wrote, finish = threading.Event(), threading.Event()
    save = Image.Image.save

    def slow_save(image, *args, **kwargs):
        save(image, *args, **kwargs)
        wrote.set()
        assert finish.wait(5)

    monkeypatch.setattr(Image.Image, "save", slow_save)
    progress = []
    work = (
        actor.save_frame(output, snapshot=Image.new("RGBA", (8, 8)), overwrite=True)
        if extension == "png"
        else (actor.export(output, overwrite=True, on_progress=progress.append))
    )
    task = asyncio.create_task(work)
    try:
        assert await asyncio.to_thread(wrote.wait, 5)
        task.cancel()
        await asyncio.sleep(0)
    finally:
        finish.set()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert output.read_bytes() == b"old"
    assert not list(tmp_path.glob(".flet-anim-*"))
    if extension != "png":
        assert progress[0] == 0 and progress[-1] < 1 and progress == sorted(progress)


async def test_spelling_and_links_do_not_bypass_the_check(tmp_path):
    source = tmp_path / "own.gif"
    Image.new("RGB", (8, 8)).save(source)
    actor = anim.Gif(source, width=8, height=8)
    link = tmp_path / "link.gif"
    try:
        link.symlink_to(source)
    except OSError:
        link = source
    upper = tmp_path / "OWN.gif"
    for output in (source, link, *([upper] if upper.exists() else [])):
        with pytest.raises(FileExistsError, match="source file of this player"):
            await actor.export(output, overwrite=True)

    with pytest.raises(FileExistsError, match="overwrite=True"):
        await actor.export(shutil.copy(source, tmp_path / "copy.gif"))
    assert (await actor.export(tmp_path / "copy.gif", duration=0.1, overwrite=True)).is_file()


@pytest.mark.parametrize(
    "options,error",
    [
        ({"fps": "25"}, TypeError),
        ({"start": "1"}, TypeError),
        ({"start": float("nan")}, ValueError),
        ({"start": float("inf")}, ValueError),
        ({"start": -0.1}, ValueError),
        ({"speed": 10**400}, ValueError),
        ({"duration": 10**400}, ValueError),
        ({"duration": 3600, "fps": 1, "speed": 0.001}, ValueError),
    ],
)
async def test_unusable_export_numbers(tmp_path, options, error):
    source = tmp_path / "a.gif"
    Image.new("RGB", (8, 8)).save(source)
    with pytest.raises(error):
        await anim.Gif(source, width=8, height=8).export(tmp_path / "b.gif", **options)


def test_a_frame_too_long_for_the_format(tmp_path):
    from flet_anim.export import _save

    with pytest.raises(ValueError, match="higher fps or speed"):
        _save(
            tmp_path / "a.webp", [Image.new("RGBA", (8, 8)) for _ in "ab"], [2**40] * 2, False, True
        )
    assert not list(tmp_path.iterdir())


async def test_late_frame_error_does_not_replace_an_existing_export(tmp_path):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, MagicMock

    from flet_anim.export import export_animation

    output = tmp_path / "existing.gif"
    output.write_bytes(b"original")
    actor = MagicMock(src=picture(tmp_path / "source.png"), speed=1, _options={})
    session = actor.session.return_value.__aenter__.return_value
    first = MagicMock(events=[], pixels=b"1234")
    session.frame = AsyncMock(side_effect=[first, SimpleNamespace(events=[("error", "bad pose")])])
    with pytest.raises(ValueError, match="bad pose"):
        await export_animation(actor, output, duration=1, fps=2, overwrite=True)
    assert output.read_bytes() == b"original"
