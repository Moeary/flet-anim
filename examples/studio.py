"""Explore FletAnim controls in a desktop app."""

import argparse
import asyncio
import time
from pathlib import Path

import flet as ft

import flet_anim as anim

if __package__:
    from .pet_panel import PetPanel
else:
    from pet_panel import PetPanel

SAMPLE = anim.sample("spine")
DEFAULT_SAMPLE = SAMPLE if anim.available("spine", family="4.2") else anim.sample("aseprite")
ASSETS = anim.sample("gif").parent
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
    rings = [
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
        self.current = None
        self.host = ft.Container(alignment=ft.Alignment.CENTER, left=0, top=0, right=0, bottom=0)
        self.file = text("Lumi", 24, INK, True, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS)
        self.kind = text("SPINE", 12, MINT, True)
        self.status = text(
            "", 13, MUTED, max_lines=2, overflow=ft.TextOverflow.ELLIPSIS, expand=True
        )
        self.fps = text("", 12, MUTED, font_family="Consolas")
        self.animation = field(self.choose_motion)
        self.appearance = field(self.choose_appearance)
        self.appearance_label = text("皮肤", 13, MUTED)
        self.motion_map = {}
        self.play = ft.IconButton(
            icon=ft.Icons.PAUSE_ROUNDED,
            icon_color=BG,
            bgcolor=MINT,
            icon_size=23,
            tooltip="播放 / 暂停",
            on_click=self.toggle,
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
        self.seekbar = ft.Slider(
            min=0,
            max=1,
            value=0,
            active_color=MINT,
            inactive_color=EDGE,
            thumb_color=MINT,
            height=20,
            padding=ft.Padding.symmetric(horizontal=10),
            on_change_start=self.begin_scrub,
            on_change_end=self.end_scrub,
            expand=True,
        )
        self.scrubbing = False
        self.position = text("", 12, MUTED, font_family="Consolas")
        self.timeline = ft.Container(
            ft.Row([self.seekbar, self.position]),
            padding=ft.Padding.only(left=12, right=20, top=12),
        )
        self.note = text("", 13, MUTED)
        self.details = field(self.select_detail)
        self.detail_value = self.make_slider(-1, 1, 200, self.set_detail)
        self.detail_label = text("参数", 13, MUTED)
        self.detail_toggle = ft.Switch(label="显示插槽", value=True, on_change=self.set_visibility)
        self.detail_field = ft.Column(
            [self.detail_label, ft.Row([self.details]), self.detail_value, self.detail_toggle],
            spacing=8,
            visible=False,
        )
        self.hidden = set()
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
                    self.status,
                    self.fps,
                    ft.IconButton(
                        icon=ft.Icons.CENTER_FOCUS_STRONG,
                        icon_color=MUTED,
                        tooltip="重置缩放",
                        on_click=self.reset_zoom,
                    ),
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
            spacing=14,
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
            self.inspector.bind(inventory if inventory is not None else player)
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
            options = dict(width=518, height=518)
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
        self.current = new
        self.atlas = atlas
        self.samples.select_path(path)
        self.check_files.visible = isinstance(new, anim.ModelView)
        self.check_files.disabled = False
        self.host.content = new
        self.file.value = self.samples.value.split(" · ")[0] if self.samples.value else path.stem
        self.file.tooltip = str(path)
        self.status.value = "加载中…" if kind != "rive" else "Rive · Flutter"
        self.kind.value = {"sheet": "SPRITE SHEET", "sequence": "IMAGE SEQUENCE"}.get(
            kind, kind.upper()
        )
        self.play.icon = ft.Icons.PAUSE_ROUNDED
        self.appearance_label.value = "表情" if kind == "live2d" else "皮肤"
        self.error_box.visible = False
        self.fps.value = ""
        self.zoom_slider.disabled = kind == "rive"
        self.speed_slider.value = self.zoom_slider.value = 1
        self.speed.value = "1.0×"
        self.zoom.value = "100%"
        self.scrubbing = False
        self.detail_field.visible = False
        self.timeline.visible = False
        self.motion_field.visible = False
        self.appearance_field.visible = False
        self.note.value = "Rive 使用画板自带的动画和状态机。" if kind == "rive" else ""
        set_options(self.animation, [], None)
        set_options(self.appearance, [], None)
        self.pets.preview_changed()
        self.page.update()

    def ready(self, event):
        if event.control is not self.current:
            return
        model, info = self.current, event.data
        self._can_inspect = isinstance(model, anim.ModelView) and "structure" in info
        self.switch_panel.visible = self._can_inspect or self.inspector.visible
        if isinstance(model, anim.Live2D):
            self.kind.value = f"LIVE2D   V{info['version']}"
            motions = [(group, i) for group, n in info["motions"].items() for i in range(n)]
            self.motion_map = {str(i): m for i, m in enumerate(motions)}
            set_options(
                self.animation,
                [("none", "待机")]
                + [(k, f"{g or 'Motion'}  /  {i + 1}") for k, (g, i) in self.motion_map.items()],
                "none",
            )
            set_options(
                self.appearance, [("none", "默认")] + [(v, v) for v in info["expressions"]], "none"
            )
            self.appearance_field.visible = bool(info["expressions"])
            self.motion_field.visible = bool(motions)
            self.status.value = f"{len(motions)} 个动作   ·   {len(info['parameters'])} 个参数"
            self.note.value = "移动指针控制视线，点击模型查看命中的 ArtMesh。"
            names = list(info["parameters"])
            labels = {p.id: p.name for p in model.structure.parameters}
            self.detail_label.value = "实时参数"
            set_options(
                self.details,
                [(k, labels.get(k, k)) for k in names],
                next((k for k in names if "anglex" in k.casefold()), names[0] if names else None),
            )
            self.detail_field.visible = bool(names)
            self.detail_toggle.visible = False
            self.detail_value.visible = True
            self.select_detail(None)
        else:
            names = list(info.get("animations", {}))
            selected = model.state.get("animation")
            opts = [(n, n) for n in names]
            if not isinstance(model, (anim.Spine, anim.DragonBones)):
                opts.insert(0, ("__all__", "完整动画"))
            self.motion_field.visible = bool(names)
            set_options(self.animation, opts, selected if selected is not None else "__all__")
            self.timeline.visible = bool(model.duration)
            self.seekbar.value = 0
            self.position.value = f"0.00 / {model.duration or 0:.2f} s"
            if isinstance(model, (anim.Spine, anim.DragonBones)):
                if isinstance(model, anim.Spine):
                    self.kind.value = f"SPINE   {info['version']}"
                self.appearance_field.visible = bool(info.get("skins"))
                set_options(
                    self.appearance,
                    [(n, n) for n in info["skins"]],
                    model.state.get("skin") or next(iter(info["skins"]), None),
                )
                self.status.value = f"{len(names)} 个动作   ·   {len(info['skins'])} 套皮肤"
                self.note.value = (
                    "点击画面选中插槽，可单独切换显隐。"
                    if isinstance(model, anim.Spine)
                    else "选择插槽可切换显隐。"
                )
                slots = info["slots"]
                self.detail_field.visible = bool(slots)
                self.detail_label.value = "插槽"
                self.detail_value.visible = False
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
            if self.timeline.visible and model.duration and not self.scrubbing:
                self.seekbar.value = min(1, model.current_time / model.duration)
                self.position.value = f"{model.current_time:.2f} / {model.duration:.2f} s"
                self.timeline.update()
            now = time.monotonic()
            if now - start >= 1:
                rate = (model.frames_rendered - count) / (now - start)
                self.fps.value = "PAUSED" if model.paused else f"{rate:.0f} FPS"
                self.fps.update()
                start, count = now, model.frames_rendered

    def begin_scrub(self, e):
        self.scrubbing = True

    def end_scrub(self, e):
        self.scrubbing = False
        if hasattr(self.current, "seek") and self.current.duration:
            self.current.seek(
                min(self.current.duration - 1e-6, e.control.value * self.current.duration)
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

    def choose_motion(self, event):
        value = event.control.value
        if isinstance(self.current, anim.Live2D):
            if value == "none":
                self.current.stop_motion()
            else:
                self.current.play_motion(*self.motion_map[value], loop=True)
        else:
            self.current.set_animation(None if value == "__all__" else value)

    def choose_appearance(self, event):
        value = event.control.value
        if isinstance(self.current, anim.Live2D):
            self.current.set_expression(None if value == "none" else value)
        else:
            self.current.set_skin(value)

    def select_detail(self, event):
        if self.details.value is None:
            return
        if isinstance(self.current, anim.Live2D):
            lo, hi, default = self.current.info["parameters"][self.details.value]
            self.detail_value.min = lo
            self.detail_value.max = max(hi, lo + 0.0001)
            self.detail_value.value = default
            self.detail_value.label = "{value}"
        else:
            self.detail_toggle.value = self.details.value not in self.hidden

    def set_detail(self, event):
        if isinstance(self.current, anim.Live2D) and self.details.value:
            self.current.set_parameter(self.details.value, event.control.value)

    def set_visibility(self, event):
        slot = self.details.value
        if slot is not None and hasattr(self.current, "set_slot_visible"):
            (self.hidden.discard if event.control.value else self.hidden.add)(slot)
            self.current.set_slot_visible(slot, event.control.value)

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
        if self.current is None:
            return
        self.current.set_view(event.control.value)
        self.zoom.value = f"{event.control.value:.0%}"

    def reset_zoom(self, event):
        self.zoom_slider.value = 1
        self.zoom.value = "100%"
        if hasattr(self.current, "set_view"):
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

    ft.run(main)
