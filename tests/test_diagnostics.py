"""Machine-readable output and repair paths, with no dependency on private assets."""

import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

import flet_anim as anim
from flet_anim import capabilities
from flet_anim.live2d import runtime as live


def cli(*args, env=None):
    return subprocess.run(
        [sys.executable, "-m", "flet_anim", *args],
        env=env,
        capture_output=True,
        check=False,
        timeout=90,
    )


def test_strict_targets_only_requested_backends():
    result = cli(
        "doctor", "--backend", "gif", "--backend", "sequence", "--backend", "gif", "--strict"
    )
    report = json.loads(result.stdout)
    assert result.returncode == 0, result.stderr
    assert list(report["checks"]) == list(report["probes"]) == ["gif", "sequence"]
    assert all(v["status"] == "rendered" for v in report["probes"].values())


def test_failure_is_json_and_does_not_stop_other_probes(tmp_path):
    env = dict(os.environ, FLET_SPINE_HOME=str(tmp_path))
    result = cli("doctor", "--strict", "--backend", "spine", "--backend", "aseprite", env=env)
    report = json.loads(result.stdout)
    assert result.returncode == 1 and not report["backend_dependencies"]["spine"]
    failure = report["probes"]["spine"]
    assert failure["status"] == "missing"
    assert "build-spine 4.2" in failure["hint"] or "flet-anim[spine]" in failure["hint"]
    assert report["probes"]["aseprite"]["status"] == "rendered"


def test_live2d_stdout_is_parseable_even_with_native_diagnostics():
    result = cli("doctor", "--probe", "--backend", "live2d")
    assert result.returncode == 0 and result.stdout.startswith(b"{")
    report = json.loads(result.stdout)
    check = report["probes"]["live2d"]
    if check["status"] == "initialized":
        assert check["model_tested"] is False
    else:
        assert check["hint"] and check["message"]


def test_mac_stock_install_has_actionable_status(monkeypatch):
    monkeypatch.setattr(live, "sys", SimpleNamespace(platform="darwin"))
    monkeypatch.setattr(live, "platform", SimpleNamespace(machine=lambda: "arm64"))
    monkeypatch.setattr(live, "sdk_installed", lambda: True)
    monkeypatch.setattr(live, "local_package", lambda: None)
    monkeypatch.setattr(capabilities, "missing_dependencies", lambda _: ())
    monkeypatch.setattr(capabilities.metadata, "version", lambda _: "1.1.1")
    monkeypatch.delenv("FLET_ANIM_LIVE2D_STOCK", raising=False)
    assert not anim.available("live2d")
    issue = anim.check_backend("live2d")
    assert issue.code == "live2d_local_build_required"
    assert issue.hint == "python -m flet_anim build-live2d"
    monkeypatch.setattr(live, "local_package", lambda: Path("local"))
    assert anim.available("live2d")


def test_spine_corrupt_runtime_detected_without_loading(monkeypatch, tmp_path):
    from flet_anim.spine.runtime import ABI, LIBRARY

    monkeypatch.setenv("FLET_SPINE_HOME", str(tmp_path))
    monkeypatch.setattr(capabilities, "missing_dependencies", lambda _: ())
    path = tmp_path / f"abi{ABI}" / "4.1" / LIBRARY
    path.parent.mkdir(parents=True)
    path.write_bytes(b"invalid")
    assert not anim.available("spine", family="4.1")
    assert anim.check_backend("spine", family="4.1").code == "spine_binary_invalid"
    assert anim.check_backend("spine", family="4.0").code == "spine_runtime_missing"
    with pytest.raises(ValueError):
        anim.available("gif", family="4.1")


async def test_single_family_probe():
    if not anim.available("spine", family="3.8"):
        pytest.skip("No Spine 3.8 installation")
    result = (await anim.probe("spine", family="3.8"))["spine"]
    assert result["status"] == "rendered" and result["family"] == "3.8"
    assert result["source_kind"] == "generated"


async def test_backend_selection_and_probe_failures(monkeypatch):
    from flet_anim import diagnostics

    with pytest.raises(ValueError):
        await anim.probe("unknown")
    with pytest.raises(ValueError):
        await anim.probe("gif", timeout=0)

    async def fake(kind, family, timeout):
        if kind == "live2d":
            raise RuntimeError("GLFW display unavailable")
        if kind == "webp":
            raise OSError("No space left on device")
        if kind in {"apng", "lottie", "rive"}:
            raise RuntimeError("Missing or unchanged diagnostic pixels")
        return {"status": "rendered"}

    monkeypatch.setattr(diagnostics, "_probe_one", fake)
    result = await anim.probe("live2d", "webp", "apng", "lottie", "rive", "gif")
    assert "temporary directory" in result["webp"]["hint"]
    assert "Pillow" in result["apng"]["hint"]
    assert "rlottie-python" in result["lottie"]["hint"]
    assert "FLET_VIEW_PATH" in result["rive"]["hint"]
    assert "bundled sample" not in str(result)
    assert result["live2d"]["status"] == "error" and result["live2d"]["hint"]
    assert result["gif"]["status"] == "rendered"


def test_damaged_rive_dependency_has_a_separate_issue(monkeypatch):
    class Incomplete:
        files = ()
        version = "1.1.4"

    monkeypatch.setattr(capabilities.metadata, "distribution", lambda _: Incomplete())
    status = anim.check_backend("rive")
    assert status.code == "rive_extension_damaged"
    assert "--force-reinstall" in status.hint and "flet-rive==1.1.4" in status.hint


async def test_rive_probe_distinguishes_selected_client(monkeypatch, tmp_path):
    pytest.importorskip("flet_desktop.extensions")
    monkeypatch.setenv("FLET_VIEW_PATH", str(tmp_path))
    monkeypatch.setattr(
        capabilities,
        "_rive_check",
        lambda: anim.BackendCheck("rive", "ready", "extension_installed"),
    )
    snapshot = tmp_path / "lib/libapp.so"
    snapshot.parent.mkdir()
    snapshot.write_bytes(b"package:flet/flet.dart")
    missing = (await anim.probe("rive"))["rive"]
    assert missing["code"] == "rive_client_missing_extension"
    assert missing["client_has_extension"] is False
    snapshot.write_bytes(b"package:flet/flet.dart\0package:flet_rive/flet_rive.dart")
    installed = (await anim.probe("rive"))["rive"]
    assert installed["status"] == "installed" and installed["client_has_extension"] is True
    assert installed["client_tested"] is False
