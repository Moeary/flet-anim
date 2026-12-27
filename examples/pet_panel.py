"""Desktop companion controls shared by Studio and the dedicated pet demo."""

import asyncio
import sys
from pathlib import Path

import flet as ft

import flet_anim as anim

BG, CARD, EDGE, INK, DIM, MINT = "#0B111B", "#141E2C", "#2A394B", "#EFF6FC", "#99AFC4", "#64E9D2"
MODES = {
    "floating": ("透明浮窗", ft.Icons.PICTURE_IN_PICTURE_ALT_ROUNDED, "透明背景，默认置顶。"),
    "desktop": ("普通桌面", ft.Icons.DESKTOP_WINDOWS_ROUNDED, "透明背景，其他窗口可以盖住它。"),
    "wallpaper": (
        "壁纸模式",
        ft.Icons.WALLPAPER_ROUNDED,
        "留在桌面图片上方，普通应用下方。鼠标点击会穿透。",
    ),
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


def response(player, choice):
    """Turn a dropdown selection into a portable tap rule."""
    if choice == "off":
        return {}
    if not isinstance(player, anim.ModelView):
        return {}
    if isinstance(player, anim.Live2D) and choice.startswith("expr:"):
        return {"expression": choice[5:], "duration": 1.2}
    if player.actions:
        if choice != "auto":
            return {"motion": player.actions[int(choice)].motion}
        current = (
            player.state.get("animation")
            if isinstance(player, anim.Spine)
            else tuple(player.state.get("motion") or ())
        )
        selected = next((a for a in player.actions if a.motion != current), player.actions[0])
        return {"motion": selected.motion}
    if isinstance(player, anim.Live2D) and player.expressions:
        return {"expression": player.expressions[0], "duration": 1.2}
    return {}


def reaction(player, choice):
    if choice == "off":
        return
    action = response(player, choice)
    if "motion" in action:
        player.play_action(action["motion"], once=True)
    elif "expression" in action:
        player.set_expression(action["expression"], duration=action["duration"])
        player.play()
    else:
        player.restart()


class PetPanel:
    def __init__(self, studio):
        self.studio = studio
        self.page = studio.page
        self.items = anim.PetManager(self.page, on_close=self.closed)
        self.serial = 0
        self.mode = "floating"
        self._input_before_wallpaper = (False, False)
        self._busy = False
        self._spinner = None
        self._changing = False
        self._previous = None
        self._closing = False
        self._destroying = False
        self._pending = None
        self.dock = anim.PetController(
            self.items,
            language="zh",
            on_select=self.select_pet,
            auto_refresh=False,
            bgcolor=CARD,
            border=ft.Border.all(1, EDGE),
            padding=ft.Padding.symmetric(horizontal=16, vertical=8),
            border_radius=14,
        )
        self.save_button = icon(ft.Icons.SAVE_OUTLINED, "保存桌宠布局", self.save_dialog)
        self.restore_button = icon(
            ft.Icons.RESTORE_ROUNDED, "恢复布局，替换同名桌宠", self.restore_dialog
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
                ft.Row([self.buttons["wallpaper"]]),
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
        self.area = field(self.area_changed)
        self.area_row = ft.Row([label("区域"), self.area], visible=False)
        self.follow = ft.Switch(label="跟随光标", value=True, on_change=self.follow_changed)
        self.random = ft.Switch(label="随机动作", value=False, on_change=self.random_changed)
        self.behavior = ft.Row(
            [self.follow, self.random], alignment=ft.MainAxisAlignment.SPACE_BETWEEN
        )
        self.result = label(
            "点按桌宠，查看命中的图层。", 12, max_lines=3, overflow=ft.TextOverflow.ELLIPSIS
        )
        self.test_reaction = ft.TextButton(
            "试播互动", icon=ft.Icons.WAVING_HAND_ROUNDED, on_click=self.react
        )
        self.blink = ft.Switch(label="眨眼", value=True, on_change=self.auto_changed)
        self.breath = ft.Switch(label="呼吸", value=True, on_change=self.auto_changed)
        self.auto = ft.Row([self.blink, self.breath], alignment=ft.MainAxisAlignment.SPACE_BETWEEN)
        self.interactions = {}
        self.pointer_actions = ft.Column(
            [
                ft.Divider(height=1, color=EDGE),
                ft.Row(
                    [label("点击桌宠时", 14, INK, True, expand=True), self.test_reaction], height=34
                ),
                self.area_row,
                ft.Row([self.reaction]),
                self.result,
            ],
            spacing=8,
        )
        self.actions = ft.Column(
            [
                self.action_row,
                self.outfit_row,
                self.auto,
                self.behavior,
                self.pointer_actions,
            ],
            spacing=8,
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
                            self.save_button,
                            self.restore_button,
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
        return self.dock.current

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
        wallpaper = self.mode == "wallpaper"
        self.pin.disabled = self.lock.disabled = self.pass_through.disabled = wallpaper
        self.follow.disabled = wallpaper
        self.pointer_actions.visible = not wallpaper
        if wallpaper:
            self.pin.value = False
            self.lock.value = self.pass_through.value = True
            self.guide.value = "先在普通桌面模式拖到合适位置，再切回壁纸。用下方控制栏暂停或收回。"
        elif self.pass_through.value:
            self.guide.value = "已穿透。用下方的定位按钮找回桌宠。"
        else:
            self.guide.value = "左键拖动，滚轮缩放，中键暂停，右键收回。"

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
        if ready and not self._busy and self.mode == "wallpaper":
            self.call.content = "添加到壁纸层"
        if isinstance(self.studio.current, anim.Rive):
            self.call.content = "Rive 仅支持页面播放"
        self.call.tooltip = self.studio.file.value
        self.save_button.disabled = self._busy or self._closing or not self.items
        self.restore_button.disabled = self._busy or self._closing
        if not self.current:
            self.target.value = f"待召唤 · {self.studio.file.value}"

    def refresh(self):
        self.dock.refresh()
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
        if pet not in self.interactions:
            self._attach(pet)
        prefs = self.interactions[pet]
        items = [
            ("auto", "自动互动"),
            ("off", "关闭互动" if prefs["area"] == "*" else "使用默认反应"),
        ]
        self.behavior.visible = self.area_row.visible = isinstance(actor, anim.ModelView)
        self.follow.visible = isinstance(actor, anim.Live2D)
        regions = [("*", "任意命中部位")]
        if isinstance(actor, anim.ModelView):
            self.random.value = actor.behavior.interval is not None
            if isinstance(actor, anim.Live2D):
                self.follow.value = actor.follows_cursor
                regions.extend((k, f"点击区 · {k}") for k in actor.info.get("hit_areas", []))
                regions.extend((k, f"部件 · {k}") for k in actor.info.get("parts", []))
            elif actor.info.get("structure"):
                regions.extend((k.id, f"插槽 · {k.id}") for k in actor.structure.layers)
                regions.extend((k.name, f"骨骼 · {k.name}") for k in actor.structure.bones)
            if prefs.get("last"):
                regions.insert(1, (prefs["last"], f"上次命中 · {prefs['last']}"))
            regions.extend((t.target, t.target) for t in actor.behavior.taps)
            unique = {}
            for k, title in regions:
                unique.setdefault(k, title)
            options(self.area, list(unique.items()), prefs["area"])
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
            items.extend((f"expr:{name}", f"表情 · {name}") for name in actor.expressions)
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
                if key and key != prefs.get("last"):
                    prefs["last"] = key
                    if pet is self.current and self.actions.visible:
                        self.refresh()
                        self.page.update()
                if pet is self.current:
                    self.result.value = prefs["hit"]
                    if self.actions.visible and self.panel.visible:
                        self.result.update()
                if not isinstance(pet.player, anim.ModelView):
                    reaction(pet.player, prefs["reaction"])
                break

    async def react(self, event):
        if pet := self.current:
            reaction(pet.player, self.interactions[pet]["reaction"])

    @staticmethod
    def _choice(actor, area):
        rule = next((rule for rule in actor.behavior.taps if rule.target == area), None)
        if not rule:
            return "off"
        if rule.expression:
            return "expr:" + rule.expression
        choices = actor.animations if isinstance(actor, anim.Spine) else actor.motions
        return str(choices.index(rule.motion)) if rule.motion in choices else "off"

    async def area_changed(self, event):
        if pet := self.current:
            prefs = self.interactions[pet]
            prefs["area"] = event.control.value
            prefs["reaction"] = self._choice(pet.player, prefs["area"])
            self.refresh()
            self.page.update()

    async def response_changed(self, event):
        if pet := self.current:
            prefs = self.interactions[pet]
            choice = event.control.value
            prefs["reaction"] = choice
            if isinstance(pet.player, anim.ModelView):
                action = response(pet.player, choice)
                if action:
                    pet.player.on_tap(prefs["area"], **action)
                else:
                    pet.player.behavior.remove_tap(prefs["area"])
            self.test_reaction.disabled = choice == "off"

    async def follow_changed(self, event):
        if (pet := self.current) and isinstance(pet.player, anim.Live2D):
            pet.player.follow_cursor(event.control.value)

    async def random_changed(self, event):
        if (pet := self.current) and isinstance(pet.player, anim.ModelView):
            if event.control.value:
                pet.player.behavior.random_motion(interval=(15, 60))
            else:
                pet.player.behavior.stop_random()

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
        stamp = (self.dock.selected, opts, pet.player.paused)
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
        self.dock.refresh()
        self.target.value = f"{self.dock.selected}  ·  {pet.size[0]} × {pet.size[1]}"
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
        if self.mode == "wallpaper":
            opts.update(fps=min(24, source.fps))
            if sys.platform == "darwin":
                opts.update(pixel_ratio=2)
        name = self.studio.file.value
        path = Path(source.src)
        if isinstance(source, anim.Spine):
            return name, source.clone(fit=0.84, autoplay=True, **opts)
        elif isinstance(source, anim.Live2D):
            motion = self.studio.animation.selection
            if motion is None and self.mode == "wallpaper":
                from flet_anim.live2d.resources import desktop_motion

                motion = desktop_motion(path)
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
        if isinstance(player, anim.Live2D) and self.studio.appearance.selection:
            player.set_expression(self.studio.appearance.selection)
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
            expression = self.studio.appearance.selection or "none"
            motion = self.studio.animation.value or "none"
            old = self.current
            x = y = None
            if old and old.settings.x is not None and old.settings.y is not None:
                x = old.settings.x - round(218 * self.scale.value / 100)
                y = old.settings.y
                if x < 0 and old.settings.x >= 0:
                    x = y = None
            self.serial += 1
            key = f"{name.strip()} · {self.serial}"
            while key in self.items:
                self.serial += 1
                key = f"{name.strip()} · {self.serial}"
            pet = await self.items.summon(
                key,
                player,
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
            self._attach(pet, new=True, motion=motion, expression=expression)
            self.dock.select(key)
            self._watch()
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

    def _attach(self, pet, *, new=False, motion=None, expression="none"):
        player = pet.player
        player.on_hit = self.hit
        choice = "auto"
        if isinstance(player, anim.ModelView):
            if new:
                if action := response(player, choice):
                    player.on_tap("*", **action)
            else:
                choice = self._choice(player, "*")
            if isinstance(player, anim.Live2D) and motion is None:
                active = tuple(player.state.get("motion") or ())
                motion = str(player.motions.index(active)) if active in player.motions else "none"
        self.interactions[pet] = {
            "area": "*",
            "reaction": choice,
            "hit": "点按桌宠，查看命中的图层。",
            "blink": player.state.get("auto_blink", True),
            "breath": player.state.get("auto_breath", True),
            "expression": player.state.get("expression") or expression,
            "motion": motion or "none",
        }

    def _watch(self):
        if not self._spinner or self._spinner.done():
            self._spinner = self.page.run_task(self._monitor)

    async def save_dialog(self, event=None):
        if self._closing or self._busy:
            return
        path = await ft.FilePicker().save_file(
            dialog_title="保存桌宠布局",
            file_name="pets.json",
            file_type=ft.FilePickerFileType.CUSTOM,
            allowed_extensions=["json"],
        )
        if not path or self._closing:
            return
        try:
            await self.items.save(Path(path))
            message = f"已保存 {len(self.items)} 个桌宠"
        except (ValueError, TypeError, OSError, RuntimeError) as exc:
            message = f"未能保存布局 · {exc}"
        self.page.show_dialog(ft.SnackBar(ft.Text(message)))

    async def restore_dialog(self, event=None):
        if self._closing or self._busy:
            return
        files = await ft.FilePicker().pick_files(
            dialog_title="打开可信的布局文件，替换同名桌宠",
            file_type=ft.FilePickerFileType.CUSTOM,
            allowed_extensions=["json"],
        )
        if not files or not files[0].path or self._closing:
            return
        try:
            keys = await self.restore(Path(files[0].path))
            message = f"已恢复 {len(keys)} 个桌宠"
        except (ValueError, TypeError, OSError, RuntimeError, ExceptionGroup) as exc:
            message = f"恢复布局时出错 · {exc}"
        self.page.show_dialog(ft.SnackBar(ft.Text(message)))

    async def restore(self, path):
        if self._closing or self._busy:
            raise RuntimeError("请等待当前操作完成")
        self._busy = True
        self._pending = asyncio.current_task()
        self.preview_changed()
        self.page.update()
        try:
            keys = await self.items.restore(path, replace=True)
            if keys and keys[-1] in self.items:
                self.dock.select(keys[-1])
            return keys
        finally:
            self._busy = False
            self._pending = None
            if not self._closing:
                for pet in self.items.values():
                    if pet not in self.interactions:
                        self._attach(pet)
                self._watch()
                self.refresh()
                self.page.update()

    async def _monitor(self):
        while self.items and not self._closing:
            if not self._busy and self.sync():
                self.page.update()
            await asyncio.sleep(0.22)

    def closed(self, pet):
        self.interactions.pop(pet, None)
        if not self._closing and not self._busy:
            if pet.last_error:
                self.page.show_dialog(ft.SnackBar(ft.Text(f"桌宠已关闭 · {pet.last_error}")))
            self.refresh()
            self.page.update()

    async def select_pet(self, e):
        self.show(True)

    async def set_mode(self, key):
        if self.mode != "wallpaper" and key == "wallpaper":
            self._input_before_wallpaper = self.lock.value, self.pass_through.value
        elif self.mode == "wallpaper" and key != "wallpaper":
            self.lock.value, self.pass_through.value = self._input_before_wallpaper
        self.mode = key
        self.pin.value = key == "floating"
        self._paint_modes()
        await self.changed()

    async def changed(self, e=None):
        self._changing = False
        self.meter()
        if (pet := self.current) and not pet.closed:
            inputs = {}
            if pet.settings.mode != "wallpaper" or self.mode == "wallpaper":
                inputs = dict(draggable=not self.lock.value, click_through=self.pass_through.value)
            try:
                await pet.configure(
                    mode=self.mode,
                    topmost=self.pin.value,
                    mirror=self.mirror.value,
                    opacity=self.opacity.value / 100,
                    scale=self.scale.value / 100
                    if e is None or e.control is self.scale
                    else pet.settings.scale,
                    **inputs,
                )
            except (OSError, RuntimeError, ValueError) as exc:
                if not pet.closed:
                    self.page.show_dialog(ft.SnackBar(ft.Text(f"无法更新桌宠 · {exc}")))
            self._previous = None
            self.sync()
        self.preview_changed()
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
        await self.dock.toggle()
        self.sync()

    async def visibility(self, e=None):
        await self.dock.toggle_visibility()
        self.sync()

    async def remove(self, e=None):
        await self.dock.dismiss()

    async def close_all(self, event=None):
        await self.dock.close_all()

    async def shutdown(self):
        if self._closing:
            return
        self._closing = True
        if self._pending is not None and self._pending is not asyncio.current_task():
            task = self._pending
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        cleanup_error = None
        try:
            await self.items.close()
        except ExceptionGroup as exc:
            cleanup_error = exc
        model, self.studio.current = self.studio.current, None
        await anim.close_desktop(self.page, model, destroy=False)

        if cleanup_error is not None:
            raise cleanup_error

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
        if event.type == ft.WindowEventType.CLOSE and not self._closing:
            await self.close_window()
