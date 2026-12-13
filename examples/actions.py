"""Browse a trusted Live2D or Spine model, then play any action without knowing its name."""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
from typing import Any

import flet as ft

import flet_anim as anim

INK = "#ECF5FF"
DIM = "#9DAFC5"
PANEL = "#151F30"
LINE = "#2C3B51"
MINT = "#72E9CE"
BG = "#0B121F"


def label(value: str, size: int = 14, color: str = INK, **options: Any) -> ft.Text:
    return ft.Text(
        value, size=size, color=color, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS, **options
    )


def card(content: ft.Control, **kwargs: Any) -> ft.Container:
    return ft.Container(
        content, bgcolor=PANEL, border=ft.Border.all(1, LINE), border_radius=18, **kwargs
    )


class ActionBrowser:
    """The filtered rows keep the source indices. Each page owns its own player."""

    def __init__(self, page: ft.Page):
        self.page = page
        self.actor: anim.Spine | anim.Live2D | None = None
        self.actions: anim.ActionCatalog | None = None
        self.selected: anim.Action | None = None
        self.source: Path | None = None
        self.atlas: Path | None = None
        self.family: str | None = None
        self._generation = 0
        self._offset = 0
        self._size = 24
        self._closed = False
        self._once = False

        page.title = "FletAnim · 动作浏览器"
        page.theme_mode = ft.ThemeMode.DARK
        page.dark_theme = ft.Theme(color_scheme_seed=MINT)
        page.bgcolor = BG
        page.padding = 0
        page.window.width, page.window.height = 1080, 776
        page.window.min_width, page.window.min_height = 878, 660
        self.file = label("选择一个本地模型", 16, expand=True)
        self.badge = label("", 12, MINT)
        self.status = label("可以浏览模型声明的动作", 13, DIM, expand=True)
        self.stage = ft.Container(
            alignment=ft.Alignment.CENTER,
            expand=True,
            clip_behavior=ft.ClipBehavior.HARD_EDGE,
            gradient=ft.RadialGradient(
                center=ft.Alignment.CENTER, radius=0.75, colors=["#21495B", "#101A2A"]
            ),
        )
        self.timeline = anim.AnimationTimeline(
            color=MINT, padding=ft.Padding.symmetric(horizontal=18)
        )
        self.pause = ft.IconButton(
            icon=ft.Icons.PAUSE_ROUNDED, tooltip="暂停或继续", on_click=self.toggle, disabled=True
        )
        self.once = ft.OutlinedButton(
            "播放一次", icon=ft.Icons.PLAY_ARROW_ROUNDED, disabled=True, on_click=self.play_once
        )
        self.loop = ft.FilledButton(
            "循环播放",
            icon=ft.Icons.REPEAT_ROUNDED,
            disabled=True,
            on_click=self.repeat,
            bgcolor=MINT,
            color=BG,
        )
        self.counter = label("0", 14, MINT)
        self.copy_table = ft.PopupMenuButton(
            icon=ft.Icons.DATA_OBJECT_ROUNDED,
            tooltip="复制全部动作",
            disabled=True,
            items=[
                ft.PopupMenuItem(content=title, icon=icon, data=key, on_click=self.copy_actions)
                for title, icon, key in (
                    ("复制下标与动作列表", ft.Icons.VIEW_LIST_OUTLINED, "pairs"),
                    ("复制动作键索引字典", ft.Icons.DATA_OBJECT_ROUNDED, "dict"),
                    ("复制完整 JSON 清单", ft.Icons.COPY_ALL_OUTLINED, "json"),
                )
            ],
        )
        self.search = ft.TextField(
            hint_text="搜索名称、动作组或序号",
            dense=True,
            prefix_icon=ft.Icons.SEARCH_ROUNDED,
            on_change=self.filter,
            border=ft.OutlineInputBorder(border_radius=10, side=ft.BorderSide(1, LINE)),
        )
        self.rows = ft.Column(expand=True, scroll=ft.ScrollMode.AUTO, spacing=5)
        self.prev = ft.IconButton(
            icon=ft.Icons.CHEVRON_LEFT_ROUNDED, on_click=lambda e: self.turn(-1)
        )
        self.next = ft.IconButton(
            icon=ft.Icons.CHEVRON_RIGHT_ROUNDED, on_click=lambda e: self.turn(1)
        )
        self.position = label("", 12, DIM, expand=True)
        self.paging = ft.Row([self.position, self.prev, self.next], visible=False)
        self.code = label(
            "选中后显示调用方式", 13, DIM, font_family="Consolas", expand=True, selectable=True
        )
        self.copy = ft.IconButton(
            icon=ft.Icons.CONTENT_COPY_ROUNDED,
            data="index",
            tooltip="按下标复制代码",
            disabled=True,
            on_click=self.copy_code,
        )
        self.key_code = label("", 13, DIM, font_family="Consolas", expand=True, selectable=True)
        self.copy_key = ft.IconButton(
            icon=ft.Icons.CONTENT_COPY_ROUNDED,
            data="key",
            tooltip="按动作键复制代码",
            disabled=True,
            on_click=self.copy_code,
        )
        self.reload = ft.IconButton(
            icon=ft.Icons.REFRESH_ROUNDED, tooltip="重新读取模型", on_click=self.retry
        )
        header = ft.Row(
            [
                ft.Container(
                    ft.Icon(ft.Icons.VIEW_LIST_ROUNDED, color=BG),
                    bgcolor=MINT,
                    padding=9,
                    border_radius=12,
                ),
                ft.Text("动作浏览器", size=22, weight=ft.FontWeight.BOLD),
                label("FletAnim", 14, DIM, expand=True),
                self.reload,
                ft.FilledButton("打开模型", icon=ft.Icons.FOLDER_OPEN_ROUNDED, on_click=self.pick),
            ],
            spacing=14,
        )
        left = card(
            ft.Column(
                [
                    ft.Container(
                        ft.Row([self.file, self.badge]),
                        padding=ft.Padding.symmetric(horizontal=20, vertical=14),
                    ),
                    self.stage,
                    self.timeline,
                    ft.Container(
                        ft.Row([self.pause, self.status, self.once, self.loop], spacing=8),
                        padding=ft.Padding.only(left=10, right=16, bottom=12, top=4),
                    ),
                ],
                spacing=8,
            ),
            expand=True,
            clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
        )
        right = card(
            ft.Column(
                [
                    ft.Row(
                        [
                            ft.Text("模型动作", size=18, weight=ft.FontWeight.W_600, expand=True),
                            self.counter,
                            self.copy_table,
                        ]
                    ),
                    self.search,
                    self.rows,
                    self.paging,
                    ft.Divider(color=LINE, height=1),
                    ft.Column(
                        [
                            ft.Row([self.code, self.copy], spacing=4),
                            ft.Row([self.key_code, self.copy_key], spacing=4),
                        ],
                        spacing=0,
                    ),
                ],
                spacing=12,
            ),
            width=362,
            padding=18,
        )
        self.root = ft.Container(
            ft.Column(
                [
                    header,
                    ft.Row(
                        [left, right],
                        vertical_alignment=ft.CrossAxisAlignment.STRETCH,
                        spacing=18,
                        expand=True,
                    ),
                ],
                spacing=18,
                expand=True,
            ),
            bgcolor=BG,
            padding=22,
            expand=True,
        )
        page.window.prevent_close = True
        page.window.on_event = self.close

    def message(self, message: str) -> None:
        self.stage.content = ft.Container(
            ft.Text(message, selectable=True, color=DIM, text_align=ft.TextAlign.CENTER), padding=26
        )
        self.status.value = "仅查看清单"

    async def pick(self, event: Any) -> None:
        files = await ft.FilePicker().pick_files(dialog_title="打开模型配置或骨架")
        if files and files[0].path:
            await self.load(Path(files[0].path))

    async def retry(self, event: Any) -> None:
        if self.source:
            await self.load(self.source, self.atlas, self.family)
        else:
            await self.pick(event)

    async def load(self, path: Path, atlas: Path | None = None, family: str | None = None) -> None:
        if self._closed:
            return
        self._generation += 1
        generation = self._generation
        self.source, self.atlas, self.family = path, atlas, family
        old, self.actor = self.actor, None
        self.timeline.bind(None)
        self.file.value = path.name
        self.file.tooltip = str(path)
        self.search.value = ""
        self.badge.value = ""
        self.status.value = "正在读取…"
        self.status.tooltip = None
        self._once = False
        self.stage.content = ft.ProgressRing(color=MINT)
        self.actions = None
        self.selected = None
        self._offset = 0
        self.draw()
        self.page.update()
        if old:
            await old.wait_closed()

        def read():
            model = anim.Model.load(path, atlas=atlas, family=family)
            return model, anim.list_actions(model), model.validate(check_runtime=True)

        try:
            model, table, report = await asyncio.to_thread(read)
            if self._closed or generation != self._generation:
                return
            self.actions = table
            self.selected = table[0] if table else None
            self.badge.value = model.kind.upper() + (" " + model.family if model.family else "")
            if report.errors:
                self.message("\n".join(i.message for i in report.errors[:5]))
            elif report.runtime and not report.runtime.ready:
                self.message(f"{report.runtime.message}\n\n{report.runtime.hint}")
            else:
                self.actor = model.player(
                    action=self.selected,
                    loop=True,
                    width=450,
                    height=450,
                    on_ready=self.ready,
                    on_error=self.failed,
                )
                self.stage.content = self.actor
                self.status.value = "等待首帧…"
        except (OSError, ValueError, RuntimeError, TypeError) as exc:
            if self._closed or generation != self._generation:
                return
            self.message(str(exc))
        self.draw()
        self.page.update()

    def ready(self, event: anim.AnimationEvent[Any]) -> None:
        if event.control is not self.actor or self.actor is None:
            return
        self.actions = self.actor.actions
        previous = self.selected
        self.selected = self.actions[0] if self.actions else None
        if previous and previous.index and previous.key in self.actions.as_dict():
            self.selected = self.actor.play_action(previous)
        self.timeline.bind(self.actor)
        self.status.value = "正在循环" if self.actions else "没有可播放的动作"
        self.draw()
        self.page.update()

    def failed(self, event: anim.AnimationEvent[str]) -> None:
        if event.control is self.actor:
            self.status.value = "播放失败"
            self.status.tooltip = event.data
            self.page.show_dialog(ft.SnackBar(ft.Text(event.data)))
            self.page.update()

    def draw(self) -> None:
        table = self.actions
        actor = self.actor
        ready = actor is not None and actor.frames_rendered > 0
        selected = self.selected
        self.pause.disabled = not ready
        self.pause.icon = (
            ft.Icons.PLAY_ARROW_ROUNDED if actor and actor.paused else ft.Icons.PAUSE_ROUNDED
        )
        self.once.disabled = self.loop.disabled = not ready or selected is None
        self.copy_table.disabled = not table
        self.copy_key.disabled = self.copy.disabled = selected is None
        suffix = ", once=True" if self._once else ""
        self.code.value = (
            f"actor.play_action({selected.index}{suffix})" if selected else "选中后显示调用方式"
        )
        self.key_code.value = f"actor.play_action({selected.key!r}{suffix})" if selected else ""
        self.key_code.tooltip = self.key_code.value
        q = (self.search.value or "").strip().casefold()
        filtered = [a for a in table or () if not q or q in a.label.casefold() or q == str(a.index)]
        self.counter.value = f"{len(filtered)} / {len(table or ())}" if q else f"{len(filtered)} 个"
        if self._offset >= len(filtered):
            self._offset = 0
        end = min(self._offset + self._size, len(filtered))
        self.position.value = f"{self._offset + 1} – {end}"
        self.prev.disabled = self._offset == 0
        self.next.disabled = end == len(filtered)
        self.paging.visible = len(filtered) > self._size
        self.rows.controls = [
            ft.Container(
                ft.Row(
                    [
                        label(
                            f"{action.index:02}",
                            13,
                            MINT if action == selected else DIM,
                            width=34,
                            font_family="Consolas",
                        ),
                        label(action.label, 14, expand=True),
                        label(
                            f"{action.duration:.2f} s" if action.duration is not None else "",
                            12,
                            DIM,
                        ),
                        ft.Icon(
                            ft.Icons.GRAPHIC_EQ_ROUNDED
                            if action == selected
                            else ft.Icons.PLAY_ARROW_ROUNDED,
                            color=MINT if action == selected else DIM,
                            size=19,
                        ),
                    ]
                ),
                data=action.index,
                tooltip=action.label,
                padding=ft.Padding.symmetric(horizontal=12, vertical=13),
                border_radius=10,
                bgcolor="#183D40" if action == selected else BG,
                on_click=lambda e, a=action: self.activate(a),
            )
            for action in filtered[self._offset : end]
        ] or [label("没有匹配的动作" if q else "未声明动作", 13, DIM)]

    def filter(self, event: Any) -> None:
        self._offset = 0
        self.draw()

    def turn(self, step: int) -> None:
        self._offset = max(0, self._offset + self._size * step)
        self.draw()
        self.page.update()

    def activate(self, action: anim.Action, *, once: bool = False) -> None:
        if (
            self.actions is None
            or action.index >= len(self.actions)
            or self.actions[action.index] is not action
        ):
            return
        self.selected = action
        self._once = once
        if self.actor and self.actor.frames_rendered:
            self.actor.play_action(action, once=once)
            self.status.value = "播放一次" if once else "正在循环"
        self.draw()
        self.page.update()

    def play_once(self, event: Any) -> None:
        if self.selected is not None:
            self.activate(self.selected, once=True)

    def repeat(self, event: Any) -> None:
        if self.selected is not None:
            self.activate(self.selected)

    def toggle(self, event: Any) -> None:
        if self.actor:
            self.actor.play() if self.actor.paused else self.actor.pause()
            self.status.value = "已暂停" if self.actor.paused else "播放中"
            self.draw()

    async def copy_actions(self, event: Any) -> None:
        """Keep the original indices even when a search or page is active."""
        table = self.actions
        if not table or self._closed:
            return
        match event.control.data:
            case "pairs":
                value = repr(list(table.pairs()))
            case "dict":
                value = repr(table.as_dict())
            case "json":
                value = json.dumps(table.to_list(), ensure_ascii=False, allow_nan=False, indent=2)
            case _:
                return
        await self._copy(value, f"已复制全部 {len(table)} 个动作")

    async def _copy(self, value: str, message: str) -> None:
        try:
            await ft.Clipboard().set(value)
        except (OSError, RuntimeError, TimeoutError) as exc:
            message = f"无法访问剪贴板 · {exc}"
        if not self._closed:
            self.page.show_dialog(ft.SnackBar(ft.Text(message)))

    async def copy_code(self, event: Any) -> None:
        if self.selected:
            row = self.key_code if event.control.data == "key" else self.code
            await self._copy(row.value or "", "已复制播放代码")

    async def close(self, event: Any) -> None:
        if event.type != ft.WindowEventType.CLOSE or self._closed:
            return
        self._closed = True
        actor, self.actor = self.actor, None
        await anim.close_desktop(self.page, actor)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path, nargs="?")
    parser.add_argument("--atlas", type=Path)
    parser.add_argument("--family")
    args = parser.parse_args()

    async def main(page: ft.Page) -> None:
        browser = ActionBrowser(page)
        page.add(browser.root)
        path = args.model
        if path is None:
            try:
                path = anim.sample(root=Path(__file__).parent)
            except FileNotFoundError:
                browser.message("打开 Live2D 模型配置、Spine JSON 或二进制骨架。")
                page.update()
                return
        await browser.load(path, args.atlas, args.family)

    anim.run_desktop(main)
