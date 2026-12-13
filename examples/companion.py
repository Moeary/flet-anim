"""A small standalone Flet app using only the public flet_anim package."""

import argparse
from pathlib import Path

import flet as ft

import flet_anim as anim


def main(page: ft.Page, source: Path | None = None) -> None:
    page.title = "FletAnim · 桌面伙伴"
    page.window.width, page.window.height = 540, 800
    page.window.min_width, page.window.min_height = 390, 550
    page.theme_mode = ft.ThemeMode.DARK
    page.dark_theme = ft.Theme(color_scheme_seed="#62DEC9")
    page.padding = 24
    page.scroll = ft.ScrollMode.AUTO
    page.horizontal_alignment = ft.CrossAxisAlignment.CENTER

    actor: anim.Spine | anim.Live2D | anim.Aseprite
    if source is not None:
        actor = anim.Model.load(source).player(width=300, height=300)
    elif anim.available("spine", family="4.2"):
        actor = anim.Spine(anim.sample(root=Path(__file__).parent), width=300, height=300)
    else:
        actor = anim.Aseprite(
            anim.sample("aseprite", root=Path(__file__).parent), width=300, height=300
        )

    pets = anim.PetManager(page)
    dock = anim.PetController(pets, language="zh", compact=True)
    motions = anim.MotionPlayer(actor, language="zh", label="动作", expand=True)
    skins = anim.SkinSelector(
        actor, language="zh", label="外观", expand=True, visible=isinstance(actor, anim.ModelView)
    )
    status = ft.Text("正在载入…", size=13)
    button = ft.FilledButton("召唤到桌面", icon=ft.Icons.PETS_ROUNDED, disabled=True)

    def ready(event) -> None:
        status.value = Path(actor.src).name
        if isinstance(actor, anim.ModelView) and actor.actions:
            actions = actor.actions
            actor.behavior.idle(actions[0])
            if len(actions) > 1:
                actor.behavior.random_motion(*actions[1:], interval=(15, 45))
                actor.on_tap("*", motion=actions[1])
        button.disabled = False
        page.update()

    def failed(event) -> None:
        status.value = str(event.data)
        page.update()

    async def show(event) -> None:
        if button.disabled:
            return
        button.disabled = True
        page.update()
        try:
            if "伙伴" in pets:
                await pets["伙伴"].recover()
            elif isinstance(actor, (anim.Live2D, anim.Spine)):
                await pets.summon("伙伴", actor)
            else:
                await pets.summon("伙伴", actor.src, width=240, height=240, tag=motions.selection)
            dock.refresh()
        except (OSError, ValueError, RuntimeError) as exc:
            status.value = str(exc)
        finally:
            button.disabled = False
            page.update()

    async def close(event) -> None:
        if event.type == ft.WindowEventType.CLOSE and not pets.closed:
            try:
                await pets.close()
                page.controls.clear()
                page.update()
                await actor.wait_closed()
            finally:
                await page.window.destroy()

    actor.subscribe("ready", ready)
    actor.subscribe("error", failed)
    button.on_click = show
    page.window.prevent_close = True
    page.window.on_event = close
    page.add(
        ft.Text("桌面伙伴", size=22, weight=ft.FontWeight.BOLD),
        actor,
        anim.AnimationTimeline(actor),
        ft.Row([motions, skins]),
        anim.ParameterEditor(actor, language="zh")
        if isinstance(actor, anim.Live2D)
        else ft.Container(),
        status,
        button,
        dock,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path, nargs="?")
    args = parser.parse_args()
    anim.run_desktop(lambda page: main(page, args.model))
