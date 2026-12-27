"""A single local animation, with a separate player for each browser page."""

import sys

import flet as ft
from PIL import features

from .core import AnimationView
from .player import Player
from .widgets import AnimationTimeline, MotionPlayer, SkinSelector

_MINT = "#73E3CB"


class BrowserPreview:
    def __init__(self, page: ft.Page, source, kind, options):
        self.page = page
        page.title = "FletAnim"
        page.theme_mode = ft.ThemeMode.DARK
        page.dark_theme = ft.Theme(color_scheme_seed=_MINT)
        page.bgcolor = "#09141F"
        page.padding = 16
        page.scroll = ft.ScrollMode.AUTO
        page.horizontal_alignment = ft.CrossAxisAlignment.CENTER
        self.notice = ft.Text("Loading…", size=14, color="#B6CCD9")
        actor = Player(
            source,
            kind=kind,
            width=416,
            height=416,
            fps=24,
            web_format="webp" if features.check("webp") else "png",
            on_ready=self._ready,
            on_error=self._error,
            **options,
        )
        if not isinstance(actor, AnimationView):
            raise ValueError("Browser preview needs an offscreen player")
        self.player = actor
        self.motion = MotionPlayer(actor, label="Motion")
        self.appearance = SkinSelector(actor, label="Expression" if kind == "live2d" else "Skin")
        for picker in (self.motion, self.appearance):
            picker.dense = picker.visible = False
            picker.border_color = "#416075"
            picker.border_radius = 12
            picker.menu_height = 248
        self.toggle = ft.FilledButton(
            "Pause",
            icon=ft.Icons.PAUSE_ROUNDED,
            on_click=self._toggle,
            height=48,
            expand=True,
            color="#082D35",
            bgcolor=_MINT,
            disabled=True,
        )
        self.restart = ft.IconButton(
            icon=ft.Icons.REPLAY_ROUNDED,
            tooltip="Restart",
            on_click=self._restart,
            width=48,
            height=48,
            bgcolor="#20384B",
            icon_color="#DFEFF4",
            disabled=True,
        )
        bp = ft.ResponsiveRowBreakpoint
        self.stage = ft.Container(
            actor,
            col={bp.XS: 12, bp.SM: 7},
            alignment=ft.Alignment.CENTER,
            border_radius=24,
            clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
            gradient=ft.RadialGradient(
                center=ft.Alignment(0, -0.25), radius=0.86, colors=["#205162", "#102437"]
            ),
        )
        controls = ft.Column(
            [
                self.notice,
                AnimationTimeline(actor, color=_MINT, live_scrub=False),
                ft.Row([self.toggle, self.restart], spacing=12),
                self.motion,
                self.appearance,
            ],
            col={bp.XS: 12, bp.SM: 5},
            spacing=18,
            horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
        )
        header = ft.Row(
            [
                ft.Icon(ft.Icons.WAVES_ROUNDED, color=_MINT, size=28),
                ft.Text("FletAnim", size=21, weight=ft.FontWeight.W_600, expand=True),
                ft.Text(kind.upper(), size=12, color=_MINT, weight=ft.FontWeight.W_600),
            ]
        )
        self._layout()
        page.on_resize = self._resize
        page.add(
            ft.SafeArea(
                ft.Container(
                    ft.Column(
                        [
                            header,
                            ft.ResponsiveRow(
                                [self.stage, controls],
                                spacing=24,
                                run_spacing=24,
                                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                            ),
                        ],
                        spacing=20,
                    ),
                    width=840,
                )
            )
        )

    def _layout(self):
        # Keep the square artwork within both the row and the visible height.
        width = min(840, (self.page.width or 390) - 32)
        stacked = width < 576
        stage = width if stacked else (width + 24) * 7 / 12 - 24
        panel = width if stacked else width - 24 - stage
        space = (self.page.height or 840) - (342 if stacked else 92)
        self.stage.height = max(196, min(stage, space))
        self.motion.width = self.appearance.width = max(100, panel)

    def _resize(self, event):
        self._layout()
        self.page.update()

    def _ready(self, event):
        self.toggle.disabled = self.restart.disabled = False
        self.notice.visible = False
        for picker in (self.motion, self.appearance):
            picker.refresh()
            picker.visible = bool(picker.choices)
        self.page.update()

    def _error(self, event):
        print(f"Browser preview failed: {event.data}", file=sys.stderr)
        # Only the person at the host should see file paths and SDK errors.
        self.notice.value = "Could not play this file. Check the host terminal."
        self.notice.visible = True
        self.toggle.disabled = self.restart.disabled = True
        self.page.update()

    def _sync(self):
        paused = self.player.paused
        self.toggle.content = "Play" if paused else "Pause"
        self.toggle.icon = ft.Icons.PLAY_ARROW_ROUNDED if paused else ft.Icons.PAUSE_ROUNDED
        self.toggle.update()

    def _toggle(self, event):
        if self.player.paused:
            self.player.play()
        else:
            self.player.pause()
        self._sync()

    def _restart(self, event):
        self.player.restart()
        self._sync()
