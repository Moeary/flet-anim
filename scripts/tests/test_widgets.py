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


def test_spine_pickers_and_unavailable_choices():
    actor = anim.Spine(anim.sample(), autoplay=False)
    motions = anim.MotionPlayer(actor)
    skins = anim.SkinSelector(actor)
    assert motions.disabled and skins.disabled
    actor._info = {"animations": {"idle": 3.2, "wave": 1}, "skins": ["default", "peach"]}
    actor._state = {"skin": "peach", "animation": "idle"}
    motions.refresh()
    skins.refresh()
    assert motions.choices == ("idle", "wave") and skins.selection == "peach"
    motions.select("wave")
    skins.select("default")
    assert actor.paused and actor._take_commands() == [
        ("animation", "wave", True),
        ("skin", "default"),
    ]
    motions.play_once("wave")
    assert not actor.paused
    with pytest.raises(ValueError):
        motions.select(None)
    with pytest.raises(ValueError):
        skins.select("bogus")
    motions.bind(None)
    assert motions.disabled and not motions.choices


def test_live_editor_owns_only_selected_parameter():
    actor = anim.Live2D("actor.model3.json")
    actor._info = {
        "parameters": {"Turn": [-20, 20, 1], "Jaw": [0, 1, 0.3]},
        "expressions": ["none", "Smile"],
        "motions": {"Idle": 1, "Tap": 2},
    }
    editor = anim.ParameterEditor(actor)
    editor.select("Jaw")
    editor.set_value(4)
    editor.select("Turn")
    editor.set_value(-2)
    editor.select("Jaw")
    assert editor.value == 1
    editor.set_value(None)
    assert editor.value == 0.3
    assert actor._take_commands() == [("parameter", "Turn", -2), ("parameter", "Jaw", None)]
    with pytest.raises(ValueError):
        editor.set_value(float("nan"))
    with pytest.raises(KeyError):
        editor.select("missing")
    motions = anim.MotionPlayer(actor)
    motions.select("Idle")
    motions.select(None)
    motions.play_once(("Tap", 1))
    skins = anim.SkinSelector(actor)
    skins.select("none")
    assert skins.selection == "none"
    skins.select(None)
    assert skins.selection is None
    assert actor._take_commands() == [
        ("motion", "Idle", 0, True),
        ("stop_motion",),
        ("one_shot", "Tap", 1, None),
        ("expression", "none"),
        ("expression", None),
    ]
    editor.bind(None)
    assert not editor.parameters and editor.disabled and editor.value is None


async def test_live_parameter_input_holds_exact_values_without_freezing_an_unedited_field():
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    actor = anim.Live2D("actor.model3.json")
    actor._info = {
        "parameters": {"AngleX": [-30, 30, 0], "Jaw": [0, 1, 0]},
        "structure": {"parameters": [{"id": "AngleX", "name": "Head"}]},
    }
    actor._count = 1
    actor.get_parameters = AsyncMock(return_value={"AngleX": 0.5})
    actor.set_parameter("Jaw", 0.2)
    editor = anim.ParameterEditor(actor)
    assert editor.held == {"Jaw": 0.2}
    assert editor._names.options[0].text == "Head · AngleX"
    await editor.refresh_pose()
    await editor.refresh_pose()
    assert actor.get_parameters.await_count == 1
    assert editor.value == 0.5
    event = SimpleNamespace(control=editor._number)
    editor._focus(event)
    actor._count += 1
    actor.get_parameters.return_value = {"AngleX": -5.2}
    await editor.refresh_pose()
    assert editor._number.value == "0.5"
    editor._commit(event)
    assert editor.value == -5.2 and "AngleX" not in editor.held
    for text in ("inf", "NaN", "-33", "bad", ""):
        editor._focus(event)
        editor._number.value = text
        editor._commit(event)
        assert editor._number.value == "-5.2" and editor.held == {"Jaw": 0.2}
    editor._focus(event)
    editor._number.value = "-2.123456"
    editor._commit(event)
    assert editor.held == {"Jaw": 0.2, "AngleX": -2.123456}
    actor.offset_parameter("Jaw", 0.3)
    editor.release_all()
    assert editor.held == {}
    assert actor._changes() == [("offset", "Jaw", 0.3)]


def test_release_all_includes_holds_sent_between_samples():
    actor = anim.Live2D("actor.model3.json")
    actor._info = {"parameters": {"Jaw": [0, 1, 0]}}
    editor = anim.ParameterEditor(actor)
    actor.set_lip_sync(0.4)
    actor.set_parameter("Jaw", 0.75)
    editor.release_all()
    assert actor._changes() == [("lip_sync", 0.4)]


def test_timeline_ignores_stale_scrubs_and_excludes_wrapped_endpoint():
    from types import SimpleNamespace

    actor = anim.Spine(anim.sample())
    timeline = anim.AnimationTimeline(actor)
    assert not timeline.visible
    actor._state = {"animation": "idle", "time": 0.5, "duration": 2}
    timeline.refresh()
    assert timeline.progress == 0.25
    timeline.seek(1)
    assert 1.99 < actor._take_commands()[0][1] < 2
    event = SimpleNamespace(control=SimpleNamespace(value=0.8))
    timeline._begin(event)
    actor._state["animation"] = "wave"
    timeline._end(event)
    assert actor.paused
    assert not actor._take_commands()
    timeline._begin(event)
    timeline._end(event)
    assert actor._take_commands() == [("seek", 1.6)]
    with pytest.raises(ValueError):
        timeline.seek(1.1)
    timeline.bind(anim.Live2D("actor.model3.json"))
    assert not timeline.visible
    with pytest.raises(RuntimeError):
        timeline.seek(0.25)


@pytest.mark.parametrize("paused", [False, True])
def test_live_scrub_previews_while_dragging_and_always_sends_final_time(paused):
    from types import SimpleNamespace

    actor = anim.Live2D("actor.model3.json", autoplay=not paused)
    actor._state = {"motion": ["Idle", 0], "duration": 4, "time": 0.2}
    timeline = anim.AnimationTimeline(actor)
    event = SimpleNamespace(control=SimpleNamespace(value=0.75))
    timeline._begin(event)
    assert actor.paused
    timeline._scrub(event)
    assert timeline._position.value == "3.00 / 4.00 s"
    assert actor._take_commands() == [("seek", 3.0)]
    event.control.value = 0.25
    timeline._next_sample = float("inf")
    timeline._scrub(event)
    assert not actor._take_commands()
    timeline._end(event)
    assert actor._take_commands() == [("seek", 1.0)]
    assert actor.paused == paused
    timeline._begin(event)
    timeline.bind(None)
    assert actor.paused == paused


def test_live_scrub_opt_out_and_coalescing_preserve_command_order():
    actor = anim.Live2D("actor.model3.json")
    actor._state = {"motion": ["Idle", 0], "duration": 4}
    timeline = anim.AnimationTimeline(actor, live_scrub=False)
    timeline._begin(None)
    assert not actor.paused and timeline._slider.on_change is None
    actor.seek(0.1)
    actor.seek(0.2)
    actor.set_expression("Smile")
    actor.seek(0.3)
    actor.seek(0.4)
    assert actor._take_commands() == [("seek", 0.2), ("expression", "Smile"), ("seek", 0.4)]


def test_step_during_scrub_stays_paused_at_the_requested_frame():
    from types import SimpleNamespace

    actor = anim.Live2D("actor.model3.json")
    actor._state = {"motion": ["Idle", 0], "duration": 4, "time": 0.5}
    timeline = anim.AnimationTimeline(actor)
    event = SimpleNamespace(control=SimpleNamespace(value=0.75))
    timeline._begin(event)
    timeline._scrub(event)
    target = timeline.step(1, fps=24)
    timeline._end(event)
    assert actor.paused
    assert target == pytest.approx(3 + 1 / 24)
    assert actor._take_commands() == [("seek", target)]
    assert timeline.cursor_time == target
    assert timeline.progress == target / 4
    actor._count += 1
    actor._state["time"] = 3.5
    assert timeline.cursor_time == 3.5


async def test_widget_subscriptions_rebind_and_release(monkeypatch):
    from flet_anim.core.view import _emit

    first, second = (anim.Spine(anim.sample()) for _ in range(2))
    picker = anim.MotionPlayer(first)
    monkeypatch.setattr(picker, "update", lambda: None)
    for _ in range(3):
        picker._binding.mount()
        assert len(first._listeners["ready"]) == 1
        first._info = {"animations": {"idle": 3.2}}
        await _emit(None, first, first.info, "ready")
        assert picker.choices == ("idle",)
        picker.bind(second)
        assert not first._listeners["ready"]
        second._info = {"animations": {"wave": 0.25}}
        await _emit(None, second, second.info, "ready")
        assert picker.choices == ("wave",)
        picker._binding.unmount()
        assert not any(second._listeners.values())
        picker.bind(first)


def test_rebinding_live2d_refreshes_labels_even_with_identical_group_indices():
    first, second = anim.Live2D("one.model3.json"), anim.Live2D("two.model3.json")
    for player, name in ((first, "Wave"), (second, "Smile")):
        player._info = {"motions": {"Tap": 1}, "motion_labels": {"Tap": [name]}}
        player._state = {"motion": ("Tap", 0)}
    picker = anim.MotionPlayer(first)
    assert picker.options[-1].text == "Tap[0] · Wave"
    picker.bind(second)
    assert picker.options[-1].text == "Tap[0] · Smile"
    assert picker.selection == ("Tap", 0)
