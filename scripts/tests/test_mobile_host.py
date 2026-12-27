"""Exercise embedded-host fallbacks without requiring a mobile SDK or device."""

import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import flet_anim as anim
from flet_anim import _python, inspection, pet
from flet_anim.live2d import setup


@pytest.mark.parametrize("platform,host", [("android", "Android"), ("ios", "iOS")])
async def test_embedded_native_checks_skip_builds_and_workers(monkeypatch, platform, host):
    monkeypatch.setenv("FLET_PLATFORM", platform)
    monkeypatch.setattr(setup, "_build", Mock(side_effect=AssertionError("build")))
    for kind in ("live2d", "spine", "lottie"):
        check = anim.check_backend(kind)
        assert host in check.message and check.status == "incompatible"
        assert check.code == "requires_desktop_worker" and "--web" in check.hint
        assert not anim.available(kind)
        session = anim.RenderSession(f"flet_anim.{kind}.probe", {}, 16, 16)
        with pytest.raises(anim.RenderError, match=host):
            async with session:
                pytest.fail("Started a desktop renderer on mobile")
        assert session.pid is None
    with pytest.raises(anim.RenderError, match=host):
        inspection._scan_native(30, "live2d")
    with pytest.raises(RuntimeError, match=host):
        await anim.setup_live2d(None)
    with pytest.raises(RuntimeError, match="Windows, macOS and Linux"):
        pet._desktop_page(None)


def test_python_host_signals(monkeypatch):
    monkeypatch.delenv("FLET_PLATFORM", raising=False)
    monkeypatch.setattr(
        _python, "sys", SimpleNamespace(platform="linux", getandroidapilevel=lambda: 34)
    )
    assert _python.mobile_host() == "Android"
    for platform, expected in (
        ("android", "Android"),
        ("ios", "iOS"),
        ("linux", None),
        ("darwin", None),
    ):
        monkeypatch.setattr(_python, "sys", SimpleNamespace(platform=platform))
        assert _python.mobile_host() == expected


def test_embedded_raster_and_inventory_without_multiprocessing(tmp_path):
    src = Path(anim.__file__).resolve().parents[1]
    env = dict(os.environ, FLET_PLATFORM="android")
    code = f"""
import asyncio, sys
sys.path.insert(0, {str(src)!r})
sys.modules['multiprocessing'] = None
sys.modules['multiprocessing.shared_memory'] = None
import flet_anim as anim
assert len(anim.inspect_model({str(anim.sample("spine"))!r}).bones) == 19
async def main():
    result = await anim.probe('gif', 'aseprite', 'dragonbones', 'spine')
    for kind in ['gif','aseprite','dragonbones']:
        assert result[kind]['status'] == 'rendered', result
    assert result['spine']['code'] == 'requires_desktop_worker'
asyncio.run(main())
"""
    subprocess.run(
        [sys.executable, "-I", "-X", "utf8", "-c", code],
        cwd=tmp_path,
        check=True,
        env=env,
        timeout=40,
    )
