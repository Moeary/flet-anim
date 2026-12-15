"""A reusable Flet panel for browsing and selecting model elements."""

from typing import Any, Literal

import flet as ft

from .core import AnimationEvent, RenderError
from .core._standalone import Standalone
from .core.model import ModelView
from .live2d import Live2D
from .spine import Spine
from .structure import ModelPose, ModelStructure, TreeRow

_ICONS = {
    "bone": ft.Icons.POLYLINE_ROUNDED,
    "slot": ft.Icons.LAYERS_OUTLINED,
    "part": ft.Icons.CATEGORY_OUTLINED,
    "artmesh": ft.Icons.GRID_ON_ROUNDED,
}


class ModelInspector(Standalone, ft.Container):
    """Search a static inventory or a player connected through on_ready.

    Pass panel.on_ready and panel.on_hit to a player, or call panel.bind()
    after the first frame. Only one page of rows is built at a time.
    """

    def __init__(
        self,
        model: ModelStructure | ModelView | None = None,
        *,
        language: Literal["en", "zh"] = "en",
        page_size: int = 40,
        **kwargs: Any,
    ) -> None:
        if type(page_size) is not int or not 1 <= page_size <= 200:
            raise ValueError("page_size must be between 1 and 200")
        if language not in ("en", "zh"):
            raise ValueError("language must be en or zh")
        self._zh = language == "zh"
        self._attached = False
        self._player: ModelView | None = None
        self._data: ModelStructure | None = None
        self._pose: ModelPose | None = None
        self._selection: TreeRow | None = None
        self._mode = "tree"
        self._size = page_size
        self._offset = 0
        self._items: tuple[TreeRow, ...] = ()
        self._filter = ft.TextField(
            hint_text=self._t("搜索名称或 ID", "Search name or ID"),
            prefix_icon=ft.Icons.SEARCH_ROUNDED,
            dense=True,
            text_size=13,
            border=ft.OutlineInputBorder(border_radius=10),
            on_change=lambda e: self.search(e.control.value or ""),
            content_padding=ft.Padding.symmetric(horizontal=10, vertical=10),
        )
        self._summary = ft.Text(size=12, expand=True, color=ft.Colors.ON_SURFACE_VARIANT)
        self._rows = ft.ListView(expand=True, spacing=2, padding=0)
        self._tree_button = ft.IconButton(
            icon=ft.Icons.ACCOUNT_TREE_ROUNDED,
            tooltip=self._t("层级", "Hierarchy"),
            on_click=lambda _: self.set_mode("tree"),
        )
        self._groups_button = ft.IconButton(
            icon=ft.Icons.POLYLINE_ROUNDED,
            on_click=lambda _: self.set_mode("groups"),
        )
        self._layers_button = ft.IconButton(
            icon=ft.Icons.LAYERS_ROUNDED,
            tooltip=self._t("图层", "Layers"),
            on_click=lambda _: self.set_mode("layers"),
        )
        self._snapshot = ft.IconButton(
            icon=ft.Icons.REFRESH_ROUNDED,
            tooltip=self._t("读取当前帧", "Read current pose"),
            on_click=self._refresh,
        )
        self._prev = ft.IconButton(
            icon=ft.Icons.CHEVRON_LEFT_ROUNDED, on_click=lambda _: self._page_by(-1)
        )
        self._next = ft.IconButton(
            icon=ft.Icons.CHEVRON_RIGHT_ROUNDED, on_click=lambda _: self._page_by(1)
        )
        self._range = ft.Text(size=12, color=ft.Colors.ON_SURFACE_VARIANT)
        self._pager = ft.Row(
            [self._prev, self._range, self._next],
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            spacing=0,
        )
        self._name = ft.Text(
            size=14,
            weight=ft.FontWeight.W_600,
            selectable=True,
            expand=True,
            max_lines=2,
            overflow=ft.TextOverflow.ELLIPSIS,
        )
        self._copy = ft.IconButton(
            icon=ft.Icons.CONTENT_COPY_ROUNDED,
            icon_size=16,
            tooltip=self._t("复制 ID", "Copy ID"),
            on_click=self._copy_id,
        )
        self._clear = ft.IconButton(
            icon=ft.Icons.CLOSE_ROUNDED,
            icon_size=17,
            tooltip=self._t("清除高亮", "Clear highlight"),
            on_click=lambda _: self.clear_selection(),
        )
        self._detail = ft.Text(size=12, selectable=True, color=ft.Colors.ON_SURFACE_VARIANT)
        self._visibility = ft.TextButton(on_click=self._toggle_visibility)
        self._reset = ft.TextButton(
            self._t("恢复全部", "Show all"), icon=ft.Icons.RESTORE_ROUNDED, on_click=self._restore
        )
        self._actions = ft.Row([self._visibility, self._reset], spacing=0, wrap=True)
        self._footer = ft.Column(
            [
                ft.Row([self._name, self._copy, self._clear], spacing=0),
                ft.Column([self._detail], scroll=ft.ScrollMode.AUTO, height=68),
                self._actions,
            ],
            spacing=3,
        )
        if not kwargs.get("expand"):
            kwargs.setdefault("height", 530)
        super().__init__(
            content=ft.Column(
                [
                    ft.Row(
                        [
                            self._summary,
                            self._tree_button,
                            self._groups_button,
                            self._layers_button,
                            self._snapshot,
                        ],
                        spacing=0,
                    ),
                    self._filter,
                    self._rows,
                    self._pager,
                    ft.Divider(height=1),
                    self._footer,
                ],
                spacing=8,
            ),
            **kwargs,
        )
        self.bind(model)

    def _t(self, zh: str, en: str) -> str:
        return zh if self._zh else en

    def did_mount(self) -> None:
        super().did_mount()
        self._attached = True

    def will_unmount(self) -> None:
        if self._selection:
            self._highlight(None)
        self._attached = False
        super().will_unmount()

    def _update(self) -> None:
        if self._attached:
            self.update()

    @property
    def selection(self) -> TreeRow | None:
        return self._selection

    @property
    def rows(self) -> tuple[TreeRow, ...]:
        """All filtered rows. Only the visible page is materialized as Flet controls."""
        return self._items

    def bind(self, model: ModelStructure | ModelView | None) -> None:
        """Bind once a player is ready. Pass None to detach from it."""
        data = model.structure if isinstance(model, ModelView) else model
        if self._selection is not None:
            self._highlight(None)
        self._player = model if isinstance(model, ModelView) else None
        self._data = data
        self._selection = None
        self._pose = None
        self._filter.value = ""
        self._offset = 0
        self._mode = "tree"
        self._rebuild()

    def on_ready(self, event: AnimationEvent[dict[str, Any]]) -> None:
        if isinstance(event.control, ModelView):
            self.bind(event.control)

    def on_hit(self, event: AnimationEvent[dict[str, Any]]) -> None:
        if event.control is self._player:
            key = event.data.get("slot") or next(iter(event.data.get("drawables", [])), None)
            if key:
                self.select_layer(key)
            else:
                self.clear_selection()

    def set_mode(self, mode: Literal["tree", "groups", "layers"]) -> None:
        if mode not in ("tree", "groups", "layers"):
            raise ValueError("Expected tree, groups or layers")
        self._mode, self._offset = mode, 0
        self._rebuild()
        self._reveal(0)

    def search(self, query: str) -> None:
        self._filter.value = query
        self._offset = 0
        self._rebuild()
        self._reveal(0)

    def _page_by(self, step: int) -> None:
        self._offset = max(0, min(max(0, len(self._items) - 1), self._offset + step * self._size))
        self._render_rows()
        self._reveal(0)

    def _rebuild(self) -> None:
        self._own()
        data = self._data
        self._snapshot.visible = self._player is not None
        self._groups_button.visible = bool(data and (data.bones or data.parts))
        spine = data and data.kind == "spine"
        self._groups_button.icon = (
            ft.Icons.POLYLINE_ROUNDED if spine else ft.Icons.CATEGORY_OUTLINED
        )
        self._groups_button.tooltip = (
            self._t("骨骼", "Bones") if spine else self._t("部件", "Parts")
        )
        self._groups_button.icon_color = (
            ft.Colors.PRIMARY if self._mode == "groups" else ft.Colors.ON_SURFACE_VARIANT
        )
        self._tree_button.icon_color = (
            ft.Colors.PRIMARY if self._mode == "tree" else ft.Colors.ON_SURFACE_VARIANT
        )
        self._layers_button.icon_color = (
            ft.Colors.PRIMARY if self._mode == "layers" else ft.Colors.ON_SURFACE_VARIANT
        )
        query = self._filter.value or ""
        if data is None:
            self._items = ()
        elif self._mode == "tree":
            self._items = data.tree(query)
        elif self._mode == "groups":
            self._items = tuple(
                row
                for row in data.tree()
                if row.kind in ("part", "bone")
                and any(
                    query.strip().casefold() in value.casefold() for value in (row.id, row.name)
                )
            )
        else:
            layers = data.list_layers(
                query, top_first=all(lay.order is not None for lay in data.layers)
            )
            if self._pose and data.kind == "spine":
                order = {slot.id: idx for idx, slot in enumerate(self._pose.layers)}
                layers = tuple(sorted(layers, key=lambda lay: order.get(lay.id, -1), reverse=True))
            self._items = tuple(TreeRow(lay.kind, lay.id, lay.name, 0) for lay in layers)
        self._render_rows()

    def _render_rows(self) -> None:
        self._own()
        total = len(self._items)
        caption = self._t("层级", "Tree") if self._mode == "tree" else self._t("图层", "Layers")
        if self._mode == "groups":
            caption = str(self._groups_button.tooltip)
        self._summary.value = f"{caption}  ·  {total}"
        offset = self._offset
        self._pager.visible = total > self._size
        self._prev.disabled = offset == 0
        self._next.disabled = offset + self._size >= total
        self._range.value = f"{offset + 1}–{min(offset + self._size, total)} / {total}"
        controls: list[ft.Control] = []
        state = self._player.state if self._player is not None else {}
        hidden = {
            "bone": set(state.get("hidden_bones", ())),
            "slot": set(state.get("hidden_slots", ())),
            "part": set(state.get("hidden_parts", ())),
            "artmesh": set(),
        }
        for item in self._items[offset : offset + self._size]:
            selected = bool(
                self._selection
                and (item.id, item.kind) == (self._selection.id, self._selection.kind)
            )
            controls.append(
                ft.Container(
                    ft.Row(
                        [
                            ft.Icon(
                                ft.Icons.VISIBILITY_OFF_OUTLINED
                                if item.id in hidden[item.kind]
                                else _ICONS[item.kind],
                                size=16,
                                color=ft.Colors.PRIMARY
                                if selected
                                else ft.Colors.ON_SURFACE_VARIANT,
                            ),
                            ft.Text(
                                item.name,
                                size=13,
                                expand=True,
                                max_lines=1,
                                overflow=ft.TextOverflow.ELLIPSIS,
                            ),
                        ],
                        spacing=8,
                    ),
                    tooltip=f"{item.kind} · {item.id}",
                    bgcolor=ft.Colors.PRIMARY_CONTAINER if selected else None,
                    margin=ft.Margin.only(left=min(item.depth, 7) * 11),
                    padding=ft.Padding.symmetric(horizontal=8, vertical=7),
                    border_radius=7,
                    on_click=lambda _, entry=item: self._select(entry),
                )
            )
        if not controls:
            controls.append(
                ft.Text(
                    self._t("无匹配项", "No matches")
                    if self._data
                    else self._t("等待模型加载", "Waiting for model"),
                    size=13,
                )
            )
        self._rows.controls = controls
        self._show_details()
        self._update()

    def _highlight(self, item: TreeRow | None) -> None:
        player = self._player
        if player is None or not player.mounted:
            return
        player.highlight_layer(item.id if item and item.kind in ("slot", "artmesh") else None)
        if isinstance(player, Spine):
            selected = item.id if item and item.kind == "bone" else None
            player.show_bones(selected is not None, selected=selected)

    def _select(self, item: TreeRow) -> None:
        self._selection = item
        self._highlight(item)
        self._render_rows()

    async def _scroll(self, index: int) -> None:
        if self._attached and self.visible and self._rows.controls:
            try:
                await self._rows.scroll_to(offset=max(0, index - 3) * 35, duration=100)
            except (RuntimeError, TimeoutError):
                # The panel can be detached while a scroll request is in flight.
                return

    def _reveal(self, index: int) -> None:
        if self._attached and self.visible:
            self.page.run_task(self._scroll, index)

    def _locate(self, kind: str, identifier: str) -> None:
        if (kind in ("slot", "artmesh") and self._mode == "groups") or (
            kind in ("part", "bone") and self._mode == "layers"
        ):
            self.set_mode("tree")
        if not any(row.kind == kind and row.id == identifier for row in self._items):
            self.search("")
        for i, row in enumerate(self._items):
            if row.kind == kind and row.id == identifier:
                self._offset = i // self._size * self._size
                self._select(row)
                self._reveal(i - self._offset)
                return
        raise KeyError(identifier)

    def select_layer(self, identifier: str) -> None:
        if self._data is None:
            raise ValueError("Bind a model first")
        self._locate(self._data.layer(identifier).kind, identifier)

    def select_bone(self, name: str) -> None:
        if self._data is None:
            raise ValueError("Bind a model first")
        self._locate("bone", self._data.bone(name).name)

    def select_part(self, identifier: str) -> None:
        if self._data is None:
            raise ValueError("Bind a model first")
        self._locate("part", self._data.part(identifier).id)

    def clear_selection(self) -> None:
        self._selection = None
        self._highlight(None)
        self._render_rows()

    def _show_details(self) -> None:
        item, data, player = self._selection, self._data, self._player
        self._actions.visible = bool(player and item and item.kind != "artmesh")
        self._clear.visible = self._copy.visible = item is not None
        if not data or not item:
            self._name.value = self._t("模型结构", "Model structure")
            if data is None:
                self._detail.value = ""
            elif data.kind == "spine":
                self._detail.value = self._t(
                    f"{len(data.bones)} 根骨骼 · {len(data.layers)} 个插槽\n选择骨骼或图层查看属性。",
                    f"{len(data.bones)} bones · {len(data.layers)} slots\nSelect an item for details.",
                )
            else:
                self._detail.value = self._t(
                    f"{len(data.parts)} 个部件 · {len(data.layers)} 个网格\n选择网格查看三角形和顶点。",
                    f"{len(data.parts)} parts · {len(data.layers)} meshes\nSelect a mesh for details.",
                )
            return
        self._name.value = item.id
        self._name.tooltip = item.id
        state = player.state if player is not None else {}
        lines = []
        hidden = False
        if item.kind == "bone":
            bone = data.bone(item.id)
            hidden = item.id in state.get("hidden_bones", {})
            lines.extend(
                [
                    self._t("父骨骼", "Parent") + "  " + (bone.parent or "—"),
                    f"X {bone.x:g}   Y {bone.y:g}   "
                    + self._t("旋转", "Rotation")
                    + f" {bone.rotation:g}°",
                    self._t("长度", "Length")
                    + f" {bone.length:g}  ·  "
                    + self._t("下属插槽", "Slots")
                    + f" {len(data.list_layers(bone=item.id))}",
                ]
            )
            if self._pose:
                x, y = self._pose.bone(item.id).start
                lines.append(f"{self._pose.time:.2f}s  ·  ({x:.1f}, {y:.1f}) px")
        elif item.kind == "part":
            part = data.part(item.id)
            hidden = item.id in state.get("hidden_parts", ())
            lines.append(part.name)
            if data.source == "cubism-core":
                lines.append(self._t("父部件", "Parent") + "  " + (part.parent or "—"))
        else:
            layer = data.layer(item.id)
            if item.kind == "slot":
                hidden = item.id in state.get("direct_hidden_slots", ())
                lines.append(self._t("骨骼", "Bone") + "  " + str(layer.bone))
                lines.extend(f"{a.skin}  ·  {a.name}" for a in data.attachments_for(item.id))
            else:
                lines.append(
                    f"{layer.vertices} "
                    + self._t("顶点", "vertices")
                    + f"  ·  {layer.triangles} "
                    + self._t("三角形", "triangles")
                )
                if layer.part is not None:
                    lines.append(self._t("部件", "Part") + "  " + data.part(layer.part).name)
                if layer.masks:
                    lines.append(self._t("遮罩", "Masks") + "  " + ", ".join(layer.masks))
            if layer.order is not None:
                lines.append(self._t("初始顺序", "Setup order") + f"  {layer.order}")
            if self._pose:
                current = self._pose.layer(item.id)
                if current.order is not None:
                    lines.insert(
                        0,
                        f"{self._pose.time:.2f}s  ·  #{current.order}  {current.attachment or '—'}",
                    )
                elif current.bounds:
                    x, y, r, b = current.bounds
                    lines.append(f"{self._pose.time:.2f}s  ·  {r - x:.1f} × {b - y:.1f} px")
        self._visibility.content = self._t("显示", "Show") if hidden else self._t("隐藏", "Hide")
        self._visibility.icon = (
            ft.Icons.VISIBILITY_OUTLINED if hidden else ft.Icons.VISIBILITY_OFF_OUTLINED
        )
        self._detail.value = "\n".join(lines)

    async def _copy_id(self, _) -> None:
        if self._selection:
            await ft.Clipboard().set(self._selection.id)

    async def _refresh(self, _) -> None:
        await self.refresh_pose()

    async def refresh_pose(self) -> None:
        """Sample the latest geometry and update the displayed draw order."""
        player = self._player
        if player is None:
            return
        try:
            pose = await player.get_pose()
        except (RenderError, ValueError) as exc:
            if self._player is player:
                self._detail.value = str(exc)
                self._update()
            return
        if self._player is player:
            self._pose = pose
            self._rebuild()

    async def _toggle_visibility(self, _) -> None:
        item, player = self._selection, self._player
        if not item or not player:
            return
        state = player.state
        if isinstance(player, Spine) and item.kind == "bone":
            player.set_bone_visible(item.id, item.id in state.get("hidden_bones", {}))
        elif isinstance(player, Spine) and item.kind == "slot":
            player.set_slot_visible(item.id, item.id in state.get("direct_hidden_slots", ()))
        elif isinstance(player, Live2D) and item.kind == "part":
            player.set_part_visible(item.id, item.id in state.get("hidden_parts", ()))
        else:
            return
        await self._applied(player)

    async def _restore(self, _) -> None:
        player = self._player
        if isinstance(player, (Spine, Live2D)):
            player.reset_visibility()
            await self._applied(player)

    async def _applied(self, player: ModelView) -> None:
        try:
            await player.flush()
        except (RuntimeError, TimeoutError) as exc:
            if player is self._player:
                self._detail.value = str(exc)
                self._update()
            return
        if player is self._player:
            self._pose = None
            self._render_rows()
