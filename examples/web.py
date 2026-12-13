"""Loopback-only Flet Web example. Paths are supplied by the operator, never a client."""

import argparse
import asyncio
import os
from pathlib import Path

import flet as ft

import flet_anim as anim

BG, PANEL, BORDER = "#0C1421", "#142134", "#263950"
MINT, SUBTLE = "#78E7D0", "#AFC0D8"


CLIPS = {
    "Orbit · GIF": "gif",
    "Orbit · WebP": "webp",
    "Orbit · APNG": "apng",
    "Orbit · Sprite sheet": "sheet",
    "Orbit · Image sequence": "sequence",
    "Scout · Aseprite": "aseprite",
    "Ray · DragonBones": "dragonbones",
    "Orbs · Lottie": "lottie",
    "Orbs · dotLottie": "dotlottie",
    "Orbs · TGS": "tgs",
}


def catalog(*, live2d: Path | None = None, spine: Path | None = None) -> dict[str, Path]:
    items = {}
    if anim.available("spine", family="4.2"):
        items["Lumi · Spine"] = anim.sample("spine", root=Path(__file__).parent)
    if live2d:
        items["Live2D"] = live2d.resolve(strict=True)
    if spine:
        items["Spine"] = spine.resolve(strict=True)
    for name, kind in CLIPS.items():
        if kind not in ("lottie", "dotlottie", "tgs") or anim.available("lottie"):
            items[name] = anim.sample(kind, root=Path(__file__).parent)
    return items


class WebDemo:
    """One stage per page. Only immutable source paths are shared between sessions."""

    def __init__(self, page: ft.Page, sources: dict[str, Path], *, web_format="png"):
        self.page, self.sources = page, sources
        self.web_format = web_format
        page.horizontal_alignment = ft.CrossAxisAlignment.CENTER
        self._lock = asyncio.Lock()
        page.title = "FletAnim · Web studio"
        page.theme_mode = ft.ThemeMode.DARK
        page.dark_theme = ft.Theme(color_scheme_seed=MINT)
        page.bgcolor = BG
        page.padding = 18
        page.scroll = ft.ScrollMode.AUTO
        self.inspector = anim.ModelInspector(language="en", expand=True)
        self.details = ft.Column(spacing=10, scroll=ft.ScrollMode.AUTO, expand=True)
        self.hint = ft.Text(color=SUBTLE, size=13)
        self.selector = ft.Dropdown(
            options=[ft.DropdownOption(key=name, text=name) for name in sources],
            value=next(iter(sources)),
            on_select=self._select,
            text_style=ft.TextStyle(size=15),
            border={
                ft.ControlState.DEFAULT: ft.OutlineInputBorder(
                    side=ft.BorderSide(1, BORDER), border_radius=12
                ),
                ft.ControlState.FOCUSED: ft.OutlineInputBorder(
                    side=ft.BorderSide(1, MINT), border_radius=12
                ),
            },
            dense=True,
            expand=True,
        )
        self.status = ft.Text(size=13, color=SUBTLE, expand=True)
        self.toggle = ft.FilledButton("Pause", icon=ft.Icons.PAUSE_ROUNDED, on_click=self._toggle)
        self.wave = ft.OutlinedButton(
            "Wave", icon=ft.Icons.WAVING_HAND_OUTLINED, on_click=self._wave
        )
        self.stage = ft.Container(
            height=360,
            alignment=ft.Alignment.CENTER,
            border_radius=14,
            gradient=ft.RadialGradient(
                center=ft.Alignment.CENTER, radius=0.86, colors=["#1F4B55", "#0F1B2C"]
            ),
        )
        self.timeline = anim.AnimationTimeline(color=MINT)
        self.motions = anim.MotionPlayer(label="Motion", expand=True)
        self.looks = anim.SkinSelector(label="Appearance", expand=True)
        self.choices = ft.Row([self.motions, self.looks], spacing=12)
        self.parameters = anim.ParameterEditor(visible=False)
        self.player: anim.AnimationView
        self._load(self.selector.value)
        left = ft.Column(
            [
                ft.Row(
                    [
                        self.selector,
                        ft.IconButton(
                            icon=ft.Icons.REFRESH_ROUNDED, tooltip="Reload", on_click=self._reload
                        ),
                    ]
                ),
                self.stage,
                ft.Row(
                    [
                        self.toggle,
                        self.wave,
                        ft.IconButton(
                            icon=ft.Icons.REPLAY_ROUNDED, tooltip="Restart", on_click=self._restart
                        ),
                    ],
                    alignment=ft.MainAxisAlignment.CENTER,
                    wrap=True,
                ),
                ft.Row([self.status], alignment=ft.MainAxisAlignment.CENTER),
                self.timeline,
                self.choices,
            ],
            spacing=9,
        )
        right = ft.Column(
            [
                ft.Text("Inspector", size=19, weight=ft.FontWeight.W_600),
                self.hint,
                self.parameters,
                self.inspector,
                self.details,
            ],
            spacing=6,
        )
        bp = ft.ResponsiveRowBreakpoint

        def card(content, columns):
            return ft.Container(
                content,
                col={bp.XS: 12, bp.MD: columns},
                height=642,
                padding=16,
                bgcolor=PANEL,
                border_radius=20,
                border=ft.Border.all(1, BORDER),
            )

        header = ft.Row(
            [
                ft.Icon(ft.Icons.VIEW_IN_AR_ROUNDED, color=MINT, size=30),
                ft.Text("FletAnim", size=24, weight=ft.FontWeight.W_600),
                ft.Text("Web studio", color=SUBTLE, size=16, expand=True),
            ],
            spacing=12,
        )
        page.add(
            ft.Container(
                ft.Column(
                    [
                        header,
                        ft.ResponsiveRow(
                            [card(left, 7), card(right, 5)], spacing=16, run_spacing=16
                        ),
                    ],
                    spacing=18,
                ),
                width=1050,
                alignment=ft.Alignment.TOP_CENTER,
            )
        )

    async def _select(self, event):
        # Treat the selected value as untrusted. Do not turn it into a path.
        await self.select(event.control.value)

    async def select(self, name):
        async with self._lock:
            if not isinstance(name, str) or name not in self.sources or not self.player.mounted:
                self.selector.value = self._name
                return
            old = self.player
            self.timeline.bind(None)
            self.motions.bind(None)
            self.looks.bind(None)
            self.parameters.bind(None)
            self.stage.content = None
            self.page.update()
            await old.wait_closed()
            self._load(name)
            self.page.update()

    def _load(self, name):
        self._name = self.selector.value = name
        self.status.value = "Loading…"
        self.wave.visible = name == "Lumi · Spine"
        self.inspector.bind(None)
        src = self.sources[name]
        common = dict(
            width=384,
            height=384,
            fps=24,
            web_format=self.web_format,
            on_ready=self._ready,
            on_error=self._error,
        )
        if name == "Live2D":
            self.player = anim.Live2D(src, on_hit=self.inspector.on_hit, **common)
        elif name in CLIPS:
            self.player = anim.Player(src, **common)
        else:
            self.player = anim.Spine(
                src,
                fit=0.78,
                action=0 if name == "Lumi · Spine" else None,
                on_hit=self.inspector.on_hit,
                **common,
            )
        self.timeline.bind(self.player)
        self.motions.bind(self.player)
        self.looks.bind(self.player)
        self.parameters.bind(self.player if isinstance(self.player, anim.Live2D) else None)
        self.parameters.visible = self.choices.visible = False
        self.inspector.visible = isinstance(self.player, anim.ModelView)
        self.details.visible = not self.inspector.visible
        self.details.controls.clear()
        self.hint.value = (
            "Pick a mesh in the preview or search below."
            if self.inspector.visible
            else "Pause and drag the timeline to inspect a frame."
        )
        self.stage.content = self.player
        self._label()

    def _ready(self, event):
        if event.control is not self.player or not self.player.mounted:
            return
        self.motions.refresh()
        self.looks.refresh()
        self.motions.visible = bool(self.motions.choices)
        self.looks.visible = bool(self.looks.choices)
        self.choices.visible = self.motions.visible or self.looks.visible
        self.parameters.visible = isinstance(self.player, anim.Live2D) and bool(
            event.data.get("parameters")
        )
        codec = "Lossless PNG" if self.web_format == "png" else "WebP"
        if isinstance(self.player, anim.ModelView):
            if not event.data.get("structure"):
                self.status.value = "Rebuild the Spine runtime to inspect this model."
                self.page.update()
                return
            self.inspector.bind(self.player)
            data = self.player.structure
            kind = "Spine" if data.kind == "spine" else "Live2D"
            self.status.value = f"{kind} {data.version}  ·  384 × 384  ·  {codec}"
        else:
            self.status.value = f"{self._name}  ·  384 × 384  ·  {codec}"
            player = self.player
            duration = player.duration or 0
            self.details.controls = [
                ft.Divider(color=BORDER),
                ft.Text(self._name, size=17, weight=ft.FontWeight.W_600),
                ft.Text(f"Duration  ·  {duration:.2f} s", color=MINT),
                ft.Text("Playback speed", color=SUBTLE),
                ft.Row(
                    [
                        ft.OutlinedButton(
                            f"{speed:g}×",
                            on_click=lambda e, factor=speed: self._speed(player, factor),
                        )
                        for speed in (0.5, 1.0, 2.0)
                    ],
                    wrap=True,
                ),
            ]
            for key, title in [
                ("frames", "Frames"),
                ("frame_rate", "Source FPS"),
                ("size", "Source size"),
            ]:
                if key in event.data:
                    self.details.controls.append(ft.Text(f"{title}  ·  {event.data[key]}"))
        self._label()
        self.page.update()

    def _error(self, event):
        if event.control is self.player and self.player.mounted:
            # A native error may contain absolute paths. Keep details server-side.
            print(f"Playback failed for {self._name}: {event.data}", flush=True)
            self.status.value = "Playback failed. Check the server log and reload."
            self.page.update()

    def _label(self):
        self.toggle.content = "Play" if self.player.paused else "Pause"
        self.toggle.icon = (
            ft.Icons.PLAY_ARROW_ROUNDED if self.player.paused else ft.Icons.PAUSE_ROUNDED
        )

    def _speed(self, player, factor):
        if self.player is player:
            player.speed = factor
            player.play()
            self._label()

    async def _toggle(self, event):
        if self.player.paused:
            self.player.play()
        else:
            self.player.pause()
        self._label()

    async def _restart(self, event):
        self.player.restart()
        self._label()

    async def _wave(self, event):
        if self._name == "Lumi · Spine" and isinstance(self.player, anim.Spine):
            if len(self.player.actions) > 1:
                self.player.play_action(1, once=True)
            self._label()

    async def _reload(self, event):
        self.inspector.bind(None)
        self.status.value = "Loading…"
        self.player.reload()


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live2d", type=Path, help="Trusted local .model3.json")
    parser.add_argument("--spine", type=Path, help="Trusted local Spine JSON or binary skeleton")
    parser.add_argument("--port", type=int, help="Default: FLET_SERVER_PORT or 8550")
    parser.add_argument("--web-format", choices=["png", "webp"], default="png")
    args = parser.parse_args()
    if os.getenv("FLET_SERVER_IP") not in (None, "", "127.0.0.1") or any(
        os.getenv(key) for key in ("FLET_ASSETS_DIR", "FLET_UPLOAD_DIR")
    ):
        parser.error("Use loopback and unset FLET_ASSETS_DIR and FLET_UPLOAD_DIR for this demo")
    sources = catalog(live2d=args.live2d, spine=args.spine)

    async def main(page: ft.Page):
        WebDemo(page, sources, web_format=args.web_format)

    anim.run_web(main, port=args.port, assets_dir=None, session_timeout_seconds=60)


if __name__ == "__main__":
    run()
