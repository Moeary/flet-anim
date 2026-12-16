"""An export never replaces a file that its own player reads."""

import json
import shutil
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
    assert texture.read_bytes() == before

    # A file of the same name elsewhere belongs to somebody else.
    other = picture(tmp_path / "out" / texture.name)
    assert not is_source(other, Path(actor.src), actor._options)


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
