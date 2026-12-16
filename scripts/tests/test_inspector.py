"""The model panel connected to a player, without a window."""

import asyncio
import os
from types import SimpleNamespace

import pytest

import flet_anim as anim

MODEL = os.getenv("LIVE2D_MODEL")


def details(panel):
    return str(panel._detail.value)


@pytest.mark.parametrize("kind", ["spine", "live2d"])
@pytest.mark.parametrize("language", ["en", "zh"])
async def test_every_button_of_a_connected_panel(open_stage, kind, language):
    if not anim.available(kind) or (kind == "live2d" and not MODEL):
        pytest.skip(f"Needs the {kind} runtime and a model")
    if kind == "spine":
        player = anim.Spine(anim.sample(), width=80, height=80)
    else:
        player = anim.Live2D(MODEL, width=80, height=80)
    panel = anim.ModelInspector(language=language)
    ready = asyncio.Event()

    def on_ready(event):
        panel.on_ready(event)
        ready.set()

    player.subscribe("ready", on_ready)
    stage = await open_stage(player)
    stage.show()
    await asyncio.wait_for(ready.wait(), 30)
    groups = {row.kind for row in panel.rows}
    assert groups <= {"bone", "slot", "part", "artmesh"} and len(groups) == 2
    assert str(len(player.structure.layers)) in details(panel)

    # The rows themselves are the buttons.
    row = panel.rows[0]
    panel._rows.controls[0].on_click(None)
    assert panel.selection == row and panel._actions.visible
    hidden = "hidden_bones" if kind == "spine" else "hidden_parts"
    for expected in (True, False):
        before = panel._visibility.content
        await panel._toggle_visibility(None)
        assert (row.id in player.state.get(hidden, ())) is expected
        assert panel._visibility.content != before

    await panel._toggle_visibility(None)
    await panel._restore(None)
    assert not player.state.get(hidden)

    await panel._refresh(None)
    panel.set_mode("layers")
    for layer in panel.rows[:20]:
        panel.select_layer(layer.id)
        assert details(panel)
    if kind == "spine":
        await panel._toggle_visibility(None)
        assert panel.selection.id in player.state["direct_hidden_slots"]
        await panel.refresh_pose()
        panel.select_bone(player.structure.bones[-1].name)
        assert "px" in details(panel)
    else:
        assert not panel._actions.visible
        panel.select_part(player.structure.parts[-1].id)
    assert panel._mode == "tree"

    panel.on_hit(SimpleNamespace(control=player, data={}))
    assert panel.selection is None
    panel.search("no such name")
    assert panel.rows == () and len(panel._rows.controls) == 1
    assert not stage.errors

    # A player that has left the page explains why nothing happens.
    panel.search("")
    panel._rows.controls[0].on_click(None)
    await stage.unmount()
    await panel._toggle_visibility(None)
    assert "Mount the player" in details(panel)
    panel.clear_selection()
    await panel.refresh_pose()
    assert details(panel)
    panel.bind(None)
    assert panel.rows == () and not panel._snapshot.visible
