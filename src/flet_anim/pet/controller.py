"""Reusable Flet controls for a page-owned PetManager."""

from __future__ import annotations

import asyncio
from concurrent.futures import Future
from typing import Any, Literal

import flet as ft

from ..core._standalone import Standalone
from . import DesktopPet
from .manager import PetManager


class PetController(Standalone, ft.Container):
    """A desktop pet dock. Removing this control never dismisses the pets.

    Pass compact=True for a two-row layout or auto_refresh=False when the
    host already refreshes a settings panel. on_select is the dropdown callback.
    """

    def __init__(
        self,
        manager: PetManager,
        *,
        language: Literal["en", "zh"] = "en",
        compact: bool = False,
        auto_refresh: bool = True,
        on_select: Any = None,
        **layout: Any,
    ) -> None:
        if language not in ("en", "zh"):
            raise ValueError("language must be en or zh")
        self._manager = manager
        self._zh = language == "zh"
        self._auto = auto_refresh
        self._attached = False
        self._watcher: Future[Any] | None = None
        self._last: tuple[Any, ...] | None = None
        self._keys: tuple[str, ...] = ()
        self._counter = ft.Text(size=14, weight=ft.FontWeight.W_600)
        self._select = ft.Dropdown(
            expand=True,
            dense=True,
            border=ft.OutlineInputBorder(
                border_radius=10, side=ft.BorderSide(1, ft.Colors.OUTLINE_VARIANT)
            ),
            on_select=on_select or self._selected,
            content_padding=ft.Padding.symmetric(horizontal=10, vertical=9),
            text_style=ft.TextStyle(size=14),
        )
        self._toggle = ft.IconButton(
            icon=ft.Icons.PAUSE_ROUNDED, icon_size=20, on_click=self.toggle
        )
        self._eye = ft.IconButton(
            icon=ft.Icons.VISIBILITY_OUTLINED, icon_size=20, on_click=self.toggle_visibility
        )
        first: list[ft.Control] = [
            ft.Icon(ft.Icons.PETS_ROUNDED, size=20),
            self._counter,
            self._select,
        ]
        actions: list[ft.Control] = [
            self._toggle,
            self._eye,
            ft.IconButton(
                icon=ft.Icons.FILTER_CENTER_FOCUS_ROUNDED,
                icon_size=20,
                tooltip=self._t("找回桌宠并恢复鼠标操作", "Recover position and input"),
                on_click=self.recover,
            ),
            ft.IconButton(
                icon=ft.Icons.CLOSE_ROUNDED,
                icon_size=20,
                tooltip=self._t("收回选中的桌宠", "Dismiss this pet"),
                on_click=self.dismiss,
            ),
            ft.TextButton(self._t("全部收回", "Dismiss all"), on_click=self.close_all),
        ]
        content: ft.Control = (
            ft.Column([ft.Row(first), ft.Row(actions, spacing=2, wrap=True)], tight=True)
            if compact
            else ft.Row([*first, *actions], spacing=9)
        )
        super().__init__(content=content, **layout)
        self.refresh()

    def _t(self, zh: str, en: str) -> str:
        return zh if self._zh else en

    @property
    def manager(self) -> PetManager:
        return self._manager

    @property
    def selected(self) -> str | None:
        return self._select.value

    @property
    def current(self) -> DesktopPet[Any] | None:
        return self._manager.get(self.selected) if self.selected is not None else None

    def select(self, name: str) -> None:
        if name not in self._manager:
            raise KeyError(name)
        self._select.value = name
        self.refresh()

    def refresh(self) -> bool:
        """Reflect manager state. Rebuild the choices only if their names changed."""
        self._own()
        keys = tuple(self._manager)
        if self.selected not in keys:
            self._select.value = keys[-1] if keys else None
        pet = self.current
        state = (keys, self.selected, pet and pet.visible, pet and pet.player.paused)
        if state == self._last:
            return False
        self._last = state
        if keys != self._keys:
            self._select.options = [ft.DropdownOption(key=k, text=k) for k in keys]
            self._keys = keys
        self.visible = bool(keys)
        self._counter.value = self._t(f"桌面上  {len(keys)}", f"Pets  {len(keys)}")
        if pet:
            paused = pet.player.paused
            self._toggle.icon = ft.Icons.PLAY_ARROW_ROUNDED if paused else ft.Icons.PAUSE_ROUNDED
            self._toggle.tooltip = (
                self._t("播放桌宠", "Play") if paused else self._t("暂停桌宠", "Pause")
            )
            self._eye.icon = (
                ft.Icons.VISIBILITY_OUTLINED if pet.visible else ft.Icons.VISIBILITY_OFF_OUTLINED
            )
            self._eye.tooltip = (
                self._t("暂时隐藏", "Hide") if pet.visible else self._t("重新显示", "Show")
            )
        if self._attached:
            self.update()
        return True

    async def _selected(self, event: Any) -> None:
        self.refresh()

    async def toggle(self, event: Any = None) -> None:
        if pet := self.current:
            pet.play() if pet.player.paused else pet.pause()
            self.refresh()

    async def toggle_visibility(self, event: Any = None) -> None:
        if pet := self.current:
            if pet.visible:
                await pet.hide()
            else:
                await pet.show()
            self.refresh()

    async def recover(self, event: Any = None) -> None:
        if pet := self.current:
            await pet.recover()
            self.refresh()

    async def dismiss(self, event: Any = None) -> None:
        if pet := self.current:
            try:
                await pet.close()
            finally:
                self.refresh()

    async def close_all(self, event: Any = None) -> None:
        try:
            await self._manager.close_all()
        finally:
            self.refresh()

    def did_mount(self) -> None:
        super().did_mount()
        self._attached = True
        if self._auto:
            self._watcher = self.page.run_task(self._watch)

    async def _watch(self) -> None:
        while self._attached:
            self.refresh()
            if self._manager.closed and not self._manager:
                return
            await asyncio.sleep(0.25)

    def will_unmount(self) -> None:
        self._attached = False
        if self._watcher is not None:
            self._watcher.cancel()
            self._watcher = None
        super().will_unmount()
