"""The local Cubism bridge: file adaptation, build inputs and installation checks."""

import json
import zipfile

import pytest

import flet_anim as anim
from flet_anim import capabilities
from flet_anim.live2d import build, runtime
from flet_anim.spine import platforms

HEADER = "csmGetRenderOrders(const csmModel* model);"


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("FLET_ANIM_LIVE2D_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("FLET_ANIM_CUBISM_CORE", raising=False)
    monkeypatch.delenv("CUBISM_SDK", raising=False)
    monkeypatch.setattr(capabilities, "missing_dependencies", lambda _: ())
    return tmp_path / "home"


def make_sdk(root, name=runtime.CORE, header=HEADER):
    core = root / "CubismSdkForNative-5-r.5" / "Core"
    folder = next(build._candidates(build.sys.platform, platforms.architecture()))
    for path, text in {
        core / "include/Live2DCubismCore.h": header,
        core / "dll" / folder / name: "core",
        core / "dll/other" / name: "other",
        core / "LICENSE.md": "license",
        core.parent / "Samples/App/main.cpp": "sample",
    }.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return core


def test_sdk_layouts_and_versions(tmp_path):
    core = make_sdk(tmp_path)
    assert build.find_core(tmp_path) == build.find_core(core.parent) == core
    assert build.find_core(core) == core
    assert build.core_binary(core).read_text() == "core"
    assert list(build._candidates("linux", "arm64")) == ["linux/arm64", "experimental/linux/arm64"]
    with pytest.raises(ValueError, match="no shared Cubism Core"):
        build.core_binary(core, "linux", "riscv64")
    with pytest.raises(ValueError, match="No Core/include"):
        build.find_core(core / "dll")
    (core / "include/Live2DCubismCore.h").write_text("csmGetDrawableRenderOrders")
    with pytest.raises(ValueError, match="5-r.5 or newer"):
        build.find_core(core)


def test_sdk_archive_only_yields_core_files_for_this_system(tmp_path):
    core = make_sdk(tmp_path / "in")
    archive = tmp_path / "sdk.zip"
    with zipfile.ZipFile(archive, "w") as out:
        for path in sorted((tmp_path / "in").rglob("*.*")):
            if path.is_file():
                out.write(path, path.relative_to(tmp_path / "in"))
        out.writestr("CubismSdkForNative-5-r.5/Core/dll/elsewhere/Other.dll", "foreign")
    build.unpack(archive, tmp_path / "out", build._core_member)
    found = {p.name for p in (tmp_path / "out").rglob("*") if p.is_file()}
    assert found == {"Live2DCubismCore.h", runtime.CORE, "LICENSE.md"}
    assert build.core_binary(build.find_core(tmp_path / "out")).read_text() == "core"
    assert core.is_dir()
    with zipfile.ZipFile(tmp_path / "bad.zip", "w") as out:
        out.writestr("x/Core/include/../../../../escape.h", "bad")
    with pytest.raises(ValueError, match="Unexpected archive path"):
        build.unpack(tmp_path / "bad.zip", tmp_path / "out", build._core_member)


def test_downloads_are_checked_and_need_consent(tmp_path, home, capsys):
    with pytest.raises(FileNotFoundError):
        build.fetch(build.FRAMEWORK_URL, tmp_path / "a.zip", True, build.FRAMEWORK_SHA256)
    (tmp_path / "a.zip").write_bytes(b"damaged")
    with pytest.raises(ValueError, match="SHA256"):
        build.fetch(build.FRAMEWORK_URL, tmp_path / "a.zip", True, build.FRAMEWORK_SHA256)
    with pytest.raises(SystemExit):
        build.main(["--offline"])
    assert "--sdk" in capsys.readouterr().err


def test_runtime_status_names_the_missing_piece(tmp_path, home, monkeypatch):
    missing = anim.check_backend("live2d")
    assert missing.code == "live2d_runtime_missing" and missing.hint == runtime.HINT
    assert "bridge" in missing.message and "Cubism Core" in missing.message
    with pytest.raises(RuntimeError, match="build-live2d"):
        runtime.require_core()
    bridge = runtime.bridge_library()
    bridge.parent.mkdir(parents=True)
    bridge.write_bytes(b"invalid")
    assert "bridge" not in anim.check_backend("live2d").message
    core = tmp_path / "elsewhere" / runtime.CORE
    core.parent.mkdir()
    core.touch()
    monkeypatch.setenv("FLET_ANIM_CUBISM_CORE", str(core))
    assert runtime.core_library() == core and runtime.runtime_installed()
    assert anim.check_backend("live2d").code == "live2d_binary_invalid"
    monkeypatch.setattr(platforms, "check_library", lambda path: None)
    assert anim.available("live2d")
    monkeypatch.delenv("FLET_ANIM_CUBISM_CORE")
    (home / runtime.CORE).touch()
    assert runtime.core_library() == home / runtime.CORE
    assert runtime.core_library(core) == core


def test_json_is_adapted_to_the_framework_parser():
    pytest.importorskip("numpy", reason="Model extras are not installed")
    from flet_anim.live2d._native import framework_json, motion_json, physics_json

    # Numbers need a comma or line break, and exponents are unknown.
    raw = '\ufeff{"a":[1,-2.5e-3],"b":{"c":1e2},"d":"1e5 }] \\" ]"}'.encode()
    text = framework_json(raw).decode()
    assert json.loads(text) == {"a": [1, -0.0025], "b": {"c": 100}, "d": '1e5 }] " ]'}
    assert "-0.0025" in text and '"1e5 }] \\" ]"' in text
    assert all(line[:1] in "{}]," or line[-1:] not in "}]" for line in text.split("\n"))
    for bad in (b"[1]", b"{", b"\xff"):
        with pytest.raises(ValueError):
            framework_json(bad)

    curve = {"Segments": [0, 0, 0, 1, 1, 1, 1, 0, 2, 0, 3, 0, 2, 4, 1]}
    motion = {"Meta": {"CurveCount": 9, "Duration": 4}, "Curves": [curve]}
    fixed = json.loads(motion_json(json.dumps(motion).encode()))["Meta"]
    assert fixed == {
        "CurveCount": 1,
        "Duration": 4,
        "TotalSegmentCount": 3,
        "TotalPointCount": 6,
    }
    for rows in ([], [0], [0, 0, 5]):
        motion["Curves"][0]["Segments"] = rows
        if len(rows) < 2:
            with pytest.raises(ValueError, match="no points"):
                motion_json(json.dumps(motion).encode())
    assert json.loads(physics_json(b'{"Meta": {}}'))["Meta"]["Fps"] == 60
    assert json.loads(physics_json(b'{"Meta": {"Fps": 30}}'))["Meta"]["Fps"] == 30
