"""Explore FletAnim controls in a desktop app."""

import argparse
import asyncio
import io
import math
import tempfile
import time
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING, Any

import flet as ft
from PIL import Image

import flet_anim as anim

if TYPE_CHECKING:
    from examples.pet_panel import PetPanel
elif __package__:
    from .pet_panel import PetPanel
else:
    from pet_panel import PetPanel

EXAMPLES = Path(__file__).resolve().parent
SAMPLE = anim.sample("spine", root=EXAMPLES)
DEFAULT_SAMPLE = (
    SAMPLE if anim.available("spine", family="4.2") else anim.sample("aseprite", root=EXAMPLES)
)
ASSETS = anim.sample("gif", root=EXAMPLES).parent
LIBRARY = {
    "Lumi · Spine": SAMPLE,
    "Ray · DragonBones": ASSETS / "ray_ske.json",
    "Scout · Aseprite": ASSETS / "scout.aseprite",
    "Orbit · Rive": ASSETS / "orbit.riv",
    "Orbs · Lottie": ASSETS / "orbs.json",
    "Orbs · dotLottie": ASSETS / "orbs.lottie",
    "Orbs · TGS": ASSETS / "orbs.tgs",
    "Orbit · GIF": ASSETS / "orbit.gif",
    "Orbit · APNG": ASSETS / "orbit.apng",
    "Orbit · WebP": ASSETS / "orbit.webp",
    "Orbit · 序列帧": ASSETS / "sequence",
    "Orbit · 精灵图集": ASSETS / "sprites.json",
}
BG, PANEL, EDGE = "#0B111B", "#141E2C", "#2A394B"
INK, MUTED, MINT = "#EFF6FC", "#99AFC4", "#64E9D2"
BOLD = ft.FontWeight.W_600


def text(value="", size=14, color=INK, bold=False, **kwargs):
    return ft.Text(
        value, size=size, color=color, weight=BOLD if bold else ft.FontWeight.W_400, **kwargs
    )


def line():
    return ft.Divider(color=EDGE, height=1, thickness=1)


def field(handler, control=ft.Dropdown, **options):
    border = {
        ft.ControlState.DEFAULT: ft.OutlineInputBorder(
            border_radius=10, side=ft.BorderSide(color=EDGE)
        ),
        ft.ControlState.FOCUSED: ft.OutlineInputBorder(
            border_radius=10, side=ft.BorderSide(color=MINT)
        ),
    }
    return control(
        on_select=handler,
        **options,
        border=border,
        filled=True,
        fill_color=BG,
        bgcolor=PANEL,
        text_style=ft.TextStyle(size=14, color=INK),
        content_padding=ft.Padding.symmetric(horizontal=14, vertical=13),
        dense=True,
        expand=True,
    )


def set_options(control, entries, value):
    control.options = [ft.DropdownOption(key=k, text=v) for k, v in entries]
    control.value = value
    control.disabled = not entries


def label_row(title, control):
    return ft.Column([text(title, 13, MUTED), ft.Row([control])], spacing=7)


def stage_art():
    """Concentric circles and a handful of points outside the interactive canvas."""
    rings: list[ft.Control] = [
        ft.Container(width=d, height=d, border_radius=d / 2, border=ft.Border.all(1, "#184EE6D8"))
        for d in (278, 390, 504)
    ]
    for i, (x, y) in enumerate(
        [
            (-0.8, -0.5),
            (-0.6, 0.48),
            (0.74, -0.55),
            (0.62, 0.53),
            (0.9, 0.36),
            (-0.76, 0.08),
            (0.24, -0.84),
        ]
    ):
        rings.append(
            ft.Container(
                ft.Icon(
                    ft.Icons.AUTO_AWESOME if i % 3 == 0 else ft.Icons.CIRCLE,
                    size=14 if i % 3 == 0 else 4,
                    color="#6584D5D7",
                ),
                alignment=ft.Alignment(x, y),
                left=0,
                top=0,
                right=0,
                bottom=0,
            )
        )
    return ft.Container(
        ft.Stack(rings, alignment=ft.Alignment.CENTER),
        ignore_interactions=True,
        gradient=ft.RadialGradient(
            center=ft.Alignment.CENTER, radius=0.77, colors=["#164451", "#0D2335", "#101A2A"]
        ),
        left=0,
        top=0,
        right=0,
        bottom=0,
    )


def _preview_options(options: dict[str, Any], speed: float, gif: bool) -> dict[str, Any] | None:
    """Keep a short trial within 60 frames and about 24 MiB of raw pixels."""
    duration = min(options["duration"], 4 * speed)
    seconds = duration / speed
    rate = min(options["fps"], 30, 60 / seconds)
    count = len(anim.export_frame_durations(seconds, rate, gif=gif))
    if count < 2:
        return None
    w, h = options["size"]
    scale = min(1.0, 640 / max(w, h), math.sqrt(320 * 320 * 60 / (w * h * count)))
    size = max(1, round(w * scale)), max(1, round(h * scale))
    return dict(options, size=size, duration=duration, fps=rate, speed=speed, loop=True)


def _preview_png(image: Image.Image) -> bytes:
    """Bound the UI transfer while preserving the original snapshot for saving."""
    if max(image.size) > 1320:
        image = image.copy()
        image.thumbnail((1320, 1320), Image.Resampling.LANCZOS)
    buffer = io.BytesIO()
    image.save(buffer, "PNG", compress_level=1)
    return buffer.getvalue()


@cache
def _checker() -> bytes:
    tile = Image.new("RGB", (20, 20), "#384759")
    tile.paste("#293747", (0, 0, 10, 10))
    tile.paste("#293747", (10, 10, 20, 20))
    return _preview_png(tile)


def _proof(data: bytes, size: tuple[int, int], height: int, *, key: str) -> ft.InteractiveViewer:
    """Keep the checkerboard inside the image bounds so cropping is visible."""
    w, h = size
    scale = min(440 / w, height / h)
    image = ft.Container(
        width=w * scale,
        height=h * scale,
        image=ft.DecorationImage(src=_checker(), repeat=ft.ImageRepeat.REPEAT),
        content=ft.Image(src=data, fit=ft.BoxFit.CONTAIN),
    )
    return ft.InteractiveViewer(
        key=key,
        width=440,
        height=height,
        min_scale=1,
        max_scale=12,
        content=ft.Container(content=image, alignment=ft.Alignment.CENTER),
    )


async def _zoom_preview(viewer, factor):
    """Keep the point under the centre fixed, including after panning."""
    if factor is None:
        return await viewer.reset()
    before = await viewer.get_transform()
    target = min(viewer.max_scale, before.scale * factor)
    if target <= 1 + 1e-6:
        return await viewer.reset()
    await viewer.zoom(target / before.scale)
    after = await viewer.get_transform()

    # The transform uses screen pixels, while pan() takes unscaled content units.
    def shift(size, previous, current):
        return (size / 2 - current) / after.scale - (size / 2 - previous) / before.scale

    await viewer.pan(
        shift(viewer.width, before.translation_x, after.translation_x),
        shift(viewer.height, before.translation_y, after.translation_y),
    )


class Studio:
    def __init__(self, page: ft.Page):
        self.page = page
        page.title = "FletAnim  ·  Flet"
        page.theme_mode = ft.ThemeMode.DARK
        page.dark_theme = ft.Theme(color_scheme_seed=MINT, font_family="Microsoft YaHei UI")
        page.bgcolor = BG
        page.padding = 0
        page.spacing = 0
        page.window.min_width = 850
        page.window.min_height = 670
        page.window.width = 1100
        page.window.height = 798
        self.current: anim.AnimationView | anim.Rive | None = None
        self.host = ft.Container(alignment=ft.Alignment.CENTER, left=0, top=0, right=0, bottom=0)
        self.file = text("Lumi", 24, INK, True, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS)
        self.kind = text("SPINE", 12, MINT, True)
        self.status = text(
            "", 13, MUTED, max_lines=2, overflow=ft.TextOverflow.ELLIPSIS, expand=True
        )
        self.fps = text("", 12, MUTED, font_family="Consolas")
        self.animation = field(None, anim.MotionPlayer, language="zh")
        self.appearance = field(None, anim.SkinSelector, language="zh")
        self.appearance_label = text("皮肤", 13, MUTED)
        self.play = ft.IconButton(
            icon=ft.Icons.PAUSE_ROUNDED,
            icon_color=BG,
            bgcolor=MINT,
            icon_size=23,
            tooltip="播放 / 暂停",
            on_click=self.toggle,
        )
        self.frame_buttons = ft.Row(
            [
                ft.IconButton(
                    icon=icon,
                    icon_color=MUTED,
                    tooltip=label,
                    on_click=lambda _, step=step: self.step_frame(step),
                )
                for icon, label, step in (
                    (ft.Icons.SKIP_PREVIOUS_ROUNDED, "上一帧", -1),
                    (ft.Icons.SKIP_NEXT_ROUNDED, "下一帧", 1),
                )
            ],
            tight=True,
            spacing=0,
            visible=False,
        )
        self.mirror = ft.IconButton(
            icon=ft.Icons.FLIP_ROUNDED,
            icon_color=MUTED,
            tooltip="水平镜像",
            visible=False,
            on_click=self.flip,
        )
        self.saving = False
        self.export_task: asyncio.Task[Path] | None = None
        self.preview_task: asyncio.Task[bytes] | None = None
        self.export_progress = ft.ProgressRing(width=20, height=20, color=MINT, visible=False)
        self.export_button = ft.IconButton(
            icon=ft.Icons.DOWNLOAD_ROUNDED,
            icon_color=MINT,
            tooltip="保存当前画面或导出动画",
            disabled=True,
            on_click=self.export_dialog,
        )
        self.speed = text("1.0×", 13, MINT, True)
        self.zoom = text("100%", 13, MINT, True)
        self.speed_slider = self.make_slider(0.25, 2, 7, self.speed_changed)
        self.zoom_slider = self.make_slider(0.3, 2.3, 40, self.zoom_changed)
        self.error = text("", 14, "#FFC6C1", selectable=True)
        self.error_box = ft.Container(
            self.error,
            bgcolor="#ED481F30",
            padding=18,
            border_radius=12,
            left=28,
            right=28,
            bottom=20,
            visible=False,
        )
        self.atlas = None
        self.samples = field(
            self.choose_source, anim.ModelBrowser, samples=LIBRARY, hint_text="选择示例"
        )
        self.file.expand = True
        self.check_files = ft.IconButton(
            icon=ft.Icons.FACT_CHECK_OUTLINED,
            icon_color=MINT,
            icon_size=21,
            tooltip="检查模型资源与运行时",
            visible=False,
            on_click=self.check_assets,
        )
        self.motion_field = label_row("动作", self.animation)
        self.appearance_field = ft.Column(
            [self.appearance_label, ft.Row([self.appearance])], spacing=7
        )
        self.timeline = anim.AnimationTimeline(
            auto_refresh=False, color=MINT, padding=ft.Padding.only(left=12, right=20, top=12)
        )
        self.note = text("", 13, MUTED)
        self.details = field(self.select_detail)
        self.parameters = anim.ParameterEditor(language="zh")
        self.parameter_field = ft.Column(
            [text("实时参数", 13, MUTED), self.parameters], spacing=8, visible=False
        )
        self.detail_label = text("参数", 13, MUTED)
        self.detail_toggle = ft.Switch(label="显示插槽", value=True, on_change=self.set_visibility)
        self.detail_field = ft.Column(
            [self.detail_label, ft.Row([self.details]), self.detail_toggle],
            spacing=8,
            visible=False,
        )
        self.hidden: set[str] = set()
        self.inspector = anim.ModelInspector(language="zh", visible=False, expand=True)
        self.switch_panel = ft.TextButton(
            "模型结构",
            icon=ft.Icons.ACCOUNT_TREE_ROUNDED,
            visible=False,
            on_click=lambda _: self.open_inspector(not self.inspector.visible),
        )
        self.panel_title = text(
            "播放设置", 14, MUTED, True, expand=True, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS
        )
        self._read_generation = 0
        self._can_inspect = False
        self.structure_file = ft.IconButton(
            icon=ft.Icons.ACCOUNT_TREE_OUTLINED,
            tooltip="只读模型结构 · 无需贴图",
            on_click=self.browse_structure,
        )
        self.caption = text("  /  动画预览", 14, MUTED)
        self.pets = PetPanel(self)
        self.pet_button = ft.IconButton(
            icon=ft.Icons.PETS_ROUNDED,
            selected_icon=ft.Icons.PETS_ROUNDED,
            selected_icon_color=MINT,
            tooltip="桌宠控制面板",
            on_click=lambda _: self.pets.show(not self.pets.panel.visible),
        )
        self.root = self.build()
        page.window.prevent_close = True
        page.window.on_event = self.pets.window_event

    def make_slider(self, low, high, steps, handler):
        return ft.Slider(
            min=low,
            max=high,
            value=1,
            divisions=steps,
            on_change=handler,
            height=30,
            active_color=MINT,
            inactive_color=EDGE,
            thumb_color=MINT,
            padding=ft.Padding.symmetric(horizontal=6),
        )

    def build(self):
        logo = ft.Container(
            ft.Icon(ft.Icons.HUB_ROUNDED, size=24, color=BG),
            bgcolor=MINT,
            alignment=ft.Alignment.CENTER,
            width=38,
            height=38,
            border_radius=12,
        )
        header = ft.Row(
            [
                logo,
                text("FletAnim", 22, INK, True),
                self.caption,
                ft.Container(expand=True),
                ft.Container(ft.Row([self.samples]), width=215),
                self.pet_button,
                self.structure_file,
                ft.IconButton(
                    icon=ft.Icons.PHOTO_LIBRARY_OUTLINED,
                    tooltip="打开图片序列目录",
                    on_click=self.browse_directory,
                ),
                ft.FilledButton(
                    "打开动画",
                    icon=ft.Icons.FOLDER_OPEN_ROUNDED,
                    bgcolor=MINT,
                    color=BG,
                    height=42,
                    style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=10)),
                    on_click=self.browse,
                ),
            ],
            spacing=12,
        )
        badge = ft.Container(
            ft.Row(
                [ft.Container(width=7, height=7, bgcolor=MINT, border_radius=4), self.kind],
                tight=True,
                spacing=8,
            ),
            bgcolor="#BF0B1521",
            border_radius=9,
            padding=ft.Padding.symmetric(horizontal=13, vertical=8),
            top=17,
            left=18,
        )
        stage = ft.Stack(
            [stage_art(), self.host, badge, self.error_box],
            expand=True,
            fit=ft.StackFit.EXPAND,
            clip_behavior=ft.ClipBehavior.HARD_EDGE,
        )
        playback = ft.Container(
            ft.Row(
                [
                    self.play,
                    self.frame_buttons,
                    self.status,
                    self.fps,
                    self.export_progress,
                    self.mirror,
                    ft.IconButton(
                        icon=ft.Icons.CENTER_FOCUS_STRONG,
                        icon_color=MUTED,
                        tooltip="重置缩放",
                        on_click=self.reset_zoom,
                    ),
                    self.export_button,
                ],
                spacing=14,
            ),
            padding=ft.Padding.symmetric(horizontal=18, vertical=12),
        )
        left = ft.Container(
            ft.Column([stage, self.timeline, playback], spacing=0),
            bgcolor=PANEL,
            border_radius=18,
            border=ft.Border.all(1, EDGE),
            clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
            expand=True,
        )
        self.settings = ft.Column(
            [
                ft.Row([self.file, self.check_files], spacing=4),
                line(),
                self.motion_field,
                self.appearance_field,
                self.detail_field,
                self.parameter_field,
                line(),
                ft.Row(
                    [text("播放速度", 14), self.speed],
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                ),
                self.speed_slider,
                ft.Row(
                    [text("模型缩放", 14), self.zoom],
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                ),
                self.zoom_slider,
                line(),
                self.note,
            ],
            spacing=10,
            scroll=ft.ScrollMode.AUTO,
            expand=True,
        )
        self.right = ft.Container(
            ft.Column(
                [
                    ft.Row([self.panel_title, self.switch_panel], height=36, spacing=4),
                    self.settings,
                    self.inspector,
                ],
                spacing=12,
            ),
            width=296,
            bgcolor=PANEL,
            padding=22,
            border=ft.Border.all(1, EDGE),
            border_radius=18,
        )
        return ft.Container(
            ft.Column(
                [
                    header,
                    ft.Row(
                        [left, self.right, self.pets.panel],
                        spacing=18,
                        expand=True,
                        vertical_alignment=ft.CrossAxisAlignment.STRETCH,
                    ),
                    self.pets.dock,
                ],
                spacing=16,
            ),
            expand=True,
            padding=24,
            bgcolor=BG,
        )

    def open_inspector(
        self, visible: bool, *, inventory: anim.ModelStructure | None = None, filename: str = ""
    ) -> None:
        if visible and inventory is None and not self._can_inspect:
            return
        if visible and self.pets.panel.visible:
            self.pets.show(False)
        player = self.current
        if visible:
            if inventory is not None:
                self.inspector.bind(inventory)
            elif isinstance(player, anim.ModelView):
                self.inspector.bind(player)
            else:
                return
        else:
            self.inspector.bind(None)
            if isinstance(player, anim.Spine):
                self.hidden = set(player.state.get("direct_hidden_slots", ()))
                self.detail_toggle.value = self.details.value not in self.hidden
        self.switch_panel.visible = visible or self._can_inspect
        self.panel_title.value = (
            f"只读 · {filename}" if inventory is not None else "模型结构" if visible else "播放设置"
        )
        self.panel_title.tooltip = self.panel_title.value
        self.switch_panel.content = "播放设置" if visible else "模型结构"
        self.switch_panel.icon = ft.Icons.TUNE_ROUNDED if visible else ft.Icons.ACCOUNT_TREE_ROUNDED
        self.settings.visible = not visible
        self.inspector.visible = visible
        self.right.width = 336 if visible else 296
        self.page.update()

    async def browse_structure(self, event):
        files = await ft.FilePicker().pick_files(
            dialog_title="只读查看 Live2D 或 Spine 结构",
            file_type=ft.FilePickerFileType.CUSTOM,
            allowed_extensions=["json", "moc3", "skel", "bytes"],
        )
        if files and files[0].path:
            await self.inspect_file(Path(files[0].path))

    async def inspect_file(self, path: Path):
        # Browsing a detached file leaves the playing actor and timeline intact.
        self._read_generation += 1
        generation = self._read_generation
        self.structure_file.disabled = True
        self.structure_file.update()
        try:
            result = await asyncio.to_thread(anim.inspect_model, path)
            if generation == self._read_generation:
                self.open_inspector(True, inventory=result, filename=path.name)
        except (OSError, RuntimeError, ValueError, KeyError) as exc:
            if generation == self._read_generation:
                self.page.show_dialog(ft.SnackBar(ft.Text(f"无法读取模型结构 · {exc}")))
        finally:
            if generation == self._read_generation:
                self.structure_file.disabled = False
                self.structure_file.update()

    async def browse(self, event):
        files = await ft.FilePicker().pick_files(
            dialog_title="打开动画、模型配置或骨骼",
            file_type=ft.FilePickerFileType.CUSTOM,
            allowed_extensions=[
                "json",
                "skel",
                "bytes",
                "gif",
                "png",
                "apng",
                "webp",
                "ase",
                "aseprite",
                "riv",
                "lottie",
                "tgs",
            ],
        )
        if files and files[0].path:
            self.load(Path(files[0].path))

    async def browse_directory(self, event):
        folder = await ft.FilePicker().get_directory_path(dialog_title="选择序列帧目录")
        if folder:
            self.load(Path(folder))

    def choose_source(self, event):
        if path := self.samples.selected_path:
            self.load(path)

    async def add_models(self, folder: Path) -> int:
        models = await self.samples.scan(folder)
        if models:
            self.load(models[0].path)
        return len(models)

    async def check_assets(self, event=None):
        model = self.current
        if not isinstance(model, anim.ModelView):
            return
        self.check_files.disabled = True
        self.check_files.update()
        try:
            report = await asyncio.to_thread(
                anim.validate_model, model.src, atlas=self.atlas, check_runtime=True
            )
            if model is not self.current:
                return
            details = []
            if report.runtime:
                runtime = report.runtime
                label = "已安装" if runtime.ready else runtime.message or runtime.status
                details.append(
                    text(
                        f"运行时   {runtime.kind} {runtime.family or ''}  ·  {label}",
                        13,
                        MINT if runtime.ready else "#FFCB82",
                        selectable=True,
                    )
                )
                if runtime.hint:
                    details.append(text(runtime.hint, 13, INK, selectable=True))
            for issue in report.issues:
                details.append(
                    text(
                        f"{issue.message}\n{issue.path}",
                        13,
                        "#FFB9B2" if issue.severity == "error" else "#FFCB82",
                        selectable=True,
                    )
                )
            details.append(line())
            labels = {
                "entry": "入口",
                "atlas": "图集",
                "skeleton": "骨架",
                "texture": "贴图",
                "motion": "动作",
                "expression": "表情",
                "sound": "声音",
                "pose": "姿势",
                "display": "显示信息",
                "userdata": "用户数据",
                "physics": "物理",
                "moc": "模型",
            }
            for item in report.resources:
                details.append(
                    text(
                        f"{labels.get(item.role, item.role)}   ·   {item.path.name}",
                        13,
                        INK if item.exists else "#FFB9B2",
                        selectable=True,
                        tooltip=str(item.path),
                    )
                )
            summary = f"{len(report.resources)} 个文件  ·  {len(report.errors)} 个错误  ·  {len(report.warnings)} 个警告"
            self.page.show_dialog(
                ft.AlertDialog(
                    title=text("模型检查", 20, INK, True),
                    content=ft.Container(
                        ft.Column(
                            [text(summary, 14, INK, True), *details],
                            scroll=ft.ScrollMode.AUTO,
                            spacing=9,
                        ),
                        width=465,
                        height=320,
                    ),
                    actions=[ft.TextButton("关闭", on_click=lambda _: self.page.pop_dialog())],
                )
            )
            return report
        except (ValueError, OSError) as exc:
            self.page.show_dialog(ft.SnackBar(ft.Text(f"模型检查失败 · {exc}")))
        finally:
            if model is self.current:
                self.check_files.disabled = False
                self.check_files.update()

    def load(self, path: Path, atlas=None):
        try:
            kind = anim.detect(path)
            options: dict[str, Any] = dict(width=518, height=518)
            if kind != "rive":
                options.update(fps=60, on_ready=self.ready, on_error=self.failed, on_hit=self.hit)
            if kind in ("spine", "dragonbones"):
                options.update(atlas=atlas)
            if kind == "spine":
                options.update(fit=0.73)
            if kind == "sheet" and path.parent == ASSETS:
                options.update(tag="Orbit")
            if kind in {"sheet", "sequence", "gif", "apng", "webp", "aseprite", "lottie"}:
                options.update(width=390, height=390)
            new = anim.Player(path, kind=kind, **options)
        except Exception as exc:
            self.show_error(str(exc))
            return
        self._read_generation += 1
        self.structure_file.disabled = False
        self._can_inspect = False
        if self.inspector.visible:
            self.open_inspector(False)
        self.switch_panel.visible = False
        self.hidden.clear()
        if self.export_task is not None:
            self.export_task.cancel()
        if self.preview_task is not None:
            self.preview_task.cancel()
        self.current = new
        self.atlas = atlas
        self.samples.select_path(path)
        self.check_files.visible = isinstance(new, anim.ModelView)
        self.check_files.disabled = False
        self.host.content = new
        self.file.value = (
            self.samples.value.split(" · ")[0]
            if self.samples.value
            else path.stem.removesuffix(".model3")
            if kind == "live2d"
            else path.stem
        )
        self.file.tooltip = str(path)
        self.status.value = "加载中…" if kind != "rive" else "Rive · Flutter"
        self.kind.value = {"sheet": "SPRITE SHEET", "sequence": "IMAGE SEQUENCE"}.get(
            kind, kind.upper()
        )
        self.play.icon = ft.Icons.PAUSE_ROUNDED
        self.export_button.disabled = True
        self.frame_buttons.visible = False
        self.mirror.visible = False
        self.mirror.icon_color = MUTED
        self.appearance_label.value = "表情" if kind == "live2d" else "皮肤"
        self.error_box.visible = False
        self.fps.value = ""
        self.zoom_slider.disabled = kind == "rive"
        self.speed_slider.value = self.zoom_slider.value = 1
        self.speed.value = "1.0×"
        self.zoom.value = "100%"
        self.detail_field.visible = False
        self.parameter_field.visible = False
        self.parameters.bind(None)
        self.timeline.bind(None)
        self.motion_field.visible = False
        self.appearance_field.visible = False
        self.note.value = "Rive 使用画板自带的动画和状态机。" if kind == "rive" else ""
        self.animation.bind(None)
        self.appearance.bind(None)
        self.pets.preview_changed()
        self.page.update()

    def ready(self, event):
        if event.control is not self.current or not isinstance(self.current, anim.AnimationView):
            return
        model, info = self.current, event.data
        self.animation.bind(model)
        self.appearance.bind(model)
        self.timeline.bind(model)
        self.frame_buttons.visible = bool(self.timeline.visible)
        self.export_button.disabled = self.saving
        self.mirror.visible = isinstance(model, anim.ModelView)
        self._can_inspect = isinstance(model, anim.ModelView) and "structure" in info
        self.switch_panel.visible = self._can_inspect or self.inspector.visible
        if isinstance(model, anim.Live2D):
            self.kind.value = f"LIVE2D   V{info['version']}"
            motions = model.motions
            self.appearance_field.visible = bool(info["expressions"])
            self.motion_field.visible = bool(motions)
            self.status.value = f"{len(motions)} 个动作   ·   {len(info['parameters'])} 个参数"
            self.note.value = "移动指针控制视线，点击模型查看命中的 ArtMesh。"
            self.parameters.bind(model)
            self.parameter_field.visible = bool(self.parameters.parameters)
        else:
            names = list(info.get("animations", {}))
            self.motion_field.visible = bool(names)
            if isinstance(model, (anim.Spine, anim.DragonBones)):
                if isinstance(model, anim.Spine):
                    self.kind.value = f"SPINE   {info['version']}"
                self.appearance_field.visible = bool(info.get("skins"))
                self.status.value = f"{len(names)} 个动作   ·   {len(info['skins'])} 套皮肤"
                self.note.value = (
                    "点击画面选中插槽，可单独切换显隐。"
                    if isinstance(model, anim.Spine)
                    else "选择插槽可切换显隐。"
                )
                slots = info["slots"]
                self.detail_field.visible = bool(slots)
                self.detail_label.value = "插槽"
                self.detail_toggle.visible = True
                self.detail_toggle.value = True
                set_options(self.details, [(k, k) for k in slots], slots[0] if slots else None)
            else:
                self.status.value = f"{info.get('frames', 0)} 帧   ·   {model.duration:.2f} 秒"
                self.note.value = "拖动进度条定位到指定时间。播放速度不会改变帧的原始顺序。"
        self.pets.preview_changed()
        self.page.update()
        self.page.run_task(self.measure, model)

    async def measure(self, model):

        start = time.monotonic()
        count = model.frames_rendered
        while self.current is model:
            await asyncio.sleep(0.15)
            if self.current is not model or not model.mounted:
                return
            if self.page.window.minimized:
                start, count = time.monotonic(), model.frames_rendered
                continue
            self.timeline.refresh()
            if self.frame_buttons.visible != self.timeline.visible:
                self.frame_buttons.visible = self.timeline.visible
                self.frame_buttons.update()
            if isinstance(model, anim.Live2D) and self.settings.visible:
                await self.parameters.refresh_pose()
            now = time.monotonic()
            if now - start >= 1:
                rate = (model.frames_rendered - count) / (now - start)
                self.fps.value = "PAUSED" if model.paused else f"{rate:.0f} FPS"
                self.fps.update()
                start, count = now, model.frames_rendered

    def flip(self, _):
        model = self.current
        if isinstance(model, anim.ModelView):
            model.set_mirrored(not model.mirrored)
            self.mirror.icon_color = MINT if model.mirrored else MUTED
            self.mirror.update()

    async def export_dialog(self, event=None):
        """Freeze the picture and cursor before a native save dialog can move either."""
        if self.export_task is not None:
            self.export_task.cancel()
            self.export_button.disabled = True
            self.export_button.update()
            return
        model = self.current
        if self.saving or not isinstance(model, anim.AnimationView) or not model.frames_rendered:
            return
        try:
            snapshot = (await model.flush()).image() if model.paused else await model.capture()
        except (RuntimeError, ValueError) as exc:
            self.page.show_dialog(ft.SnackBar(ft.Text(f"无法获取画面 · {exc}")))
            return
        if self.current is not model:
            return
        at, length = model.current_time, model.duration
        width, height = snapshot.size
        bounds = snapshot.getchannel("A").getbbox()
        trim = ft.Checkbox(label="裁去透明边距", disabled=bounds is None)

        def stills():
            full = _preview_png(snapshot)
            cutout = (
                _preview_png(snapshot.crop(bounds))
                if bounds and bounds != (0, 0, width, height)
                else full
            )
            return full, cutout

        full, cutout = await asyncio.to_thread(stills)
        if self.current is not model:
            return
        sizes = {"original": (width, height)}
        for side in (256, 512, 1024, 2048, 4096):
            scale = side / max(width, height)
            size = (max(1, round(width * scale)), max(1, round(height * scale)))
            if size != (width, height):
                sizes[str(side)] = size
        resolution = ft.Dropdown(
            value="original",
            label="输出尺寸",
            dense=True,
            options=[
                ft.DropdownOption(
                    key=key, text=f"{w} × {h} px" + ("  ·  原画面" if key == "original" else "")
                )
                for key, (w, h) in sizes.items()
            ],
        )
        formats = {"png": "PNG", "webp": "WebP", "gif": "GIF", "apng": "APNG"}
        fmt = ft.SegmentedButton(
            selected=["png"],
            show_selected_icon=False,
            segments=[ft.Segment(value=k, label=label) for k, label in formats.items()],
        )
        start = ft.TextField(label="起点（秒）", value="0", expand=True, dense=True)
        end = ft.TextField(label="终点（秒）", value=f"{length or 3:g}", expand=True, dense=True)
        fps = ft.TextField(label="FPS", value="25", width=82, dense=True)
        here = ft.TextButton("从播放头开始", disabled=not length or not 0 < at < length)
        until = ft.TextButton("到播放头结束", disabled=not length or not 0 < at <= length)
        reset = ft.TextButton("完整动作", disabled=not length)
        timing = ft.Column(
            [
                resolution,
                ft.Row([start, end, fps]),
                ft.Row([here, until, reset], spacing=4, wrap=True),
            ],
            visible=False,
            tight=True,
            spacing=12,
        )
        detail = text("", 13, MUTED)
        picture = ft.Container(
            visible=False, height=304, bgcolor=BG, border_radius=12, alignment=ft.Alignment.CENTER
        )

        def magnifier(icon, tip, factor=None):
            async def click(_):
                viewer = picture.content
                if isinstance(viewer, ft.InteractiveViewer):
                    await _zoom_preview(viewer, factor)

            return ft.IconButton(icon, tooltip=tip, icon_color=MUTED, on_click=click)

        zoom = ft.Row(
            [
                magnifier(ft.Icons.ZOOM_OUT_ROUNDED, "缩小预览", 1 / 1.5),
                magnifier(ft.Icons.ZOOM_IN_ROUNDED, "放大预览，可拖动画面", 1.5),
                magnifier(ft.Icons.FIT_SCREEN_OUTLINED, "查看完整预览"),
            ],
            tight=True,
            spacing=0,
        )
        first_frame = ft.TextButton("首帧", tooltip="按输出尺寸渲染选区首帧", visible=False)
        trial = ft.TextButton("试播", tooltip="低分辨率循环试播，最长 4 秒", visible=False)
        back = ft.TextButton("返回调整", visible=False)
        cancel = ft.TextButton("取消", on_click=lambda _: self.page.pop_dialog())
        save = ft.FilledButton("选择位置…")
        options: dict[str, Any] = {}

        def validate():
            suffix = next(iter(fmt.selected))
            timing.visible = suffix != "png"
            trim.visible = not timing.visible
            picture.visible = zoom.visible = trim.visible
            if suffix == "png":
                w, h = width, height
                if trim.value and bounds:
                    w, h = bounds[2] - bounds[0], bounds[3] - bounds[1]
                picture.height = 222
                picture.content = _proof(
                    cutout if trim.value else full, (w, h), 222, key="cut" if trim.value else "full"
                )
                label = "当前画面" if bounds else "画面全透明"
                return f"{label}  ·  {w} × {h} px  ·  {at:.3f} s  ·  透明 PNG"
            picture.content = None
            w, h = sizes[resolution.value or "original"]
            try:
                first, last, rate = (float(field.value) for field in (start, end, fps))
            except (ValueError, TypeError):
                raise ValueError("请填写起点、终点和帧率。") from None
            if not 0 <= first < last or not math.isfinite(last) or last - first > 3600:
                raise ValueError("起点须早于终点，时长不能超过 3600 秒。")
            if first and (not length or first >= length):
                raise ValueError("请选择动作时长内的起点。没有时长的动作请从 0 开始。")
            if not 1 <= rate <= (50 if suffix == "gif" else 90):
                raise ValueError("GIF 支持 1 至 50 FPS，WebP 和 APNG 支持 1 至 90 FPS。")
            seconds = (last - first) / model.speed
            try:
                timings = anim.export_frame_durations(seconds, rate, gif=suffix == "gif")
            except ValueError:
                raise ValueError("超过 10000 帧，请缩短区间或降低帧率。") from None
            count = len(timings)
            mb = math.ceil(w * h * 4 * count / 1024**2)
            if mb > 256:
                raise ValueError(f"原始帧约 {mb} MiB，超过 256 MiB。请减小输出尺寸或缩短区间。")
            options.update(start=first, duration=last - first, fps=rate, current=True, size=(w, h))
            actual = sum(timings) / 1000
            return f"{model.speed:g}×  ·  {count} 帧  ·  {actual:.3f} s  ·  原始帧约 {mb} MiB"

        def refresh(_=None):
            try:
                detail.value = validate()
                save.disabled, detail.color = False, MUTED
                trial.disabled = not timing.visible or not _preview_options(
                    options, model.speed, "gif" in fmt.selected
                )
            except ValueError as exc:
                detail.value = str(exc)
                save.disabled, detail.color = True, "#FFC6C1"
                trial.disabled = True
            first_frame.visible = trial.visible = timing.visible
            first_frame.disabled = save.disabled

        def adjust(_):
            if self.preview_task is not None:
                self.preview_task.cancel()
                self.preview_task = None
            picture.content = None
            picture.visible = back.visible = False
            fmt.visible = cancel.visible = True
            refresh()

        async def show_sample(*, still: bool):
            if self.preview_task is not None or self.current is not model:
                return
            refresh()
            if not timing.visible or save.disabled or (not still and trial.disabled):
                return
            gif = "gif" in fmt.selected
            sample: dict[str, Any] | None
            if still:
                # One sample through the same renderer, resolution and palette as the export.
                sample = dict(
                    options, duration=min(options["duration"], model.speed / options["fps"])
                )
            else:
                sample = _preview_options(options, model.speed, gif)
            if sample is None:
                return

            def read_still(path):
                with Image.open(path) as image:
                    return _preview_png(image.convert("RGBA"))

            async def render() -> bytes:
                # The client plays WebP for either full-alpha format.
                with tempfile.TemporaryDirectory(prefix="studio-preview-") as folder:
                    path = Path(folder, "clip.gif" if gif else "clip.webp")
                    await model.export(path, **sample)
                    if still:
                        return await asyncio.to_thread(read_still, path)
                    return await asyncio.to_thread(path.read_bytes)

            picture.height = 304
            picture.content = ft.ProgressRing()
            picture.visible = back.visible = save.disabled = True
            fmt.visible = timing.visible = cancel.visible = False
            trial.visible = first_frame.visible = False
            detail.value = "正在渲染首帧…" if still else "正在准备试播…"
            self.page.update()
            task = self.preview_task = asyncio.create_task(render())
            try:
                data = await task
                if self.current is not model or self.preview_task is not task:
                    return
                picture.content = _proof(
                    data, sample["size"], 304, key="first" if still else "loop"
                )
                zoom.visible = True
                if still:
                    w, h = sample["size"]
                    detail.value = f"选区首帧  ·  {w} × {h} px  ·  {sample['start']:.3f} s"
                    trial.visible = not trial.disabled
                else:
                    label = "开头试播" if sample["duration"] < options["duration"] else "循环试播"
                    a, b = sample["start"], sample["start"] + sample["duration"]
                    detail.value = f"{label}  ·  {a:.3f}–{b:.3f} s  ·  {sample['speed']:g}×"
                    first_frame.visible = True
                save.disabled = False
            except asyncio.CancelledError:
                return
            except (OSError, RuntimeError, ValueError, TypeError) as exc:
                picture.content = None
                detail.value, detail.color = f"预览失败 · {exc}", "#FFC6C1"
            finally:
                if self.preview_task is task:
                    self.preview_task = None

        async def play_sample(_):
            await show_sample(still=False)

        async def preview_first(_):
            await show_sample(still=True)

        def change_range(first, last):
            start.value, end.value = str(first), str(last)
            refresh()

        def progress(value):
            ring = self.export_progress
            if ring.value is None or value - ring.value >= 0.01 or value == 1:
                ring.value = value
                ring.tooltip = "正在编码" if value >= 0.9 else f"正在导出 {value:.0%}"
                ring.update()

        async def choose(_):
            refresh()
            if save.disabled or self.saving:
                return
            self.page.pop_dialog()
            if self.current is not model:
                return
            suffix = next(iter(fmt.selected))
            self.export_button.disabled = self.saving = True
            self.export_button.update()
            try:
                position = at if suffix == "png" else options["start"]
                picked = await ft.FilePicker().save_file(
                    dialog_title="导出画面" if suffix == "png" else "导出动画",
                    file_name=f"{Path(model.src).stem}-{position:.3f}.{suffix}",
                    file_type=ft.FilePickerFileType.CUSTOM,
                    allowed_extensions=[suffix],
                )
                if not picked or self.current is not model:
                    return
                target = Path(picked)
                confirmed = target.suffix.lower() == f".{suffix}"
                if not confirmed:
                    target = Path(f"{target}.{suffix}")
                if suffix == "png":
                    await model.save_frame(
                        target, snapshot=snapshot, trim=bool(trim.value), overwrite=confirmed
                    )
                else:
                    self.export_progress.visible = True
                    self.export_progress.value = None
                    self.export_button.disabled = False
                    self.export_button.icon = ft.Icons.CLOSE_ROUNDED
                    self.export_button.tooltip = "取消导出"
                    self.page.update()
                    self.export_task = asyncio.create_task(
                        model.export(target, overwrite=confirmed, on_progress=progress, **options)
                    )
                    await self.export_task
                message = f"已导出到 {target}"
            except asyncio.CancelledError:
                if self.current is not model or not model.mounted:
                    return
                message = "已取消导出"
            except (ValueError, TypeError, OSError, RuntimeError) as exc:
                message = f"导出失败 · {exc}"
            finally:
                self.saving = False
                self.export_task = None
                self.export_button.icon = ft.Icons.DOWNLOAD_ROUNDED
                self.export_button.tooltip = "保存当前画面或导出动画"
                self.export_progress.visible = False
                self.export_button.disabled = not getattr(self.current, "frames_rendered", 0)
                self.page.update()
            self.page.show_dialog(ft.SnackBar(ft.Text(message)))

        fmt.on_change = start.on_change = end.on_change = fps.on_change = refresh
        resolution.on_select = trim.on_change = refresh
        here.on_click = lambda _: change_range(at, length)
        until.on_click = lambda _: change_range(0, at)
        reset.on_click = lambda _: change_range(0, length)
        save.on_click = choose
        first_frame.on_click = preview_first
        trial.on_click = play_sample
        back.on_click = adjust
        refresh()
        self.page.show_dialog(
            ft.AlertDialog(
                title=ft.Row([ft.Text("导出", expand=True), zoom]),
                modal=True,
                scrollable=True,
                content=ft.Column(
                    [fmt, trim, timing, picture, detail], width=440, tight=True, spacing=12
                ),
                actions=[cancel, first_frame, trial, back, save],
            )
        )

    def hit(self, event):
        if event.control is self.current:
            payload = event.data
            if self.inspector.visible:
                self.inspector.on_hit(event)
            name = payload.get("slot") or next(iter(payload.get("drawables", [])), None)
            if payload.get("slot"):
                self.details.value = name
                self.detail_toggle.value = name not in self.hidden
            if "alpha" in payload:
                self.status.value = (
                    f"像素 ({int(payload['x'])}, {int(payload['y'])})  ·  Alpha {payload['alpha']}"
                )
            else:
                self.status.value = f"选中  ·  {name}" if name else "未命中可见部件"
            self.page.update()

    def show_error(self, message):
        self.error.value = message
        self.error_box.visible = True
        self.status.value = "请检查动画文件与运行时"
        self.page.update()

    def failed(self, event):
        if event.control is self.current:
            self.show_error(event.data)

    def select_detail(self, event):
        if self.details.value is not None:
            self.detail_toggle.value = self.details.value not in self.hidden

    def set_visibility(self, event):
        slot = self.details.value
        if slot is not None and isinstance(self.current, (anim.Spine, anim.DragonBones)):
            (self.hidden.discard if event.control.value else self.hidden.add)(slot)
            self.current.set_slot_visible(slot, event.control.value)

    def step_frame(self, direction):
        if self.timeline.player and self.timeline.player.duration:
            self.timeline.step(direction)
            self.play.icon = ft.Icons.PLAY_ARROW_ROUNDED
            self.play.update()

    def toggle(self, event):
        if not self.current:
            return
        if self.current.paused:
            self.current.play()
            self.play.icon = ft.Icons.PAUSE_ROUNDED
        else:
            self.current.pause()
            self.play.icon = ft.Icons.PLAY_ARROW_ROUNDED

    def speed_changed(self, event):
        if self.current is None:
            return
        self.current.speed = event.control.value
        self.speed.value = f"{event.control.value:g}×"

    def zoom_changed(self, event):
        if not isinstance(self.current, anim.AnimationView):
            return
        self.current.set_view(event.control.value)
        self.zoom.value = f"{event.control.value:.0%}"

    def reset_zoom(self, event):
        self.zoom_slider.value = 1
        self.zoom.value = "100%"
        if isinstance(self.current, anim.AnimationView):
            self.current.set_view()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("model", nargs="?", type=Path, default=DEFAULT_SAMPLE)
    parser.add_argument("--atlas", type=Path)
    args = parser.parse_args()

    def main(page):
        studio = Studio(page)
        page.add(studio.root)
        studio.load(args.model, args.atlas)

    anim.run_desktop(main)
