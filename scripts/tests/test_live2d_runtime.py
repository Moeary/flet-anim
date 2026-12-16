"""The local Cubism bridge: file adaptation, build inputs and installation checks."""

import asyncio
import json
import subprocess
import sys
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from urllib.error import HTTPError

import flet as ft
import pytest

import flet_anim as anim
from flet_anim import capabilities
from flet_anim.live2d import build, license, runtime, setup
from flet_anim.spine import platforms

HEADER = "csmGetRenderOrders(const csmModel* model);"


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("FLET_ANIM_LIVE2D_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("FLET_ANIM_CONFIG_DIR", str(tmp_path / "config"))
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


def test_downloads_are_checked_and_need_consent(tmp_path, home, capsys, monkeypatch):
    with pytest.raises(FileNotFoundError):
        build.fetch(build.FRAMEWORK_URL, tmp_path / "a.zip", True, build.FRAMEWORK_SHA256)
    (tmp_path / "a.zip").write_bytes(b"damaged")
    with pytest.raises(ValueError, match="a.zip is damaged. Delete it"):
        build.fetch(build.FRAMEWORK_URL, tmp_path / "a.zip", True, build.FRAMEWORK_SHA256)
    # Without a terminal nobody can agree, so nothing is fetched or recorded.
    monkeypatch.setattr(build, "fetch", Mock(side_effect=AssertionError("downloaded")))
    monkeypatch.setattr(build.sys, "stdin", SimpleNamespace(isatty=lambda: False))
    with pytest.raises(SystemExit):
        build.main(["--offline"])
    assert "--accept-license" in capsys.readouterr().err and not license.accepted()


@pytest.mark.parametrize("answer", ["", "yes", "agree"])
def test_terminal_consent_is_explicit_and_asked_once(home, monkeypatch, capsys, answer):
    monkeypatch.setattr(build.sys, "stdin", SimpleNamespace(isatty=lambda: True))
    prompt = Mock(return_value=answer)
    monkeypatch.setattr("builtins.input", prompt)
    steps = []
    monkeypatch.setattr(build, "fetch", lambda url, *_: steps.append(url) or home / "sdk.zip")
    monkeypatch.setattr(build, "build", lambda sdk, *_: steps.append(sdk) or home)
    if answer != "agree":
        with pytest.raises(SystemExit, match="not accepted"):
            build.main([])
        assert not steps and not license.accepted()
        return
    build.main([])
    assert steps == [build.SDK_URL, home / "sdk.zip"]
    shown = capsys.readouterr().out
    assert all(url in shown for url in license.AGREEMENTS.values())
    build.main(["--sdk", "own.zip"])
    assert prompt.call_count == 1 and steps[2:] == [Path("own.zip")]


def test_refused_download_explains_the_manual_way(home, monkeypatch):
    license.accept()
    refusal = HTTPError(build.SDK_URL, 403, "Forbidden", None, None)
    monkeypatch.setattr("urllib.request.urlopen", Mock(side_effect=refusal))
    with pytest.raises(SystemExit, match=r"403.*\n.*browser.*--sdk"):
        build.main([])
    assert not list(home.rglob("*.zip"))
    refusal.close()


def test_record_is_personal_and_tied_to_the_current_agreements(home, monkeypatch):
    for text in ("", "[]", '{"agreements": []}'):
        license.record_path().parent.mkdir(parents=True, exist_ok=True)
        license.record_path().write_text(text)
        assert not license.accepted()
    license.accept()
    assert license.accepted()
    # The runtime folder may be bundled with an app. The consent must not be.
    assert not license.record_path().is_relative_to(runtime.runtime_home())
    with monkeypatch.context() as patch:
        patch.setattr(license, "AGREEMENTS", {"new": "https://example.com/changed"})
        assert not license.accepted()
    license.revoke()
    license.revoke()
    assert not license.accepted()


def test_nothing_native_loads_without_consent(tmp_path, home, monkeypatch):
    core = tmp_path / runtime.CORE
    core.touch()
    monkeypatch.setenv("FLET_ANIM_CUBISM_CORE", str(core))
    assert anim.check_backend("live2d").code == "live2d_license_required"
    for explicit in (None, core):
        with pytest.raises(RuntimeError, match="consent"):
            runtime.require_core(explicit)
    license.accept()
    assert runtime.require_core() == core


class FakePage:
    web = False

    def __init__(self):
        self.dialogs, self.updates = [], 0

    def show_dialog(self, dialog):
        self.dialogs.append(dialog)

    def pop_dialog(self):
        self.dialogs.pop()

    def update(self):
        self.updates += 1


async def reach(check):
    async with asyncio.timeout(5):
        while not check():
            await asyncio.sleep(0)


async def test_dialog_needs_the_check_box_and_then_installs(home, monkeypatch):
    monkeypatch.setattr(setup, "missing_dependencies", lambda _: [])
    page, built = FakePage(), []

    async def install(sdk):
        assert license.accepted()
        built.append(sdk)
        monkeypatch.setattr(setup, "runtime_installed", lambda: True)

    monkeypatch.setattr(setup, "_build", install)
    task = asyncio.create_task(anim.setup_live2d(page, sdk="own.zip", language="zh"))
    await reach(lambda: page.updates)
    dialog = page.dialogs[0]
    links = [c.url for c in dialog.content.controls if isinstance(c, ft.TextButton)]
    assert links[:2] == list(license.AGREEMENTS.values())
    box = next(c for c in dialog.content.controls if isinstance(c, ft.Checkbox))
    accept = dialog.actions[1]
    assert box.value is False and accept.disabled and dialog.modal
    accept.on_click(None)
    await asyncio.sleep(0.01)
    assert not task.done() and not license.accepted()
    box.value = True
    box.on_change(None)
    assert not accept.disabled
    accept.on_click(None)
    assert await task and built == ["own.zip"] and not page.dialogs
    # Set up already: no dialog, also for the server of a website.
    page.web = True
    assert await anim.setup_live2d(page) and not page.dialogs


async def test_dialog_names_missing_python_packages_first(home, monkeypatch):
    monkeypatch.setattr(setup, "missing_dependencies", lambda _: ["PyOpenGL"])
    page = FakePage()
    with pytest.raises(RuntimeError, match=r"PyOpenGL.*flet-anim\[live2d\]"):
        await anim.setup_live2d(page)
    assert not page.dialogs


async def test_declined_and_failed_setups_return_false(home, monkeypatch):
    monkeypatch.setattr(setup, "missing_dependencies", lambda _: [])
    page = FakePage()
    build_runtime = AsyncMock(return_value="cmake: command not found")
    monkeypatch.setattr(setup, "_build", build_runtime)
    task = asyncio.create_task(anim.setup_live2d(page))
    await reach(lambda: page.updates)
    page.dialogs[0].actions[0].on_click(None)
    assert not await task and not license.accepted() and not page.dialogs
    build_runtime.assert_not_called()

    license.accept()
    for packaged in (False, True):
        executable = "/Applications/Demo.app/Demo" if packaged else "/usr/bin/python3.13"
        monkeypatch.setattr(sys, "executable", executable)
        page.updates = 0
        task = asyncio.create_task(anim.setup_live2d(page))
        await reach(lambda: page.dialogs and page.dialogs[0].actions)
        message = page.dialogs[0].content.controls[0].value
        assert ("developer" if packaged else "cmake") in message
        page.dialogs[0].actions[0].on_click(None)
        assert not await task and not page.dialogs
    assert build_runtime.await_count == 1
    page.web = True
    with pytest.raises(RuntimeError, match="server"):
        await anim.setup_live2d(page)


def test_runtime_status_names_the_missing_piece(tmp_path, home, monkeypatch):
    license.accept()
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


def test_build_problems_end_with_advice(tmp_path, home, monkeypatch, capsys):
    license.accept()
    with pytest.raises(SystemExit, match="There is no Cubism SDK at .*nowhere"):
        build.main(["--sdk", str(tmp_path / "nowhere")])

    monkeypatch.setattr("shutil.which", lambda _: None)
    with pytest.raises(SystemExit, match="Live2D runtime: CMake is missing. Install it"):
        build.main(["--sdk", str(tmp_path)])

    monkeypatch.setattr("shutil.which", lambda name: name)
    monkeypatch.setattr(build, "fetch", lambda *_: tmp_path / "framework.zip")
    with zipfile.ZipFile(tmp_path / "framework.zip", "w") as out:
        out.writestr("x/LICENSE.md", "terms")
    (tmp_path / "sdk").mkdir()
    (tmp_path / "web.zip").write_text("<html>Please sign in</html>")
    with zipfile.ZipFile(tmp_path / "other.zip", "w") as out:
        out.writestr("readme.txt", "another download")
    for name, message in (
        ("sdk", "Pass the Cubism SDK for Native"),
        ("other.zip", "Pass the Cubism SDK for Native"),
        ("web.zip", "web.zip is damaged or not a ZIP file"),
    ):
        with pytest.raises(SystemExit, match=message):
            build.main(["--sdk", str(tmp_path / name)])

    make_sdk(tmp_path / "sdk")
    failure = subprocess.CalledProcessError(1, "cmake")
    monkeypatch.setattr(subprocess, "run", Mock(side_effect=failure))
    with pytest.raises(SystemExit, match="Could not compile the Live2D bridge"):
        build.main(["--sdk", str(tmp_path / "sdk")])


def test_spine_build_problems_end_with_advice(tmp_path, monkeypatch):
    from flet_anim.spine import build as spine_build

    monkeypatch.setenv("FLET_SPINE_HOME", str(tmp_path / "home"))
    command = ["4.2", "--offline", "--cache", str(tmp_path)]
    monkeypatch.setattr("shutil.which", lambda _: None)
    with pytest.raises(SystemExit, match="Spine 4.2 runtime: CMake is missing"):
        spine_build.main(command)
    monkeypatch.setattr("shutil.which", lambda name: name)
    with pytest.raises(SystemExit, match="has not been downloaded yet"):
        spine_build.main(command)
