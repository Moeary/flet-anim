"""Optional Flet controls bound to the same player as the application's preview."""

from __future__ import annotations

import asyncio
import inspect
import math
import time
from collections.abc import Callable
from concurrent.futures import Future
from typing import Any, Literal

import flet as ft

from .actions import Action, ActionRef, Motion
from .core import AnimationEvent, AnimationView, EventName
from .core._names import unknown
from .core._standalone import Standalone
from .core.raster import RasterView
from .dragonbones import DragonBones
from .live2d import Live2D
from .lottie import Lottie
from .spine import Spine

Language = Literal["en", "zh"]
_SEEKABLE = (Spine, Live2D, Lottie, RasterView)


class _Binding:
    """Subscribe only while mounted. Changing the target never steals its callbacks."""

    def __init__(self, refresh: Callable[[], None], *events: EventName):
        self.refresh = refresh
        self.events = events
        self.player: AnimationView | None = None
        self.attached = False
        self._remove: list[Callable[[], None]] = []

    def connect(self, player: AnimationView | None) -> None:
        for remove in self._remove:
            remove()
        self._remove.clear()
        self.player = player
        if player is not None and self.attached:
            self._remove = [player.subscribe(event, self._event) for event in self.events]

    def _event(self, event: AnimationEvent[Any]) -> None:
        if self.attached and self.player is event.control:
            self.refresh()

    def mount(self) -> None:
        self.attached = True
        self.connect(self.player)
        self.refresh()

    def unmount(self) -> None:
        self.attached = False
        self.connect(self.player)


class _Picker(Standalone, ft.Dropdown):
    def __init__(
        self,
        player: AnimationView | None = None,
        *,
        language: Language = "en",
        on_select: Any = None,
        **layout: Any,
    ):
        if language not in ("en", "zh"):
            raise ValueError("language must be en or zh")
        self._zh = language == "zh"
        self._items: dict[str, Motion | None] = {}
        self._rows: list[tuple[str, str, Motion | None]] = []
        self._after = on_select
        self._binding = _Binding(
            self.refresh, EventName.READY, EventName.ANIMATION_CHANGE, EventName.MOTION_START
        )
        layout.setdefault("dense", True)
        super().__init__(on_select=self._change, **layout)
        self.bind(player)

    @property
    def player(self) -> AnimationView | None:
        return self._binding.player

    @property
    def selection(self) -> Motion | None:
        return self._items.get(self.value) if self.value is not None else None

    @property
    def choices(self) -> tuple[Motion, ...]:
        return tuple(item for item in self._items.values() if item is not None)

    def bind(self, player: AnimationView | None) -> None:
        self._binding.connect(player)
        self.refresh()

    def did_mount(self) -> None:
        super().did_mount()
        self._binding.mount()

    def will_unmount(self) -> None:
        self._binding.unmount()
        super().will_unmount()

    def _replace(
        self, choices: list[tuple[str, str, Motion | None]], selected: Motion | None
    ) -> None:
        # Two Live2D models may share all group indices but use different labels.
        if choices != self._rows:
            self.options = [ft.DropdownOption(key=k, text=label) for k, label, _ in choices]
            self._rows = choices
            self._items = {key: value for key, _, value in choices}
        self.disabled = not any(item is not None for item in self._items.values())
        self.value = next((k for k, v in self._items.items() if v == selected), None)
        if self._binding.attached:
            self.update()

    def _key(self, value: Motion | None) -> str:
        for key, item in self._items.items():
            if item == value:
                return key
        raise unknown("selection", value, (key for key, v in self._items.items() if v is not None))

    def refresh(self) -> None:
        raise NotImplementedError

    def _apply(self) -> None:
        raise NotImplementedError

    async def _change(self, event: Any) -> None:
        if self.value not in self._items:
            return
        self._apply()
        if self._after is not None:
            result = self._after(event)
            if inspect.isawaitable(result):
                await result


class MotionPlayer(_Picker):
    """Choose animations, tags, markers or Live2D (group, index) motions.

    Selecting a track preserves the paused state. play_once() resumes a
    Spine or Live2D reaction and returns to the previously looping track.
    """

    def refresh(self) -> None:
        self._own()
        actor = self.player
        items: list[tuple[str, str, Motion | None]] = []
        selected: Motion | None = None
        if isinstance(actor, Live2D):
            items.append(("none", "待机" if self._zh else "Stop motion", None))
            if actor._info:
                items.extend((str(a.index), a.label, a.motion) for a in actor.actions)
            if motion := actor._state.get("motion"):
                selected = (motion[0], motion[1])
        elif isinstance(actor, (Spine, RasterView, Lottie)):
            names = actor._info.get("animations", {})
            if not isinstance(actor, (Spine, DragonBones)):
                key = "__all__"
                while key in names:
                    key += "_"
                items.append((key, "完整动画" if self._zh else "Full animation", None))
            items.extend((name, name, name) for name in names)
            selected = actor._state.get("animation")
        self._replace(items, selected)

    def _apply(self) -> None:
        self.select(self.selection)

    def _resolve_motion(self, motion: ActionRef) -> Motion:
        actor = self.player
        if isinstance(motion, (Action, int)):
            if not isinstance(actor, (Spine, Live2D)):
                raise ValueError("Action indices require a Spine or Live2D model")
            return actor.actions.resolve(motion).motion
        if isinstance(actor, Live2D) and isinstance(motion, str):
            if motion in actor._info.get("motions", {}):
                return (motion, 0)
            try:
                return actor.actions[motion].motion
            except KeyError as exc:
                raise unknown("motion", motion, actor._info.get("motions", {})) from exc
        return motion

    def select(self, motion: ActionRef | None, *, loop: bool = True) -> None:
        """Change track. None stops Live2D or selects the full raster timeline."""
        actor = self.player
        if motion is not None:
            motion = self._resolve_motion(motion)
        key = self._key(motion)
        if isinstance(actor, Live2D):
            if isinstance(motion, tuple):
                actor.play_motion(*motion, loop=loop)
            else:
                actor.stop_motion()
        elif isinstance(actor, Spine) and isinstance(motion, str):
            actor.set_animation(motion, loop=loop)
        elif isinstance(actor, (RasterView, Lottie)) and not isinstance(motion, tuple):
            actor.set_animation(motion, loop=loop)
        else:
            raise ValueError("Choose an animation from a ready player")
        self.value = key
        if self._binding.attached:
            self.update()

    def play_once(self, motion: ActionRef) -> None:
        actor = self.player
        motion = self._resolve_motion(motion)
        self._key(motion)
        if isinstance(actor, Live2D) and isinstance(motion, tuple):
            actor.play_once(*motion)
        elif isinstance(actor, Spine) and isinstance(motion, str):
            actor.play_once(motion)
        else:
            raise ValueError("One-shot playback needs a Live2D or Spine motion")


class SkinSelector(_Picker):
    """Choose a Spine or DragonBones skin, or a Live2D expression."""

    @property
    def selection(self) -> str | None:
        selection = super().selection
        return selection if isinstance(selection, str) else None

    def refresh(self) -> None:
        self._own()
        actor = self.player
        items: list[tuple[str, str, Motion | None]] = []
        active = None
        if isinstance(actor, Live2D):
            key = "none"
            while key in actor.expressions:
                key += "_"
            items.append((key, "默认" if self._zh else "Default", None))
            items.extend((name, name, name) for name in actor.expressions)
            active = actor._state.get("expression")
        elif isinstance(actor, (Spine, DragonBones)):
            names = actor._info.get("skins", ())
            items.extend((name, name, name) for name in names)
            active = actor._state.get("skin") or next(iter(names), None)
        self._replace(items, active)

    def _apply(self) -> None:
        self.select(self.selection)

    def select(self, name: str | None) -> None:
        key = self._key(name)
        actor = self.player
        if isinstance(actor, Live2D):
            actor.set_expression(name)
        elif isinstance(actor, (Spine, DragonBones)) and name is not None:
            actor.set_skin(name)
        else:
            raise ValueError("Choose an available skin or expression")
        self.value = key
        if self._binding.attached:
            self.update()


class ParameterEditor(Standalone, ft.Container):
    """Search and edit Live2D parameters. Call refresh_pose() to follow the model."""

    def __init__(self, player: Live2D | None = None, *, language: Language = "en", **layout: Any):
        if language not in ("en", "zh"):
            raise ValueError("language must be en or zh")
        self._binding = _Binding(self.refresh, EventName.READY)
        self._zh = language == "zh"
        self._limits: dict[str, tuple[float, float, float]] = {}
        self._overrides: dict[str, float] = {}
        self._pose: dict[str, float] = {}
        self._sampled: tuple[int, int] | None = None
        self._editing: str | None = None
        self._original = ""
        self._names = ft.Dropdown(
            expand=True,
            dense=True,
            editable=True,
            enable_filter=True,
            menu_height=320,
            on_select=self._choose,
            hint_text="参数" if language == "zh" else "Parameter",
            content_padding=ft.Padding.symmetric(horizontal=10, vertical=9),
        )
        self._reset = ft.IconButton(
            icon=ft.Icons.RESTART_ALT_ROUNDED,
            on_click=self._release,
            tooltip="释放此参数" if language == "zh" else "Release this parameter",
        )
        self._reset_all = ft.IconButton(
            icon=ft.Icons.LOCK_RESET_ROUNDED,
            on_click=lambda _: self.release_all(),
            tooltip="释放全部固定参数" if self._zh else "Release all held parameters",
        )
        self._number = ft.TextField(
            width=96,
            dense=True,
            label="数值" if self._zh else "Value",
            on_focus=self._focus,
            on_submit=self._commit,
            on_blur=self._commit,
            content_padding=ft.Padding.symmetric(horizontal=9, vertical=9),
        )
        self._slider = ft.Slider(
            min=0,
            max=1,
            value=0,
            label="{value}",
            divisions=200,
            on_change=self._move,
            height=24,
            expand=True,
            padding=ft.Padding.symmetric(horizontal=10),
        )
        self._readout = ft.Text(
            size=12, selectable=True, expand=True, max_lines=2, overflow=ft.TextOverflow.ELLIPSIS
        )
        super().__init__(
            content=ft.Column(
                [
                    ft.Row([self._names]),
                    ft.Row([self._slider, self._number], spacing=4),
                    ft.Row([self._readout, self._reset, self._reset_all], spacing=0),
                ],
                tight=True,
                spacing=8,
            ),
            **layout,
        )
        self.bind(player)

    def bind(self, player: Live2D | None) -> None:
        if player is not None and not isinstance(player, Live2D):
            raise TypeError("ParameterEditor requires Live2D")
        if player is not self._binding.player:
            self._overrides.clear()
            self._pose.clear()
            self._sampled = None
            self._editing = None
            self._names.value = None
        self._binding.connect(player)
        self.refresh()

    def did_mount(self) -> None:
        super().did_mount()
        self._binding.mount()

    def will_unmount(self) -> None:
        self._binding.unmount()
        super().will_unmount()

    @property
    def selected(self) -> str | None:
        return self._names.value

    @property
    def value(self) -> float | None:
        """Held value, latest sampled value or declared default, in that order."""
        return self._slider.value if self.selected is not None else None

    @property
    def held(self) -> dict[str, float]:
        """A copy of the explicit parameter values shown by this editor."""
        return dict(self._overrides)

    @property
    def parameters(self) -> tuple[str, ...]:
        return tuple(self._limits)

    def refresh(self) -> None:
        self._own()
        actor = self._binding.player
        info = actor._info if actor else {}
        self._limits = {
            name: (row[0], row[1], row[2]) for name, row in info.get("parameters", {}).items()
        }
        self._pose.clear()
        self._sampled = None
        self._editing = None
        if actor is not None:
            self._read_holds(actor)
        labels = {
            p["id"]: p.get("name") or p["id"]
            for p in (info.get("structure") or {}).get("parameters", ())
        }
        self._names.options = [
            ft.DropdownOption(
                key=name,
                text=f"{labels[name]} · {name}" if labels.get(name, name) != name else name,
            )
            for name in self._limits
        ]
        self.disabled = not self._limits
        if self.selected not in self._limits:
            self._names.value = next(
                (k for k in self._limits if "anglex" in k.casefold()),
                next(iter(self._limits), None),
            )
        self._sync()

    def _read_holds(self, actor: AnimationView) -> None:
        self._overrides = {
            c[1]: c[2] for c in actor._changes() if c[0] == "parameter" and c[1] in self._limits
        }

    async def refresh_pose(self) -> None:
        """Sample unheld values at most once per rendered frame, without overwriting typed text."""
        actor = self._binding.player
        if not isinstance(actor, Live2D) or not actor.frames_rendered:
            return
        stamp = (actor._generation, actor.frames_rendered)
        if stamp == self._sampled:
            return
        try:
            pose = await actor.get_parameters()
        except (RuntimeError, ValueError):
            return  # The renderer may already be unmounting.
        if actor is not self._binding.player or actor._generation != stamp[0]:
            return
        self._sampled = stamp
        self._pose = pose
        self._read_holds(actor)
        self._sync()

    def _sync(self) -> None:
        name = self.selected
        self._reset.disabled = name not in self._overrides
        self._reset_all.disabled = not self._overrides
        self._number.disabled = name not in self._limits
        if name is not None and name in self._limits:
            lo, hi, default = self._limits[name]
            self._slider.min = lo
            self._slider.max = max(hi, lo + 0.0001)
            self._slider.disabled = lo >= hi
            self._number.disabled = self._slider.disabled
            value = self._overrides.get(name, self._pose.get(name, default))
            self._slider.value = min(hi, max(lo, value))
            if self._editing != name:
                self._number.value = f"{self._slider.value:.7g}"
            held = ("固定" if self._zh else "Held") if name in self._overrides else ""
            self._readout.value = f"{name}\n[{lo:g}, {hi:g}]   {held}".rstrip()
        else:
            self._number.value = ""
            self._readout.value = ""
        if self._binding.attached:
            self.update()

    def select(self, name: str) -> None:
        if name not in self._limits:
            raise KeyError(name)
        self._editing = None
        self._names.value = name
        self._sync()

    def set_value(self, value: float | None) -> None:
        name = self.selected
        actor = self._binding.player
        if name is None or name not in self._limits or not isinstance(actor, Live2D):
            raise RuntimeError("Select an available Live2D parameter")
        lo, hi, _ = self._limits[name]
        if value is None:
            self._overrides.pop(name, None)
            self._pose.pop(name, None)
        else:
            if type(value) not in (int, float) or not math.isfinite(value):
                raise ValueError("Expected a finite parameter value")
            value = min(hi, max(lo, float(value)))
            self._overrides[name] = value
        self._editing = None
        actor.set_parameter(name, value)
        self._sync()

    def release_all(self) -> None:
        """Release explicit slider values, leaving lip sync and additive offsets alone."""
        actor = self._binding.player
        if isinstance(actor, Live2D):
            # An external gesture can add a hold between two pose samples.
            self._read_holds(actor)
            actor.set_parameters(dict.fromkeys(self._overrides))
        for name in self._overrides:
            self._pose.pop(name, None)
        self._overrides.clear()
        self._editing = None
        self._sync()

    def _focus(self, _: Any) -> None:
        self._editing = self.selected
        self._original = self._number.value or ""

    def _commit(self, event: Any) -> None:
        name, self._editing = self._editing, None
        if not name or name != self.selected or name not in self._limits:
            return
        try:
            value = float(event.control.value)
        except (TypeError, ValueError):
            self._sync()
            return
        lo, hi, _ = self._limits[name]
        if not lo <= value <= hi or event.control.value == self._original:
            self._sync()
            return
        self.set_value(value)

    def _choose(self, event: Any) -> None:
        if event.control.value in self._limits:
            self.select(event.control.value)

    def _move(self, event: Any) -> None:
        self.set_value(event.control.value)

    def _release(self, event: Any) -> None:
        self.set_value(None)


class AnimationTimeline(Standalone, ft.Container):
    """Scrub a bounded animation, preserving play/pause and ignoring stale drags.

    Set live_scrub=False to seek only on release for expensive models.
    """

    def __init__(
        self,
        player: AnimationView | None = None,
        *,
        auto_refresh: bool = True,
        live_scrub: bool = True,
        color: str | None = None,
        **layout: Any,
    ):
        self._binding = _Binding(self.refresh, EventName.READY)
        self._auto = auto_refresh
        self._live_scrub = live_scrub
        self._resume_drag = False
        self._next_sample = 0.0
        self._watcher: Future[Any] | None = None
        self._drag: tuple[int, int, Any] | None = None
        self._requested: tuple[Any, int, float] | None = None
        self._last: tuple[float, float] | None = None
        self._slider = ft.Slider(
            min=0,
            max=1,
            value=0,
            expand=True,
            active_color=color,
            thumb_color=color,
            height=20,
            padding=ft.Padding.symmetric(horizontal=10),
            on_change_start=self._begin,
            on_change=self._scrub if live_scrub else None,
            on_change_end=self._end,
        )
        self._position = ft.Text("", size=12, font_family="Consolas")
        super().__init__(content=ft.Row([self._slider, self._position]), **layout)
        self.bind(player)

    @property
    def player(self) -> AnimationView | None:
        return self._binding.player

    @property
    def progress(self) -> float | None:
        return self._slider.value if self.visible else None

    @property
    def cursor_time(self) -> float:
        """Include the last requested seek while the renderer is drawing that frame."""
        actor = self.player
        if actor is None:
            return 0.0
        if self._requested and self._requested[:2] == (self._identity(), actor.frames_rendered):
            return self._requested[2]
        return actor.current_time

    def bind(self, player: AnimationView | None) -> None:
        self._release_drag()
        self._binding.connect(player)
        self._last = self._drag = None
        self._requested = None
        self.refresh()

    def refresh(self) -> None:
        self._own()
        player = self.player
        if self._drag is not None:
            return
        duration = player.duration if isinstance(player, _SEEKABLE) else None
        current = self.cursor_time if duration else 0.0
        state = (current, duration or 0.0)
        if self._last == state:
            return
        self._last = state
        self.visible = bool(duration and duration > 0)
        if duration and self.visible:
            self._slider.value = min(1.0, max(0.0, current / duration))
            self._position.value = f"{min(current, duration):.2f} / {duration:.2f} s"
        if self._binding.attached:
            self.update()

    def seek(self, progress: float) -> None:
        if type(progress) not in (float, int) or not 0 <= progress <= 1:
            raise ValueError("Expected normalized progress in [0, 1]")
        actor = self.player
        if not isinstance(actor, _SEEKABLE) or not actor.duration:
            raise RuntimeError("The current animation has no seekable timeline")
        # Looping players wrap exactly at duration. Preserve the last visible frame.
        end = actor.duration
        if actor.loop:
            end = max(0, end - min(end / 2, 1e-6))
        target = progress * actor.duration
        self._requested = (self._identity(), actor.frames_rendered, target)
        actor.seek(min(end, target))
        self._last = None

    def step(self, direction: int, *, fps: float | None = None) -> float:
        """Pause and seek to the previous (-1) or next (+1) frame boundary.

        Use the authored Cubism rate when present. Other timelines default to
        30 FPS. Repeated steps accumulate even before a new frame is displayed.
        """
        actor = self.player
        if not isinstance(actor, _SEEKABLE) or not actor.duration:
            raise RuntimeError("The current animation has no seekable timeline")
        if type(direction) is not int or direction not in (-1, 1):
            raise ValueError("Direction must be -1 or 1")
        if fps is None:
            fps = (actor.motion_fps if isinstance(actor, Live2D) else None) or 30.0
        if type(fps) not in (int, float) or not 0 < fps <= 1000:
            raise ValueError("Frame rate must be positive and at most 1000")
        frame = self.cursor_time * fps
        index = math.floor(frame + 1e-7) + 1 if direction > 0 else math.ceil(frame - 1e-7) - 1
        target = min(actor.duration, max(0.0, index / fps))
        # A late mouse-up must not overwrite this step or resume playback.
        self._drag = None
        self._resume_drag = False
        actor.pause()
        self.seek(target / actor.duration)
        return target

    def _identity(self) -> tuple[int, int, Any] | None:
        player = self.player
        if player is None:
            return None
        state = player._state
        return id(player), player._generation, state.get("animation", state.get("motion"))

    def _begin(self, event: Any) -> None:
        self._release_drag()
        self._requested = None
        self._drag = self._identity()
        self._next_sample = 0.0
        actor = self.player
        if self._live_scrub and actor and actor.duration and not actor.paused:
            actor.pause()
            self._resume_drag = True

    def _scrub(self, event: Any) -> None:
        actor = self.player
        if not actor or not actor.duration or self._drag != self._identity():
            return
        now = time.monotonic()
        if now < self._next_sample:
            return
        # One seek can simulate several seconds of physics. Keep the renderer
        # responsive even when a trackpad sends hundreds of events per second.
        self._next_sample = now + 1 / 20
        value = event.control.value
        self.seek(value)
        self._position.value = f"{value * actor.duration:.2f} / {actor.duration:.2f} s"
        if self._binding.attached:
            self._position.update()

    def _release_drag(self) -> None:
        actor = self.player
        resume = self._resume_drag and self._drag == self._identity()
        self._drag = None
        self._resume_drag = False
        if resume and actor and actor.paused:
            actor.resume()

    def _end(self, event: Any) -> None:
        try:
            if self._drag == self._identity() and self.player and self.player.duration:
                self.seek(event.control.value)
                return
        finally:
            self._release_drag()
        self._last = None
        self.refresh()

    def did_mount(self) -> None:
        super().did_mount()
        self._binding.mount()
        if self._auto:
            self._watcher = self.page.run_task(self._poll)

    async def _poll(self) -> None:
        while self._binding.attached:
            player = self.player
            if player and player.mounted and self.page.app_visible:
                self.refresh()
            await asyncio.sleep(0.15)

    def will_unmount(self) -> None:
        self._binding.unmount()
        self._release_drag()
        if self._watcher is not None:
            self._watcher.cancel()
            self._watcher = None
        super().will_unmount()
