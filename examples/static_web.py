"""A Flet page for Pyodide. Run scripts/tools/build_static.py on the native host first."""

import asyncio
import json
from pathlib import Path

import flet as ft

import flet_anim as anim

BASE = Path(__file__).parent
PANEL = "#142134"
MUTED = "#AEC1DA"
MINT = "#78E7D0"


async def main(page: ft.Page):
    page.title = "FletAnim · Static preview"
    page.theme_mode = ft.ThemeMode.DARK
    page.dark_theme = ft.Theme(color_scheme_seed=MINT)
    page.bgcolor = "#0C1421"
    page.padding = 18
    page.scroll = ft.ScrollMode.AUTO
    page.horizontal_alignment = ft.CrossAxisAlignment.CENTER
    player = anim.AnimatedImage(BASE / "preview.webp", width=352, height=352, fps=24)
    current = ft.Text("Drag to scrub the pre-rendered loop.", color=MUTED, size=13)
    progress = ft.Slider(min=0, max=1, value=0, expand=True)

    async def track():
        while player.mounted:
            if not player.paused and page.app_visible and player.duration:
                progress.value = player.progress
                current.value = f"{player.current_time:.2f} s / {player.duration:.2f} s"
                progress.update()
                current.update()
            await asyncio.sleep(0.12)

    async def toggle(e):
        if player.paused:
            player.play()
        else:
            player.pause()
        play.content = "Play" if player.paused else "Pause"
        play.icon = ft.Icons.PLAY_ARROW_ROUNDED if player.paused else ft.Icons.PAUSE_ROUNDED

    async def scrub(e):
        if not player.duration:
            return
        if not player.paused:
            await toggle(e)
        position = min(float(e.control.value) * player.duration, max(0, player.duration - 0.001))
        player.seek(position)
        current.value = f"{position:.2f} s / {player.duration:.2f} s"

    async def restart(e):
        player.restart()
        progress.value = 0
        play.content = "Pause"
        play.icon = ft.Icons.PAUSE_ROUNDED
        current.value = "Drag to scrub the pre-rendered loop."

    play = ft.FilledButton("Pause", icon=ft.Icons.PAUSE_ROUNDED, on_click=toggle)
    progress.on_change = scrub
    stage = ft.Column(
        [
            ft.Text("Animation preview", size=19, weight=ft.FontWeight.W_600),
            ft.Text("Animated WebP  ·  Local playback", color=MUTED, size=13),
            ft.Container(
                player,
                height=352,
                alignment=ft.Alignment.CENTER,
                border_radius=14,
                gradient=ft.RadialGradient(
                    center=ft.Alignment.CENTER, radius=0.86, colors=["#1F4B55", "#0F1B2C"]
                ),
            ),
            ft.Row(
                [
                    play,
                    progress,
                    ft.IconButton(
                        icon=ft.Icons.REPLAY_ROUNDED, tooltip="Restart", on_click=restart
                    ),
                ]
            ),
            current,
        ],
        spacing=14,
    )
    bp = ft.ResponsiveRowBreakpoint

    def card(content, span):
        return ft.Container(
            content,
            col={bp.XS: 12, bp.MD: span},
            bgcolor=PANEL,
            height=572,
            border_radius=20,
            border=ft.Border.all(1, "#263950"),
            padding=18,
        )

    inventory = BASE / "structure.json"
    cards = [card(stage, 7 if inventory.is_file() else 12)]
    if inventory.is_file():
        model = anim.ModelStructure.from_dict(json.loads(inventory.read_text(encoding="utf8")))
        panel = anim.ModelInspector(model, expand=True)
        cards.append(
            card(
                ft.Column(
                    [
                        ft.Text("Inspector", size=19, weight=ft.FontWeight.W_600),
                        ft.Text(
                            "Read-only snapshot  ·  Search names and IDs", color=MUTED, size=13
                        ),
                        panel,
                    ],
                    spacing=6,
                ),
                5,
            )
        )
    header = ft.Row(
        [
            ft.Icon(ft.Icons.VIEW_IN_AR_ROUNDED, color=MINT, size=30),
            ft.Text("FletAnim", size=24, weight=ft.FontWeight.W_600),
            ft.Text("Static preview", color=MUTED, size=16, expand=True),
        ],
        spacing=12,
    )
    page.add(
        ft.Container(
            ft.Column([header, ft.ResponsiveRow(cards, spacing=16, run_spacing=16)], spacing=18),
            width=1000,
        )
    )
    page.run_task(track)


if __name__ == "__main__":
    ft.run(main)
