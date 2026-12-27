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
    old = write(tmp_path / "a.model.json", {"model": "a.moc", "textures": ["a.png"]})
    report = anim.Model.load(old).validate()
    assert [issue.code for issue in report.errors] == ["unsupported_version"]

    (tmp_path / "a.moc3").write_bytes(b"MOC3")
    (tmp_path / "idle.motion3.json").write_text("{}")
    Image.new("RGBA", (1, 1)).save(tmp_path / "a.png")
    path = write(
        tmp_path / "a.model3.json",
        {
            "FileReferences": {
                "Moc": "a.moc3",
                "Textures": ["a.png"],
                "Motions": {"idle": [{"File": "idle.motion3.json", "Sound": "missing.wav"}]},
            },
            "HitAreas": [{"Name": "head", "Id": "Head"}],
        },
    )
    model = anim.Model.load(path)
    assert model.file.format == "model3" and model.hit_areas == ("head",)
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


def test_spine_missing_atlas_region_reports_skin_slot_and_attachment(tmp_path):
    path = generate(tmp_path)
    atlas = path.with_suffix(".atlas")
    atlas.write_text(
        atlas.read_text(encoding="utf8").replace("peach_bell", "unknown_bell"), encoding="utf8"
    )
    report = anim.validate_model(path)
    assert not report.valid and not report.missing
    issue = next(i for i in report.errors if i.code == "missing_region")
    assert all(k in issue.message for k in ("peach_bell", "slot-body", "peach", "bell"))
    # Offline structure remains inspectable if a skin has a broken mapping.
    assert len(anim.Model.load(path).bones) == 19


@pytest.mark.parametrize("family", ["4.1", "4.2", "4.3"])
def test_spine_sequence_names_resolve_across_multiple_atlases(tmp_path, family):
    entry = {"path": "sparks", "sequence": {"count": 2, "digits": 3, "start": 4}}
    doc = {
        "skeleton": {"spine": family + ".0"},
        "bones": [{"name": "root"}],
        "slots": [{"name": "fx", "bone": "root"}],
        "skins": [{"name": "default", "attachments": {"fx": {"fire": entry}}}],
    }
    path = write(tmp_path / "fx.json", doc)
    atlases = []
    for number in (4, 5):
        atlas = tmp_path / f"{number}.atlas"
        atlases.append(atlas)
        atlas.write_text(
            f"page.png\nsize: 1,1\nsparks{number:03}\n  bounds: 0,0,1,1\n", encoding="utf8"
        )
    Image.new("RGBA", (1, 1)).save(tmp_path / "page.png")
    assert anim.validate_model(path, atlas=atlases).ok
    entry["sequence"]["start"] = 5
    report = anim.validate_model(write(path, doc), atlas=atlases)
    assert "sparks006" in report.errors[0].message
    entry["sequence"]["digits"] = 2**31
    assert anim.validate_model(write(path, doc), atlas=atlases).errors[0].code == "missing_region"
    entry["sequence"]["setupIndex"] = 2
    assert anim.validate_model(write(path, doc), atlas=atlases).errors[0].code == "invalid_sequence"


async def test_probe_is_blocked_when_files_or_dependencies_missing(tmp_path, monkeypatch):
    from flet_anim import model as api

    def unexpected(*args, **kwargs):
        raise AssertionError("A blocked check tried to open the renderer")

    monkeypatch.setattr(api.Spine, "session", unexpected)
    monkeypatch.setattr(api.Live2D, "session", unexpected)
    missing = await anim.probe_model(tmp_path / "deleted.json")
    assert not missing.valid and not missing.ok and missing.render.status == "blocked"
    monkeypatch.setenv("FLET_SPINE_HOME", str(tmp_path / "empty"))
    unavailable = await anim.Model.load(anim.sample()).probe()
    assert unavailable.valid and not unavailable.ok and unavailable.render.status == "blocked"
    assert unavailable.runtime.hint
    with pytest.raises(ValueError):
        await anim.probe_model(anim.sample(), timeout=float("nan"))
    with pytest.raises(ValueError, match="delta"):
        await anim.Model.load(anim.sample()).preview(delta=61)


async def test_probe_classifies_failure_and_transparent_pose(monkeypatch):
    from flet_anim import model as api

    monkeypatch.setattr(
        api, "check_backend", lambda *args, **kwargs: anim.BackendCheck("spine", "ready", "ok")
    )

    async def error(*args):
        raise anim.RenderError("test worker failed")

    monkeypatch.setattr(api, "_preview", error)
    model = anim.Model.load(anim.sample())
    failed = await model.probe()
    assert failed.valid and not failed.ok and failed.render.status == "error"
    assert "worker" in failed.render.message

    async def transparent(*args):
        return anim.Frame(1, 1, bytes(4), {}, [])

    monkeypatch.setattr(api, "_preview", transparent)
    clear = await model.probe()
    assert clear.ok and clear.warnings[0].code == "empty_pose" and not clear.render.bounds
    assert json.loads(json.dumps(clear.to_dict()))["render"]["status"] == "rendered"


@pytest.mark.skipif(not anim.available("spine", family="4.2"), reason="Needs Spine 4.2")
async def test_preview_is_owned_and_independent_and_cli_render_is_json():
    import multiprocessing as mp

    before = {p.pid for p in mp.active_children()}
    model = anim.Model.load(anim.sample())
    first = await model.preview(width=140, height=120, animation="idle", delta=0.1)
    second = await model.preview(width=140, height=120, skin="peach", delta=0.1)
    assert first.image().size == (140, 120) and first.image().getbbox()
    assert first.pixels != second.pixels and second.state["skin"] == "peach"
    proc = subprocess.run(
        [sys.executable, "-m", "flet_anim", "validate", "--sample", "spine", "--render"],
        capture_output=True,
        timeout=90,
        check=True,
    )
    report = json.loads(proc.stdout)
    assert report["ok"] and report["render"]["bounds"] and report["runtime"]["family"] == "4.2"
    assert {p.pid for p in mp.active_children()} <= before


def test_spine_shared_atlas_and_exact_match(tmp_path):
    from flet_anim.spine.source import _infer_atlas

    path = generate(tmp_path).rename(tmp_path / "lumi-pro.json")
    (tmp_path / "lumi-pma.atlas").touch()
    (tmp_path / "unrelated.atlas").touch()
    assert anim.validate_model(path).valid
    plain = (tmp_path / "lumi.atlas").rename(tmp_path / "lumi.atlas.txt")
    assert _infer_atlas(tmp_path / "Lumi_ESS.skel.bytes") == plain
    exact = tmp_path / "lumi-pro.atlas.bytes"
    exact.touch()
    assert _infer_atlas(path) == exact
    exact.unlink()
    (tmp_path / "lumi.atlas.bytes").touch()
    with pytest.raises(ValueError, match="unique"):
        _infer_atlas(path)
    plain.unlink()
    (tmp_path / "lumi.atlas.bytes").unlink()
    assert _infer_atlas(path).name == "lumi-pma.atlas"
