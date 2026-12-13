"""Application-facing Flet controls and file selection races."""

import asyncio
import threading

import flet as ft
import pytest

import flet_anim as anim
from examples.make_sample import generate


async def test_model_browser_deduplicates_and_keeps_current_selection(tmp_path):
    picker = anim.ModelBrowser({"Lumi": anim.sample()})
    assert isinstance(picker, ft.Dropdown)
    with pytest.raises(ValueError, match="Select"):
        await picker.validate_selected()
    picker.select_path(anim.sample())
    assert (await picker.validate_selected()).ok
    left = generate(tmp_path / "first")
    right = generate(tmp_path / "second")
    models = await picker.scan(tmp_path)
    assert len(models) == 2 and picker.selected_path == anim.sample()
    assert len(picker.paths) == 3 and len(picker.options) == 3
    picker.set_models((*models, *models))
    picker.select_path(right)
    assert picker.selected_model.path == right and picker.selected_path == right
    picker.set_models([entry for entry in models if entry.path == left])
    assert picker.selected_path is None
    assert left in picker.paths.values()
    with pytest.raises(TypeError):
        picker.paths["x"] = right
    picker.set_models([])
    assert list(picker.paths) == ["Lumi"]


async def test_old_directory_scan_cannot_overwrite_newer_selection(monkeypatch, tmp_path):
    from flet_anim import browser

    picker = anim.ModelBrowser()
    assert picker.disabled
    first = threading.Event()
    release = threading.Event()

    def find(folder, **options):
        if folder == "slow":
            first.set()
            release.wait(4)
        return (anim.ModelFile(tmp_path / folder, "spine", "spine-json"),)

    monkeypatch.setattr(browser, "find_models", find)
    slow = asyncio.create_task(picker.scan("slow"))
    try:
        assert await asyncio.to_thread(first.wait, 2)
        current = await picker.scan("current")
    finally:
        release.set()
    assert not await slow
    assert list(picker.paths.values()) == [current[0].path] and not picker.disabled
