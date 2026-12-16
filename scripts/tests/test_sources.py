"""Common mistakes in what is passed as a source, and what the messages suggest."""

import os
from pathlib import Path

import pytest

import flet_anim as anim


@pytest.mark.parametrize("control", [anim.Player, anim.Gif, anim.Spine, anim.Live2D, anim.Lottie])
@pytest.mark.parametrize(
    ("src", "error", "message"),
    [
        (None, TypeError, "src must be a file path, not NoneType"),
        (b"GIF89a", TypeError, "src must be a file path, not bytes"),
        ("", ValueError, "src is empty"),
        ("https://example.com/a.gif", ValueError, "Download https://example.com/a.gif"),
        (Path("https://example.com/a.gif"), ValueError, "Players open local files"),
    ],
)
def test_things_that_are_not_files(control, src, error, message):
    with pytest.raises(error, match=message):
        control(src)


def test_addresses_are_rejected_in_lists_and_reloads():
    with pytest.raises(ValueError, match="Download"):
        anim.ImageSequence(["https://example.com/1.png"])
    player = anim.Gif(anim.sample("gif"))
    before = player.src
    with pytest.raises(ValueError, match="Download"):
        player.reload("https://example.com/a.gif")
    assert player.src == before


def test_windows_drives_are_not_addresses():
    from flet_anim.core._paths import local_path

    assert str(local_path("C:/art/a.gif")).startswith("C:")


def test_missing_files_name_the_folder_that_was_searched(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(FileNotFoundError, match="start at the current folder") as caught:
        anim.Player("assets/a.gif")
    assert caught.value.filename == str(Path.cwd() / "assets" / "a.gif")


@pytest.mark.parametrize(
    ("name", "advice"),
    [
        ("a.moc3", "Open the .model3.json"),
        ("a.moc", "Cubism 2"),
        ("a.atlas", "Open the skeleton"),
        ("a_tex.json", "_ske.json"),
        ("a.MP4", "video control"),
        ("a.json", "pass kind: live2d, spine"),
    ],
)
def test_unknown_files_come_with_advice(tmp_path, name, advice):
    (tmp_path / name).write_text("{}")
    with pytest.raises(ValueError, match=advice):
        anim.Player(tmp_path / name)


def test_folders_of_models_are_not_played_as_pictures(tmp_path):
    with pytest.raises(ValueError, match=r"contains a model \(lumi.atlas\)"):
        anim.Player(Path(anim.sample()).parent)
    (tmp_path / "1.png").write_bytes(b"")
    assert isinstance(anim.Player(tmp_path), anim.ImageSequence)


@pytest.mark.skipif(os.name == "nt", reason="Links need special rights on Windows")
def test_links_are_recognized_by_their_own_name(tmp_path):
    (tmp_path / "blob").write_bytes(Path(anim.sample("lottie")).read_bytes())
    (tmp_path / "a.json").symlink_to(tmp_path / "blob")
    assert anim.detect(tmp_path / "a.json") == "lottie"


@pytest.mark.skipif(not anim.available("lottie"), reason="Needs rlottie")
async def test_other_files_are_not_lottie():
    with pytest.raises(anim.RenderError, match="does not contain Lottie JSON"):
        async with anim.Lottie(anim.sample("gif")).session():
            pass


@pytest.mark.parametrize(
    ("name", "known", "hint"),
    [
        ("wlk", ["idle", "walk"], "Did you mean walk?"),
        ("WALK", ["idle", "Walk"], "Did you mean Walk?"),
        ("x", ["idle", "walk"], "Available: idle, walk"),
        ("x", [f"bone{n}" for n in range(10)], "bone7 and 2 more"),
        ("x", [], "There is none"),
        (None, ["idle"], "Available: idle"),
    ],
)
def test_unknown_names_come_with_suggestions(name, known, hint):
    from flet_anim.core._names import unknown

    message = str(unknown("animation", name, known))
    assert message.startswith(f"Unknown animation: {name}. ") and message.endswith(hint)


@pytest.mark.parametrize(
    ("name", "export"),
    [
        ("hero.spine", "JSON or binary with an atlas"),
        ("hero.cmo3", r"\.model3\.json"),
        ("hero_ske.dbbin", "DragonBones JSON"),
        ("walk.plist", "JSON sprite sheet"),
        ("Hero.PSD", "PNG frames"),
    ],
)
def test_projects_of_editors_need_an_export(tmp_path, name, export):
    (tmp_path / name).write_bytes(b"\x01\x02 project data")
    with pytest.raises(ValueError, match=f"Export .*{export}"):
        anim.detect(tmp_path / name)


def test_relative_paths_like_in_flet(tmp_path, monkeypatch):
    app, elsewhere = tmp_path / "app", tmp_path / "elsewhere"
    (app / "assets").mkdir(parents=True)
    elsewhere.mkdir()
    picture = Path(anim.sample("gif")).read_bytes()
    (app / "assets" / "a.gif").write_bytes(picture)
    monkeypatch.delenv("FLET_ASSETS_DIR", raising=False)
    monkeypatch.setattr("sys.argv", [str(app / "main.py")])
    monkeypatch.chdir(elsewhere)
    expected = (app / "assets" / "a.gif").resolve()
    for name in ("a.gif", "assets/a.gif"):
        assert anim.Gif(name).src == anim.Player(name).src == str(expected)
    # The current folder comes first.
    (elsewhere / "a.gif").write_bytes(picture)
    assert anim.Gif("a.gif").src == str((elsewhere / "a.gif").resolve())
    # A missing file still counts from the current folder.
    assert anim.Gif("b.gif").src == str((elsewhere / "b.gif").resolve())


def test_assets_folder_of_the_environment_and_of_packaged_programs(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for name in ("chosen", "bundle/assets"):
        (tmp_path / name).mkdir(parents=True)
    (tmp_path / "bundle" / "assets" / "a.gif").write_bytes(b"GIF89a")
    monkeypatch.delenv("FLET_ASSETS_DIR", raising=False)
    monkeypatch.setattr("sys._MEIPASS", str(tmp_path / "bundle"), raising=False)
    assert Path(anim.Gif("a.gif").src).parent.name == "assets"
    (tmp_path / "chosen" / "a.gif").write_bytes(b"GIF89a")
    monkeypatch.setenv("FLET_ASSETS_DIR", str(tmp_path / "chosen"))
    assert Path(anim.Gif("a.gif").src).parent.name == "chosen"
