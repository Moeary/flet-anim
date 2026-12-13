"""Desktop companion controls shared by Studio and the dedicated pet demo."""

import asyncio
import sys
from contextlib import suppress
from pathlib import Path

import flet as ft

import flet_anim as anim

BG, CARD, EDGE, INK, DIM, MINT = "#0B111B", "#141E2C", "#2A394B", "#EFF6FC", "#99AFC4", "#64E9D2"
MODES = {
    "floating": ("透明浮窗", ft.Icons.PICTURE_IN_PICTURE_ALT_ROUNDED, "透明背景，默认置顶。"),
    "desktop": ("普通桌面", ft.Icons.DESKTOP_WINDOWS_ROUNDED, "透明背景，其他窗口可以盖住它。"),
    "compatible": (
        "兼容模式",
        ft.Icons.FILTER_NONE_ROUNDED,
        "兼容绘制，适用于透明效果异常的环境。",
    ),
    "panel": ("纯色面板", ft.Icons.CROP_SQUARE_ROUNDED, "深色背景，方便在浅色界面上查看。"),
}


def label(value, size=13, color=DIM, bold=False, **more):
    return ft.Text(
        value, size=size, color=color, weight=ft.FontWeight.W_600 if bold else None, **more
    )


def field(handler):
    return ft.Dropdown(
        expand=True,
        dense=True,
        text_style=ft.TextStyle(size=14),
        content_padding=ft.Padding.symmetric(horizontal=10, vertical=10),
        on_select=handler,
        filled=True,
        fill_color=BG,
        border=ft.OutlineInputBorder(border_radius=10, side=ft.BorderSide(1, EDGE)),
    )


def options(select, values, current):
    select.options = [ft.DropdownOption(key=k, text=v) for k, v in values]
    select.value = current
    select.disabled = not values


def icon(symbol, hint, fn, color=DIM):
    return ft.IconButton(icon=symbol, tooltip=hint, icon_color=color, on_click=fn, icon_size=20)


def reaction(player, choice):
    if choice == "off":
        return
    if isinstance(player, anim.Spine) and player.animations:
        names = player.animations
        action = next((k for k in names if k.lower() in ("wave", "tap", "hello")), None)
        if action is None:
            action = next((k for k in names if k != player.state.get("animation")), names[0])
        player.play_once(names[int(choice)] if choice != "auto" else action)
    elif isinstance(player, anim.Live2D):
        if player.motions:
            motion = next((m for m in player.motions if "tap" in m[0].lower()), player.motions[0])
            player.play_once(*(player.motions[int(choice)] if choice != "auto" else motion))
        elif player.expressions:
            player.set_expression(player.expressions[0], duration=1.2)
        player.play()
    else:
        player.restart()


class PetPanel:
    def __init__(self, studio):
        self.studio = studio
        self.page = studio.page
        self.items = {}
        self.serial = 0
        self.mode = "floating"
        self._busy = False
        self._spinner = None
        self._changing = False
        self._previous = None
        self._closing = False
        self._destroying = False
        self._hidden = asyncio.Event()
        self._pending = None
        self.select = field(self.select_pet)
        self.toggle = icon(ft.Icons.PAUSE_ROUNDED, "暂停桌宠", self.play)
        self.eye = icon(ft.Icons.VISIBILITY_OUTLINED, "暂时隐藏", self.visibility)
        self.home = icon(
            ft.Icons.FILTER_CENTER_FOCUS_ROUNDED, "找回桌宠并恢复鼠标操作", self.recover
        )
        self.dismiss = icon(ft.Icons.CLOSE_ROUNDED, "收回选中的桌宠", self.remove, "#FFB9B2")
        self.counter = label("桌面上", 14, INK, True)
        self.dock = ft.Container(
            ft.Row(
                [
                    ft.Icon(ft.Icons.PETS_ROUNDED, color=MINT, size=20),
                    self.counter,
                    self.select,
                    self.toggle,
                    self.eye,
                    self.home,
                    self.dismiss,
                    ft.TextButton("全部收回", on_click=self.close_all),
                ],
                spacing=5,
            ),
            bgcolor=CARD,
            border=ft.Border.all(1, EDGE),
            padding=ft.Padding.symmetric(horizontal=16, vertical=8),
            border_radius=14,
            visible=False,
        )
        self.scale = self._slider(50, 200, 30, 100)
        self.opacity = self._slider(10, 100, 18, 100)
        self.scale_text = label("100%", 13, MINT, True)
        self.opacity_text = label("100%", 13, MINT, True)
        self.pin = ft.Switch(label="置顶", value=True, on_change=self.changed)
        self.lock = ft.Switch(label="锁定位置", value=False, on_change=self.changed)
        self.pass_through = ft.Switch(label="点击穿透", value=False, on_change=self.changed)
        self.mirror = ft.Switch(label="镜像", value=False, on_change=self.changed)
        self.buttons = {}
        self.explain = label("")
        self.target = label(
            "新伙伴", 14, INK, True, expand=True, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS
        )
        self.action = field(self.action_changed)
        self.outfit = field(self.outfit_changed)
        self.action_row = ft.Row([label("动作"), self.action], visible=False)
        self.outfit_label = label("皮肤")
        self.outfit_row = ft.Row([self.outfit_label, self.outfit], visible=False)
        self.call = ft.FilledButton(
            "召唤到桌面",
            icon=ft.Icons.OPEN_IN_NEW_ROUNDED,
            on_click=self.summon,
            style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=12)),
            bgcolor=MINT,
            color=BG,
            height=46,
            expand=True,
        )
        self.guide = label("拖动移动，滚轮缩放，中键暂停，右键收回。", 12)
        self.note = label("桌面伙伴", 18, INK, True, expand=True)
        self._mode_buttons()
        self.settings = ft.Column(
            [
                ft.Row([self.buttons["floating"], self.buttons["desktop"]]),
                ft.Row([self.buttons["compatible"], self.buttons["panel"]]),
                self.explain,
                ft.Row([label("桌宠大小", 14, INK, True, expand=True), self.scale_text]),
                self.scale,
                ft.Row([label("不透明度", 14, INK, True, expand=True), self.opacity_text]),
                self.opacity,
                ft.Row([self.pin, self.lock], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                ft.Row(
                    [self.mirror, self.pass_through],
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                ),
                self.guide,
            ],
            spacing=8,
        )
        self.reaction = field(self.response_changed)
        self.result = label(
            "点按桌宠，查看命中的图层。", 12, max_lines=3, overflow=ft.TextOverflow.ELLIPSIS
        )
        self.test_reaction = ft.OutlinedButton(
            "试播互动", icon=ft.Icons.WAVING_HAND_ROUNDED, on_click=self.react
        )
        self.blink = ft.Switch(label="眨眼", value=True, on_change=self.auto_changed)
        self.breath = ft.Switch(label="呼吸", value=True, on_change=self.auto_changed)
        self.auto = ft.Row([self.blink, self.breath], alignment=ft.MainAxisAlignment.SPACE_BETWEEN)
        self.interactions = {}
        self.actions = ft.Column(
            [
                self.action_row,
                self.outfit_row,
                self.auto,
                ft.Divider(height=1, color=EDGE),
                label("点击桌宠时", 14, INK, True),
                ft.Row([self.reaction]),
                self.test_reaction,
                self.result,
            ],
            spacing=12,
            visible=False,
        )
        self.switch = ft.TextButton(
            "互动",
            icon=ft.Icons.TOUCH_APP_ROUNDED,
            on_click=lambda _: self.show_actions(not self.actions.visible),
            visible=False,
        )
        self.panel = ft.Container(
            ft.Column(
                [
                    ft.Row(
                        [
                            self.note,
                            icon(
                                ft.Icons.CREATE_NEW_FOLDER_OUTLINED,
                                "从目录添加模型",
                                self.add_folder,
                            ),
                            icon(
                                ft.Icons.CLOSE_ROUNDED, "返回播放设置", lambda _: self.show(False)
                            ),
                        ]
                    ),
                    ft.Row([self.call]),
                    ft.Column(
                        [
                            ft.Row([self.target, self.switch], height=34),
                            ft.Divider(height=1, color=EDGE),
                            self.settings,
                            self.actions,
                        ],
                        spacing=9,
                        expand=True,
                        scroll=ft.ScrollMode.AUTO,
                    ),
                ],
                spacing=12,
            ),
            bgcolor=CARD,
            border=ft.Border.all(1, EDGE),
            padding=18,
            border_radius=18,
            width=330,
            visible=False,
        )
        self._paint_modes()

    @property
    def current(self):
        return self.items.get(self.select.value, (None, None))[1]

    def _slider(self, low, high, steps, value):
        return ft.Slider(
            min=low,
            max=high,
            divisions=steps,
            value=value,
            height=24,
            padding=ft.Padding.symmetric(horizontal=8),
            active_color=MINT,
            inactive_color=EDGE,
            thumb_color=MINT,
            on_change_start=self.changing,
            on_change=self.meter,
            on_change_end=self.changed,
        )

    def changing(self, e):
        self._changing = True

    def meter(self, e=None):
        self.scale_text.value = f"{self.scale.value:.0f}%"
        self.opacity_text.value = f"{self.opacity.value:.0f}%"

    def _mode_buttons(self):
        def choose(key):
            async def selected(e):
                await self.set_mode(key)

            return selected

        for key, (title, symbol, _) in MODES.items():
            self.buttons[key] = ft.Container(
                ft.Row(
                    [ft.Icon(symbol, size=17), label(title, 13, INK, True)],
                    spacing=7,
                    alignment=ft.MainAxisAlignment.CENTER,
                ),
                height=42,
                expand=True,
                border_radius=11,
                on_click=choose(key),
            )

    def _paint_modes(self):
        for key, button in self.buttons.items():
            active = key == self.mode
            button.bgcolor = "#173A40" if active else BG
            button.border = ft.Border.all(1, MINT if active else EDGE)
            button.content.controls[0].color = MINT if active else DIM
            button.content.controls[1].color = MINT if active else INK
        self.explain.value = MODES[self.mode][2]

    def show(self, visible=True):
        self.panel.visible = visible
        self.studio.right.visible = not visible
        self.studio.pet_button.selected = visible
        self.studio.caption.value = "  /  桌面伙伴" if visible else "  /  动画预览"
        self.refresh()
        self.page.update()

    def preview_changed(self):
        ready = (
            isinstance(self.studio.current, anim.AnimationView)
            and self.studio.current.frames_rendered > 0
        )
        self.call.disabled = self._busy or not ready or self._closing
        self.call.content = (
            "正在召唤…" if self._busy else "召唤到桌面" if ready else "等待可用的预览"
        )
        if isinstance(self.studio.current, anim.Rive):
            self.call.content = "Rive 仅支持页面播放"
        self.call.tooltip = self.studio.file.value
        if not self.current:
            self.target.value = f"待召唤 · {self.studio.file.value}"

    def refresh(self):
        selected = self.select.value
        if selected not in self.items:
            selected = next(reversed(self.items), None)
        options(
            self.select,
            [(k, f"{heading}   ·   {k}") for k, (heading, _) in self.items.items()],
            selected,
        )
        self.dock.visible = bool(self.items)
        self.counter.value = f"桌面上  {len(self.items)}"
        self._previous = None
        self.sync()
        self.preview_changed()
        pet = self.current
        actor = pet.player if pet else None
        self.action_row.visible = self.outfit_row.visible = False
        self.switch.visible = pet is not None
        self.auto.visible = isinstance(actor, anim.Live2D)
        if not pet:
            self.show_actions(False)
            return
        prefs = self.interactions[pet]
        items = [("auto", "自动互动"), ("off", "关闭互动")]
        if isinstance(actor, anim.Spine):
            items.extend((str(i), n) for i, n in enumerate(actor.animations))
            options(self.action, [(n, n) for n in actor.animations], actor.state.get("animation"))
            options(self.outfit, [(n, n) for n in actor.skins], actor.state.get("skin"))
            self.outfit_label.value = "皮肤"
            self.action_row.visible = bool(actor.animations)
            self.outfit_row.visible = bool(actor.skins)
        elif isinstance(actor, anim.Live2D):
            self.blink.value = prefs["blink"]
            self.breath.value = prefs["breath"]
            items.extend(
                (str(i), f"{g or 'Motion'} / {j + 1}") for i, (g, j) in enumerate(actor.motions)
            )
            options(
                self.action,
                [("none", "待机")]
                + [
                    (str(i), f"{g or 'Motion'} / {j + 1}") for i, (g, j) in enumerate(actor.motions)
                ],
                prefs["motion"],
            )
            options(
                self.outfit,
                [("none", "默认")] + [(n, n) for n in actor.expressions],
                prefs["expression"],
            )
            self.outfit_label.value = "表情"
            self.action_row.visible = bool(actor.motions)
            self.outfit_row.visible = bool(actor.expressions)

        options(self.reaction, items, prefs["reaction"])
        self.test_reaction.disabled = prefs["reaction"] == "off"
        self.result.value = prefs["hit"]

    def show_actions(self, value):
        self.actions.visible = value and self.current is not None
        self.settings.visible = not self.actions.visible
        self.switch.content = "窗口" if self.actions.visible else "互动"
        self.switch.icon = (
            ft.Icons.TUNE_ROUNDED if self.actions.visible else ft.Icons.TOUCH_APP_ROUNDED
        )

    def hit(self, event):
        for pet, prefs in self.interactions.items():
            if pet.player is event.control:
                data = event.data
                key = data.get("slot") or next(iter(data.get("drawables", [])), None)
                prefs["hit"] = f"上次命中 · {key}" if key else "已点按角色"
                if pet is self.current:
                    self.result.value = prefs["hit"]
                    if self.actions.visible and self.panel.visible:
                        self.result.update()
                reaction(pet.player, prefs["reaction"])
                break

    async def react(self, event):
        if pet := self.current:
            reaction(pet.player, self.interactions[pet]["reaction"])

    async def response_changed(self, event):
        if pet := self.current:
            self.interactions[pet]["reaction"] = event.control.value
            self.test_reaction.disabled = event.control.value == "off"

    async def auto_changed(self, event):
        if (pet := self.current) and isinstance(pet.player, anim.Live2D):
            prefs = self.interactions[pet]
            prefs["blink"], prefs["breath"] = self.blink.value, self.breath.value
            pet.player.set_auto_blink(self.blink.value)
            pet.player.set_auto_breath(self.breath.value)

    def sync(self):
        pet = self.current
        if not pet or self._changing:
            return False
        opts = pet.settings
        stamp = (self.select.value, opts, pet.player.paused)
        if self._previous == stamp:
            return False
        self._previous = stamp
        self.mode = opts.mode
        self.pin.value = opts.pinned
        self.mirror.value = opts.mirror
        self.lock.value = not opts.draggable
        self.pass_through.value = opts.click_through
        self.scale.value = min(200, max(50, round(opts.scale * 100)))
        self.opacity.value = round(opts.opacity * 100)
        self.meter()
        self.scale_text.value = f"{opts.scale:.0%}"
        self._paint_modes()
        name = self.items[self.select.value][0]
        self.target.value = f"{name}  ·  {pet.size[0]} × {pet.size[1]}"
        self.toggle.icon = (
            ft.Icons.PLAY_ARROW_ROUNDED if pet.player.paused else ft.Icons.PAUSE_ROUNDED
        )
        self.toggle.tooltip = "播放桌宠" if pet.player.paused else "暂停桌宠"
        self.eye.icon = (
            ft.Icons.VISIBILITY_OUTLINED if pet.visible else ft.Icons.VISIBILITY_OFF_OUTLINED
        )
        self.eye.tooltip = "暂时隐藏" if pet.visible else "重新显示"
        self.guide.value = (
            "已穿透。用下方的定位按钮找回桌宠。"
            if opts.click_through
            else "左键拖动，滚轮缩放，中键暂停，右键收回。"
        )
        return True

    async def add_folder(self, event):
        path = await ft.FilePicker().get_directory_path(
            dialog_title="选择 Live2D 或 Spine 模型目录"
        )
        if path:
            try:
                count = await self.studio.add_models(Path(path))
                message = f"找到 {count} 个模型，可在上方列表中切换。"
            except OSError as exc:
                message = f"读取目录失败 · {exc}"
            self.page.show_dialog(ft.SnackBar(ft.Text(message)))

    def _new_player(self):
        source = self.studio.current
        opts = dict(
            width=320, height=320, fps=min(60, source.fps), speed=source.speed, on_hit=self.hit
        )
        name = self.studio.file.value
        path = Path(source.src)
        if isinstance(source, anim.Spine):
            return name, source.clone(fit=0.84, autoplay=True, **opts)
        elif isinstance(source, anim.Live2D):
            motion = self.studio.motion_map.get(self.studio.animation.value)
            if motion is not None:
                opts.update(motion=motion, loop=True)
        elif isinstance(source, anim.DragonBones):
            opts.update(
                animation=source.state.get("animation"),
                skin=source.state.get("skin"),
                atlas=self.studio.atlas,
            )
        elif isinstance(source, (anim.Aseprite, anim.SpriteSheet)):
            opts.update(tag=source.state.get("animation"))
        player = (
            source.clone(autoplay=True, **opts)
            if isinstance(source, anim.Live2D)
            else anim.Player(path, **opts)
        )
        if isinstance(player, anim.Live2D) and self.studio.appearance.value not in ("none", None):
            player.set_expression(self.studio.appearance.value)
        return name, player

    async def summon(self, event=None):
        if self._busy or self._closing or self.call.disabled:
            return
        self._busy = True
        self._pending = asyncio.current_task()
        self.preview_changed()
        self.page.update()
        try:
            name, player = self._new_player()
            expression = self.studio.appearance.value or "none"
            motion = self.studio.animation.value or "none"
            old = self.current
            x = y = None
            if old and old.settings.x is not None and old.settings.y is not None:
                x = old.settings.x - round(218 * self.scale.value / 100)
                y = old.settings.y
                if x < 0 and old.settings.x >= 0:
                    x = y = None
            pet = await anim.summon(
                player,
                page=self.page,
                on_close=self.closed,
                x=x,
                y=y,
                mode=self.mode,
                topmost=self.pin.value,
                draggable=not self.lock.value,
                click_through=self.pass_through.value,
                scale=self.scale.value / 100,
                mirror=self.mirror.value,
                opacity=self.opacity.value / 100,
            )
            if self._closing or pet.closed:
                await pet.close()
                return
            self.serial += 1
            key = str(self.serial)
            self.items[key] = (name, pet)
            self.interactions[pet] = {
                "reaction": "auto",
                "hit": "点按桌宠，查看命中的图层。",
                "blink": True,
                "breath": True,
                "expression": expression,
                "motion": motion,
            }
            self.select.value = key
            if not self._spinner or self._spinner.done():
                self._spinner = self.page.run_task(self._monitor)
        except (ValueError, RuntimeError, TypeError, OSError) as exc:
            if not self._closing:
                self.page.show_dialog(
                    ft.SnackBar(ft.Text(f"召唤失败 · {exc or type(exc).__name__}"))
                )
        finally:
            self._busy = False
            self._pending = None
            if not self._closing:
                self.refresh()
                self.page.update()

    async def _monitor(self):
        while self.items and not self._closing:
            if self.sync():
                self.page.update()
            await asyncio.sleep(0.22)

    def closed(self, pet):
        key = next((key for key, (_, v) in self.items.items() if v is pet), None)
        if key is None:
            return
        del self.items[key]
        self.interactions.pop(pet, None)
        if not self._closing:
            if pet.last_error:
                self.page.show_dialog(ft.SnackBar(ft.Text(f"桌宠已关闭 · {pet.last_error}")))
            self.refresh()
            self.page.update()

    async def select_pet(self, e):
        self.show(True)

    async def set_mode(self, key):
        self.mode = key
        self.pin.value = key == "floating"
        self._paint_modes()
        await self.changed()

    async def changed(self, e=None):
        self._changing = False
        self.meter()
        if (pet := self.current) and not pet.closed:
            try:
                await pet.configure(
                    mode=self.mode,
                    topmost=self.pin.value,
                    draggable=not self.lock.value,
                    mirror=self.mirror.value,
                    click_through=self.pass_through.value,
                    opacity=self.opacity.value / 100,
                    scale=self.scale.value / 100
                    if e is None or e.control is self.scale
                    else pet.settings.scale,
                )
            except (OSError, RuntimeError, ValueError) as exc:
                if not pet.closed:
                    self.page.show_dialog(ft.SnackBar(ft.Text(f"无法更新桌宠 · {exc}")))
            self._previous = None
            self.sync()
        self.page.update()

    async def action_changed(self, e):
        if pet := self.current:
            player = pet.player
            action = e.control.value
            self.interactions[pet]["motion"] = action
            if isinstance(player, anim.Spine):
                player.set_animation(action, mix=0.12)
            elif isinstance(player, anim.Live2D):
                if action == "none":
                    player.stop_motion()
                else:
                    player.play_motion(*player.motions[int(action)], loop=True)
            player.resume()
            self.sync()

    async def outfit_changed(self, e):
        if pet := self.current:
            player = pet.player
            value = e.control.value
            self.interactions[pet]["expression"] = value
            if isinstance(player, anim.Spine):
                player.set_skin(value)
            elif isinstance(player, anim.Live2D):
                player.set_expression(None if value == "none" else value)

    async def play(self, e=None):
        if pet := self.current:
            pet.play() if pet.player.paused else pet.pause()
            self.sync()

    async def visibility(self, e=None):
        if pet := self.current:
            if pet.visible:
                await pet.hide()
            else:
                await pet.show()
            self.sync()

    async def recover(self, e=None):
        if pet := self.current:
            await pet.recover()
            self.sync()

    async def remove(self, e=None):
        if pet := self.current:
            await pet.close()

    async def close_all(self, event=None):
        await asyncio.gather(*(pet.close() for _, pet in list(self.items.values())))

    async def shutdown(self):
        if self._closing:
            return
        self._closing = True
        if self._pending is not None and self._pending is not asyncio.current_task():
            task = self._pending
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        await self.close_all()
        model, self.studio.current = self.studio.current, None
        if model:
            model.pause()
        self.page.controls.clear()
        # On GTK, wait for an empty Flutter scene to replace the last streamed
        # texture before the native view and its renderer are disposed.
        if sys.platform == "linux" and self.page.app_visible:
            empty = ft.Screenshot(content=ft.Container(width=4, height=4, bgcolor=BG))
            self.page.add(empty)
            with suppress(TimeoutError, RuntimeError, OSError):
                await asyncio.wait_for(empty.capture(pixel_ratio=1), timeout=4)
        else:
            self.page.update()
        if isinstance(model, anim.AnimationView):
            await model.wait_closed()
        if sys.platform == "linux":
            self.page.window.visible = False
            self.page.update()
            with suppress(TimeoutError):
                await asyncio.wait_for(self._hidden.wait(), timeout=1)
            # GTK's hide signal precedes the compositor's release of the frame.
            await asyncio.sleep(0.2)

    async def close_window(self):
        """Native close requests and automated runs share one shutdown path."""
        if self._destroying:
            return
        self._destroying = True
        try:
            await self.shutdown()
        finally:
            await self.page.window.destroy()

    async def window_event(self, event):
        if event.type == ft.WindowEventType.HIDE:
            self._hidden.set()
        elif event.type == ft.WindowEventType.SHOW:
            self._hidden.clear()
        elif event.type == ft.WindowEventType.CLOSE and not self._closing:
            await self.close_window()
