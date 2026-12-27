"""Runtime selection and desktop wheel checks without SDKs or a compiler."""

import hashlib
import json
import shutil
import struct
import sys
import zipfile
from pathlib import Path
from unittest.mock import Mock

import pytest

import flet_anim as anim
from flet_anim import capabilities, examples, samples
from flet_anim.live2d import build, runtime, setup
from flet_anim.spine import platforms
from flet_anim.spine import runtime as spine

ROOT = Path(__file__).resolve().parents[2]


def test_wheel_first_unless_a_specific_location_is_requested(tmp_path, monkeypatch):
    for name in ("FLET_SPINE_HOME", "FLET_ANIM_LIVE2D_HOME", "FLET_ANIM_CUBISM_CORE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("PIXI_PROJECT_ROOT", str(tmp_path / "dev"))
    live, rigs = tmp_path / "cubism", tmp_path / "spine"
    monkeypatch.setattr(runtime, "_BUNDLED", live)
    monkeypatch.setattr(spine, "_BUNDLED", rigs)
    live.mkdir()
    rigs.mkdir()
    assert runtime.runtime_home() != runtime.runtime_dir() == live
    assert spine.runtime_home() != rigs
    assert spine.runtime_dir("4.2") == rigs / f"abi{spine.ABI}" / "4.2"
    bridge = runtime.bridge_library()
    bridge.parent.mkdir()
    bridge.touch()
    local = runtime.runtime_home() / runtime.CORE
    local.parent.mkdir(parents=True)
    local.touch()
    # Never silently pair half a desktop bundle with a different local Core.
    assert not runtime.runtime_installed() and runtime.core_library() is None
    (live / runtime.CORE).touch()
    assert runtime.require_core() == live / runtime.CORE and runtime.runtime_installed()
    monkeypatch.setenv("FLET_ANIM_CUBISM_CORE", str(local))
    assert runtime.require_core() == local
    assert runtime.require_core(live / runtime.CORE) == live / runtime.CORE
    monkeypatch.setenv("FLET_ANIM_CUBISM_CORE", str(tmp_path / "missing"))
    assert not runtime.runtime_installed()
    with pytest.raises(RuntimeError, match="Cubism Core"):
        runtime.require_core()
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path / "frozen"), raising=False)
    assert runtime.runtime_dir() == runtime.runtime_home() != live
    assert spine.runtime_dir("4.2").is_relative_to(tmp_path / "frozen")
    monkeypatch.setenv("FLET_SPINE_HOME", str(tmp_path / "explicit"))
    monkeypatch.setenv("FLET_ANIM_LIVE2D_HOME", str(tmp_path / "explicit"))
    assert runtime.runtime_dir() == tmp_path / "explicit"
    assert spine.runtime_dir("4.2").is_relative_to(tmp_path / "explicit")


async def test_damaged_bundle_does_not_trigger_an_unusable_build(tmp_path, monkeypatch):
    for name in ("FLET_SPINE_HOME", "FLET_ANIM_LIVE2D_HOME", "FLET_ANIM_CUBISM_CORE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(runtime, "_BUNDLED", tmp_path / "cubism")
    monkeypatch.setattr(spine, "_BUNDLED", tmp_path / "spine")
    monkeypatch.setattr(capabilities, "missing_dependencies", lambda _: ())
    monkeypatch.setattr(setup, "_build", Mock(side_effect=AssertionError("build")))
    assert "force-reinstall" in anim.check_backend("spine", family="4.2").hint
    assert "force-reinstall" in anim.check_backend("live2d").hint
    with pytest.raises(RuntimeError, match="force-reinstall"):
        await anim.setup_live2d(None)
    runtime.bridge_library().parent.mkdir(parents=True)
    runtime.bridge_library().write_bytes(b"invalid")
    (runtime.runtime_dir() / runtime.CORE).touch()
    with pytest.raises(RuntimeError, match="force-reinstall"):
        await anim.setup_live2d(None)
    monkeypatch.setenv("FLET_ANIM_CUBISM_CORE", str(tmp_path / "bad"))
    monkeypatch.setenv("FLET_ANIM_LIVE2D_HOME", str(tmp_path / "build"))
    with pytest.raises(RuntimeError, match="FLET_ANIM_CUBISM_CORE"):
        await anim.setup_live2d(None)


def test_embedded_samples_are_read_only_fallbacks(tmp_path, monkeypatch):
    local, embedded = tmp_path / "cache", tmp_path / "embedded"
    monkeypatch.delenv("FLET_ANIM_EXAMPLES", raising=False)
    monkeypatch.setattr(samples, "_BUNDLED", embedded)
    monkeypatch.setattr(samples, "examples_dir", lambda: local)
    monkeypatch.setattr(examples, "examples_dir", lambda: local)
    monkeypatch.setattr(examples, "_download", Mock(side_effect=AssertionError("network")))
    for name in examples._selection(tuple(samples.SAMPLES)):
        (embedded / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / "examples" / name, embedded / name)
    for key in samples.SAMPLES:
        assert anim.sample(key) == embedded / samples.SAMPLES[key]
        assert anim.example_status()["components"][key]["ready"]
        with pytest.raises(FileNotFoundError):
            anim.sample(key, root=local)
    assert not local.exists()
    assert not anim.example_status(root=local)["components"]["spine"]["ready"]
    anim.fetch_examples("spine", destination=local)
    assert anim.sample("spine").is_relative_to(local)
    assert not anim.example_status()["components"]["spine"]["bundled"]
    (embedded / samples.SAMPLES["gif"]).write_bytes(b"broken")
    assert not anim.example_status()["components"]["gif"]["ready"]
    with pytest.raises(ValueError, match="checksum"):
        anim.fetch_examples("gif", destination=local)
    monkeypatch.setenv("FLET_ANIM_EXAMPLES", str(tmp_path / "elsewhere"))
    with pytest.raises(FileNotFoundError):
        anim.sample("aseprite")


def test_read_universal_macos_core_for_selected_cpu(tmp_path):
    def thin(cpu, version):
        return (
            struct.pack("<8I", 0xFEEDFACF, cpu, 0, 6, 1, 24, 0, 0)
            + struct.pack("<6I", 0x32, 24, 1, version, 0, 0)
            + bytes(8)
        )

    path = tmp_path / "Core.dylib"
    intel, arm = 0x1000007, 0x100000C
    table = (
        struct.pack(">II", 0xCAFEBABE, 2)
        + struct.pack(">IIIII", intel, 0, 48, 64, 0)
        + struct.pack(">IIIII", arm, 0, 112, 64, 0)
    )
    path.write_bytes(table + thin(intel, 14 << 16) + thin(arm, 15 << 16 | 7 << 8))
    for arch, minimum in (("arm64", (15, 7, 0)), ("x86_64", (14, 0, 0))):
        platforms.check_library(path, "darwin", arch)
        assert platforms.macos_minimum(path, arch) == minimum
    for data in (table + thin(intel, 0), table + thin(intel, 0) * 2):
        path.write_bytes(data)
        with pytest.raises(RuntimeError, match="darwin/arm64"):
            platforms.check_library(path, "darwin", "arm64")
    truncated = bytearray(thin(intel, 14 << 16))
    struct.pack_into("<I", truncated, 20, 64)
    path.write_bytes(truncated)
    with pytest.raises(RuntimeError, match="beyond the current slice"):
        platforms.macos_minimum(path, "x86_64")


def test_wheel_sources_exclude_stray_sdk_headers_and_sample_code(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts/tools"))
    import check_pypi

    monkeypatch.setattr(check_pypi, "ROOT", tmp_path)
    src = tmp_path / "src/flet_anim"
    stray = ("live2d/native/Live2DCubismCore.h", "_samples/app.py", "_runtimes/tools.py")
    for name in (*stray, "live2d/runtime.py"):
        (src / name).parent.mkdir(parents=True, exist_ok=True)
        (src / name).touch()
    files = check_pypi.package_sources()
    assert "flet_anim/live2d/runtime.py" in files
    assert "flet_anim/live2d/native/bridge.cpp" in files
    assert all(f"flet_anim/{name}" not in files for name in stray)


def test_packager_requires_matching_notices_and_exact_core(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts/tools"))
    import build_desktop as desktop

    monkeypatch.setattr(desktop, "check_binary", lambda *_: None)
    monkeypatch.setenv("FLET_SPINE_HOME", str(tmp_path))
    monkeypatch.setenv("FLET_ANIM_LIVE2D_HOME", str(tmp_path))
    for family, (commit, digest) in spine.PINS.items():
        folder = spine.runtime_dir(family)
        folder.mkdir(parents=True)
        (folder / spine.LIBRARY).write_bytes(b"bridge")
        notice = folder / "LICENSE.spine-runtimes"
        notice.write_text("notice")
        record = platforms.bridge_record(
            desktop.PACKAGE / "spine/native", folder / spine.LIBRARY, {notice.name: notice}
        )
        (folder / "source.txt").write_text(
            f"https://github.com/EsotericSoftware/spine-runtimes/commit/{commit}\nSHA256 {digest}\n"
            + record
        )
    bridge = runtime.bridge_library()
    bridge.parent.mkdir(exist_ok=True)
    bridge.write_bytes(b"bridge")
    core = tmp_path / runtime.CORE
    core.write_bytes(b"core")
    license_file = tmp_path / "LICENSE.cubism-core.md"
    license_file.write_text("terms")
    (tmp_path / "LICENSE.cubism-framework.md").write_text("terms")
    (tmp_path / "secret.moc3").touch()
    (tmp_path / "Live2DCubismCore.h").touch()
    platform = next(build._candidates(sys.platform, platforms.architecture()))
    provenance = (
        f"https://github.com/Live2D/CubismNativeFramework/commit/{build.FRAMEWORK}\n"
        f"SHA256 {build.FRAMEWORK_SHA256}\n"
        f"Cubism Core dll/{platform}/{core.name} SHA256 {hashlib.sha256(b'core').hexdigest()}\n"
    )
    record = platforms.bridge_record(
        desktop.PACKAGE / "live2d/native",
        bridge,
        {
            "LICENSE.cubism-framework.md": tmp_path / "LICENSE.cubism-framework.md",
            license_file.name: license_file,
        },
    )
    source = tmp_path / "source.txt"
    source.write_text(provenance)
    with pytest.raises(ValueError, match="RedistributableFiles"):
        desktop.payload("test")
    source.write_text(provenance + "Listed in RedistributableFiles.txt: yes\n" + record)
    files = desktop.payload("test")
    assert core in files.values() and bridge in files.values()
    assert not any(name.endswith((".moc3", ".h")) for name in files)
    for name in (spine.LIBRARY, "LICENSE.spine-runtimes"):
        part = spine.runtime_dir("4.1") / name
        saved = part.read_bytes()
        part.write_bytes(b"stale")
        with pytest.raises(ValueError, match="Spine 4.1 provenance"):
            desktop.payload("test")
        part.write_bytes(saved)
    stale = source.read_text().replace("Bridge sources SHA256 ", "Bridge sources SHA256 0")
    source.write_text(stale)
    with pytest.raises(ValueError, match="Rebuild Live2D"):
        desktop.payload("test")
    source.write_text(provenance + "Listed in RedistributableFiles.txt: yes\n" + record)
    core.write_bytes(b"changed")
    with pytest.raises(ValueError, match="RedistributableFiles"):
        desktop.payload("test")
    core.write_bytes(b"core")
    license_file.unlink()
    with pytest.raises(ValueError, match="LICENSE.cubism-core"):
        desktop.payload("test")


@pytest.mark.parametrize(
    ("name", "wheel_tag", "core", "suffix"),
    [
        ("win_amd64", "win_amd64", "windows/x86_64/Live2DCubismCore.dll", ".dll"),
        ("linux_x86_64", "manylinux_2_28_x86_64", "linux/x86_64/libLive2DCubismCore.so", ".so"),
        (
            "linux_aarch64",
            "manylinux_2_28_aarch64",
            "experimental/linux/arm64/libLive2DCubismCore.so",
            ".so",
        ),
    ],
)
def test_cross_build_uses_target_core_and_tag(tmp_path, monkeypatch, name, wheel_tag, core, suffix):
    monkeypatch.syspath_prepend(str(ROOT / "scripts/tools"))
    import build_platforms as cross

    monkeypatch.setattr(cross, "OUTPUT", tmp_path)
    folder = tmp_path / "SDK/Core"
    for candidate in (
        "windows/x86_64/Live2DCubismCore.dll",
        "linux/x86_64/libLive2DCubismCore.so",
        "experimental/linux/arm64/libLive2DCubismCore.so",
        "macos/libLive2DCubismCore.dylib",
    ):
        path = folder / "dll" / candidate
        path.parent.mkdir(parents=True)
        path.write_bytes(b"Core")
    layout = cross.layout(name)
    target = layout.target
    assert layout.tag == f"py3-none-{wheel_tag}"
    assert layout.core == tmp_path / name / "cubism" / Path(core).name
    assert target.library("flet_spine") == "flet_spine" + suffix
    expected = folder / "dll" / core
    assert build.core_binary(folder, target.system, target.machine) == expected
    assert layout.runtime_name == f"cubism-{target.system}-{target.machine}"
    expected.unlink()
    with pytest.raises(ValueError, match="no shared Cubism Core"):
        build.core_binary(folder, target.system, target.machine)


def test_windows_interpreter_architecture_beats_hardware(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(platforms.platform, "machine", lambda: "ARM64")
    monkeypatch.setattr(platforms.sysconfig, "get_platform", lambda: "win-amd64")
    assert platforms.architecture() == "x86_64"
    assert platforms.native_tag() == "win_amd64"
    assert platforms.architecture("aarch64") == "arm64"
    for tag in ("win32", "win-arm64"):
        monkeypatch.setattr(platforms.sysconfig, "get_platform", lambda tag=tag: tag)
        with pytest.raises(RuntimeError, match="No native bundle"):
            platforms.native_tag()


@pytest.mark.parametrize(
    "report",
    [
        {"overall_tag": "linux_x86_64"},
        {"overall_tag": "manylinux_2_29_x86_64"},
        {"overall_tag": "manylinux_2_28_aarch64"},
        {"external_libs": ["libprivate.so"]},
        {"unsupported_isa": ["x86_64_v3"]},
    ],
)
def test_release_rejects_unportable_linux_binary(tmp_path, monkeypatch, report):
    monkeypatch.syspath_prepend(str(ROOT / "scripts/tools"))
    import build_desktop as desktop

    result = {"overall_tag": "manylinux_2_28_x86_64", "external_libs": [], "unsupported_isa": []}
    command = Mock(returncode=0, stdout=json.dumps(result))
    monkeypatch.setattr(desktop.subprocess, "run", Mock(return_value=command))
    wheel = tmp_path / "test-1-py3-none-manylinux_2_28_x86_64.whl"
    desktop.audit_linux(wheel)
    command.stdout = json.dumps(result | report)
    with pytest.raises(ValueError, match="Cannot ship"):
        desktop.audit_linux(wheel)


def test_build_paths_are_rejected_without_blocking_system_tempdir(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts/tools"))
    import build_desktop as desktop

    monkeypatch.setattr(platforms, "check_wheel_library", Mock())
    monkeypatch.setattr(desktop.tempfile, "gettempdir", lambda: "/tmp")
    layout = desktop.DesktopBuild(platforms.BuildTarget("linux", "x86_64"), tmp_path, tmp_path)
    binary = tmp_path / "lib.so"
    tag = "py3-none-linux_x86_64"
    binary.write_bytes(b"/tmp/runtime-cache")
    desktop.check_binary(binary, tag, layout)
    for directory in (ROOT.as_posix(), "/tmp/flet-spine-1234", "/tmp/flet-live2d-xyz"):
        binary.write_bytes(f"{directory}/bridge.cpp".encode())
        with pytest.raises(ValueError, match="Build machine path"):
            desktop.check_binary(binary, tag, layout)


def test_install_check_uses_interpreter_tags_and_skips_portable(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts/tools"))
    import check_desktop_wheel as check
    from packaging.tags import Tag

    tags = ["manylinux_2_36_x86_64", "manylinux_2_28_x86_64", "linux_x86_64", "any"]
    monkeypatch.setattr(check, "sys_tags", lambda: [Tag("py3", "none", p) for p in tags])
    base = f"flet_anim-{check.VERSION}-py3-none-"
    for tag in ("win_amd64", "manylinux_2_28_aarch64", "any"):
        (tmp_path / f"{base}{tag}.whl").touch()
    with pytest.raises(ValueError, match="No compatible"):
        check.compatible_wheel(tmp_path)
    for tag in ("linux_x86_64", "manylinux_2_28_x86_64"):
        expected = tmp_path / f"{base}{tag}.whl"
        expected.touch()
        assert check.compatible_wheel(tmp_path) == expected.resolve()


def test_release_rejects_stale_input_and_never_reuses_a_stage(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts/tools"))
    import check_platforms as checks

    wheel = tmp_path / "stale.whl"
    wheel.write_bytes(b"wrong bytes")
    wheel.with_suffix(".whl.sha256").write_text("outdated")
    monkeypatch.setattr(checks, "wheel_path", lambda build: wheel)
    with pytest.raises(ValueError, match="Checksum mismatch"):
        checks.verify("win_amd64")
    with pytest.raises(ValueError, match="new staging directory"):
        checks.check(["win_amd64"], tmp_path)
    assert wheel.read_bytes() == b"wrong bytes"


def test_linux_renderer_crash_hint(monkeypatch):
    from flet_anim.diagnostics import _failure_hint

    monkeypatch.setattr(sys, "platform", "linux")
    message = "Renderer stopped while playing p.json (SIGABRT)."
    for backend in ("live2d", "spine"):
        assert "GALLIUM_DRIVER=softpipe" in _failure_hint(backend, message, "4.2")
    assert "softpipe" not in _failure_hint("gif", message, "4.2")


def test_desktop_archive_contains_only_selected_wheels_and_guides(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts/tools"))
    import check_platforms as checks

    name = f"flet_anim-{anim.__version__}-py3-none-win_amd64.whl"
    selected = tmp_path / name
    selected.write_bytes(b"wheel")
    (tmp_path / "unrelated.whl").touch()
    (tmp_path / "private.moc3").touch()
    output = tmp_path / "desktop.zip"
    checks.bundle(output, [selected])
    with zipfile.ZipFile(output) as archive:
        assert set(archive.namelist()) == {
            name,
            "LICENSE",
            "THIRD_PARTY.md",
            "README.md",
            "SHA256SUMS",
        }
        readme = archive.read("README.md").decode()
        assert output.with_suffix(".md").read_bytes() == archive.read("README.md")
        assert f'--find-links=. "flet-anim=={anim.__version__}"' in readme
        assert "spine-editor-license" in readme and "live2d-proprietary-" in readme
        for line in archive.read("SHA256SUMS").decode().splitlines():
            checksum, file = line.split("  ", 1)
            assert hashlib.sha256(archive.read(file)).hexdigest() == checksum
    assert output.with_suffix(".zip.sha256").read_text() == (
        f"{hashlib.sha256(output.read_bytes()).hexdigest()}  {output.name}\n"
    )
    with pytest.raises(ValueError, match="new .zip path"):
        checks.bundle(output, [selected])
    stage = tmp_path / "stage"
    with pytest.raises(ValueError, match="outside"):
        checks.check(["win_amd64"], stage, stage / "invalid.zip")
