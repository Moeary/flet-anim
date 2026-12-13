"""Play your own model. No sample assets, fixed action names or desktop pets."""

import argparse
import asyncio
from pathlib import Path

import flet as ft

import flet_anim as anim


async def show(page: ft.Page, path: Path, atlas: Path | None = None) -> None:
    model = await asyncio.to_thread(anim.Model.load, path, atlas=atlas)
    actions = await asyncio.to_thread(anim.list_actions, model)
    actor = model.player(width=360, height=360, loop=True, action=0 if actions else None)

    def choose(event) -> None:
        actor.play_action(int(event.control.value))

    menu = ft.Dropdown(
        label="Action",
        options=[ft.DropdownOption(key=str(item.index), text=item.label) for item in actions],
        value="0" if actions else None,
        disabled=True,
        on_select=choose,
        width=360,
    )

    def ready(event) -> None:
        menu.disabled = not actions
        menu.update()

    def failed(event) -> None:
        page.show_dialog(ft.SnackBar(ft.Text(event.data)))

    closing = False

    async def close(event) -> None:
        nonlocal closing
        if event.type == ft.WindowEventType.CLOSE and not closing:
            closing = True
            await anim.close_desktop(page, actor)

    page.window.prevent_close = True
    page.window.on_event = close
    actor.subscribe("ready", ready)
    actor.subscribe("error", failed)
    page.add(actor, menu, anim.AnimationTimeline(actor, width=360))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    parser.add_argument("--atlas", type=Path)
    args = parser.parse_args()

    async def main(page: ft.Page) -> None:
        await show(page, args.model, args.atlas)

    anim.run_desktop(main)
