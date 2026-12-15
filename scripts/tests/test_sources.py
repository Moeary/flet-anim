import json
import zipfile
from pathlib import Path

import pytest

from examples.make_sample import generate
from flet_anim.live2d.resources import validate_source
from flet_anim.spine.build import fetch, unpack
from flet_anim.spine.runtime import PINS
from flet_anim.spine.source import resolve_source


def test_wrapper_and_extensionless_paths(tmp_path):
    root = tmp_path / "模型 1"
    path = generate(root, "3.8")
    path.rename(root / "skeleton_0")
    (root / "lumi.atlas").rename(root / "atlas_0")
    (root / "lumi.png").rename(root / "texture_0.png")
    wrapper = root / "model0.json"
    wrapper.write_text(
        json.dumps(
            {
                "skeleton": "skeleton_0",
                "atlases": [{"atlas": "atlas_0", "textures": ["texture_0.png"]}],
            }
        ),
        encoding="utf8",
    )
    out = resolve_source(str(wrapper))
    assert out.version == "3.8" and out.page(0, "lumi.png") == root / "texture_0.png"
    with pytest.raises(ValueError, match="No texture mapping"):
        out.page(1, "other")
    with pytest.raises(ValueError, match="does not match"):
        resolve_source(str(wrapper), family="4.0")
    with pytest.raises(ValueError, match="model3.json"):
        validate_source(str(wrapper))


def test_binary_header(tmp_path):
    path = tmp_path / "test.skel"
    path.write_bytes(b"\x12\xab\x06\x00\x00\x00\x00\x00\x074.1.27" + bytes(64))
    (tmp_path / "test.atlas.txt").write_text("test.png\nsize: 32,32\n", encoding="ascii")
    out = resolve_source(str(path))
    assert out.binary and out.version == "4.1"
    with pytest.raises(FileNotFoundError, match="Missing atlas page"):
        out.page(0, "test.png")
    path.write_bytes(b"broken")
    with pytest.raises(ValueError, match="binary version"):
        resolve_source(str(path))


def test_missing_or_ambiguous_atlas(tmp_path):
    path = generate(tmp_path)
    for name in ["other.atlas", "wrong.atlas"]:
        (tmp_path / name).write_text("test.png", encoding="ascii")
    assert resolve_source(str(path)).version == "4.2"
    (tmp_path / "lumi.atlas").rename(tmp_path / "alt.atlas")
    with pytest.raises(ValueError, match="unique"):
        resolve_source(str(path))
    assert resolve_source(str(path), str(tmp_path / "alt.atlas")).version == "4.2"


def test_live2d_asset_validation(tmp_path):
    path = tmp_path / "model.json"
    data = {"FileReferences": {"Moc": "a.moc3", "Textures": ["t.png"]}}
    path.write_text(json.dumps(data), encoding="utf-8-sig")
    with pytest.raises(FileNotFoundError, match="Missing Live2D"):
        validate_source(str(path))
    (tmp_path / "a.moc3").touch()
    (tmp_path / "t.png").touch()
    assert validate_source(str(path)) == path
    path.write_text(json.dumps({"model": "a.moc", "textures": ["t.png"]}))
    with pytest.raises(ValueError, match="Cubism 2"):
        validate_source(str(path))


def test_offline_cache_and_integrity(tmp_path):
    with pytest.raises(FileNotFoundError):
        fetch("4.2", tmp_path, True)
    (tmp_path / (PINS["4.2"][0] + ".zip")).write_bytes(b"wrong")
    with pytest.raises(ValueError, match="SHA256"):
        fetch("4.2", tmp_path, True)


def test_extract_source_only(tmp_path):
    zpath = tmp_path / "src.zip"
    with zipfile.ZipFile(zpath, "w") as z:
        z.writestr("repo/spine-cpp/spine-cpp/src/spine/Atlas.cpp", "x")
        z.writestr("repo/Resources/test.png", "non-source")
        z.writestr("repo/LICENSE", "notice")
    dest = tmp_path / "out"
    unpack(zpath, dest)
    assert set(p.relative_to(dest) for p in dest.rglob("*") if p.is_file()) == {
        Path("LICENSE.spine-runtimes"),
        Path("src/spine/Atlas.cpp"),
    }
