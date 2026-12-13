import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image

import flet_anim as anim
from examples.make_sample import generate


def write(path, data):
    path.write_text(json.dumps(data), encoding="utf-8-sig")
    return path


def test_snapshot_reload_and_runtime_separation(tmp_path, monkeypatch):
    path = generate(tmp_path)
    model = anim.Model.load(anim.find_models(tmp_path)[0])
    assert model.path == path and model.kind == "spine" and model.family == "4.2"
    assert "idle" in model.animations and "wave" in model.animations
    assert model.layers[-1].id == "slot-body" and len(model.bones) == 19
    assert "peach" in model.skins and not model.changed_files
    assert [r.role for r in model.resources] == ["entry", "atlas", "texture"]
    assert model.validate().runtime is None
    monkeypatch.setenv("FLET_SPINE_HOME", str(tmp_path / "no-runtime"))
    report = model.validate(check_runtime=True)
    assert report.valid and not report.ok and not report.runtime.ready
    assert report.runtime.family == "4.2" and report.runtime.hint
    assert not report.errors and not report.warnings
    assert json.loads(json.dumps(report.to_dict()))["runtime"]["hint"]
    player = model.player(animation="wave")
    assert isinstance(player, anim.Spine) and player is not model.player()
    texture = tmp_path / "lumi.png"
    texture.rename(tmp_path / "new.png")
    assert model.changed_files == (texture,)
    missing = model.validate()
    assert missing.missing == (texture,) and not missing.valid
    atlas = tmp_path / "lumi.atlas"
    atlas.write_text(atlas.read_text().replace("lumi.png", "new.png"), encoding="utf-8")
    assert model.changed_files == (atlas, texture)
    new = model.refresh()
    assert new.validate().ok and not new.changed_files and model.changed_files
    assert new.structure == model.structure


def test_live_dependencies_collect_all_and_refresh(tmp_path):
    path = write(
        tmp_path / "星.model3.json",
        {
            "FileReferences": {
                "Moc": "x.moc3",
                "Textures": ["a.png", "b.png", "a.png"],
                "DisplayInfo": None,
                "Pose": None,
                "Physics": "x.physics3.json",
                "Motions": {"Idle": [{"File": "idle.motion3.json", "Sound": "s.wav"}]},
                "Expressions": [{"Name": "Smile", "File": "smile.exp3.json"}],
            },
            "HitAreas": [{"Name": "Head"}, {"Name": "Head"}],
        },
    )
    write(
        tmp_path / "星.cdi3.json",
        {
            "Parameters": [{"Id": "Angle", "Name": "Head angle"}],
            "Parts": [{"Id": "Eyes"}],
        },
    )
    model = anim.Model.load(path)
    assert model.name == "星" and model.family is None and not model.skins
    assert model.parameters[0].name == "Head angle" and model.parts[0].id == "Eyes"
    assert model.motions == (("Idle", 0),) and model.expressions == ("Smile",)
    assert model.hit_areas == ("Head",) and isinstance(model.player(), anim.Live2D)
    report = model.validate()
    assert len(report.errors) == 6 and len(report.warnings) == 1 and len(report.missing) == 7
    assert {i.code for i in report.errors} == {"missing_file"}
    assert report.warnings[0].path.name == "s.wav"
    for name in ("a.png", "b.png"):
        Image.new("RGBA", (16, 16), "red").save(tmp_path / name)
    for name in ("idle.motion3.json", "smile.exp3.json", "x.physics3.json"):
        write(tmp_path / name, {})
    (tmp_path / "x.moc3").write_bytes(b"MOC3" + bytes(96))
    assert len(model.changed_files) == 6
    report = model.validate()
    assert report.ok and len(report.warnings) == 1
    (tmp_path / "x.moc3").write_bytes(b"wrong")
    (tmp_path / "a.png").write_bytes(b"wrong")
    (tmp_path / "x.physics3.json").write_text("not valid")
    assert {i.code for i in model.validate().errors} == {
        "invalid_moc",
        "invalid_texture",
        "invalid_sidecar",
    }
    assert "invalid_texture" not in {i.code for i in model.validate(check_images=False).errors}
    with pytest.raises(ValueError, match="Spine only"):
        anim.Model.load(path, family="4.2")


def test_legacy_settings_and_json_cli(tmp_path):
    (tmp_path / "a.moc").write_bytes(b"moc")
    (tmp_path / "idle.mtn").write_bytes(b"$fps=30")
    Image.new("RGBA", (1, 1)).save(tmp_path / "a.png")
    path = write(
        tmp_path / "a.model.json",
        {
            "model": "a.moc",
            "textures": ["a.png"],
            "motions": {"idle": [{"file": "idle.mtn", "sound": "missing.wav"}]},
            "hit_areas": [{"name": "head"}],
        },
    )
    model = anim.Model.load(path)
    assert model.file.format == "model" and model.hit_areas == ("head",)
    assert model.motions == (("idle", 0),) and model.validate().ok

    def cli(*args):
        result = subprocess.run(
            [sys.executable, "-m", "flet_anim", "validate", *args], capture_output=True
        )
        return result.returncode, json.loads(result.stdout)

    assert cli(path)[0] == 0 and cli(path, "--strict")[0] == 1
    status, data = cli("--sample", "spine", "--runtime")
    assert data["valid"] and data["family"] == "4.2"
    assert status == (0 if data["runtime"]["status"] == "ready" else 1)
    status, data = cli(tmp_path / "unknown")
    assert status == 1 and data["issues"][0]["code"] == "missing_file"


def test_viewerex_mapped_atlas_and_multiple_pages(tmp_path):
    path = generate(tmp_path, "3.8")
    extra = tmp_path / "second.atlas"
    extra.write_text("other.png\nsize: 12,12\n", encoding="utf-8")
    wrapper = write(
        tmp_path / "model0.json",
        {
            "skeleton": path.name,
            "atlases": [
                {"atlas": "lumi.atlas", "textures": ["missing0.png"]},
                {"atlas": extra.name, "textures": ["missing1.png", "missing2.png"]},
                {"atlas": "missing.atlas", "textures": ["missing3.png"]},
            ],
        },
    )
    model = anim.Model.load(wrapper)
    report = model.validate()
    assert model.file.format == "viewerex" and model.family == "3.8"
    assert len(report.missing) == 5 and "page_count" in {i.code for i in report.errors}
    good = anim.Model.load(wrapper, atlas=tmp_path / "lumi.atlas")
    assert good.validate().ok and good.player()._options["atlas"] == [str(tmp_path / "lumi.atlas")]
    assert not anim.validate_model(path, family="4.2").ok
    assert not anim.validate_model(path, atlas=[tmp_path / "lumi.atlas", extra]).ok


@pytest.mark.parametrize(
    "data",
    [
        {},
        {"FileReferences": None},
        {"FileReferences": {"Textures": ["\0"]}},
        {"skeleton": "absent", "atlases": [False, {"atlas": []}]},
        {"bones": [{"name": "a"}], "skeleton": {"spine": "4.7.99"}},
        {"bones": [{"name": "a"}], "animations": ["track"]},
        {"skeleton": {"spine": "4.1"}, "bones": [{"name": "child", "parent": "unknown"}]},
    ],
)
def test_invalid_entries_are_diagnostic(tmp_path, data):
    model = write(tmp_path / "bad.json", data)
    report = anim.validate_model(model, check_runtime=True)
    assert not report.ok and not report.valid and report.errors
    json.dumps(report.to_dict(), allow_nan=False)


def test_missing_unreadable_unknown(tmp_path):
    path = tmp_path / "bad.json"
    with pytest.raises(FileNotFoundError):
        anim.Model.load(path)
    path.write_bytes(b"{bad")
    assert anim.validate_model(path).errors[0].code == "invalid_document"
    with pytest.raises(ValueError):
        anim.Model.load(path)
    with pytest.raises(ValueError):
        anim.Model.load(anim.sample("gif"))
    with pytest.raises(ValueError):
        anim.Model.load(anim.sample(), core="sdk")
    with pytest.raises(ValueError):
        anim.validate_model(path, kind="gif")


@pytest.mark.parametrize("key", ["LIVE2D_MODEL", "SPINE_MODEL", "FLET_ANIM_TEST_LARGE"])
def test_trusted_assets_and_explicit_inspection(key):
    if not os.environ.get(key):
        pytest.skip(f"Needs {key}")
    path = Path(os.environ[key])
    model = anim.Model.load(path)
    report = model.validate(check_runtime=True)
    assert report.valid, [i.code for i in report.errors]
    if not report.ok:
        pytest.skip("Requires a compatible runtime")
    full = model.refresh(inspect=True)
    assert full.layers and full.structure.kind == model.kind
    assert not model.changed_files
    if model.kind == "spine":
        assert full.bones and full.animations
    else:
        assert full.parameters
