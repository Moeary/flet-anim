"""Native Live2D for Python Flet."""

import math
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Literal, Self, TypeAlias

from flet_anim.actions import ActionCatalog, ActionRef
from flet_anim.core import AnimationEvent
from flet_anim.core.model import ModelView

from ..core._paths import local_path
from ..core.session import Command
from ..core.tint import Color, parse_color
from ..core.view import Callback, Held, _emit, hold
from .resources import discover as _discover
from .resources import stem

__all__ = ["Live2D", "AnimationEvent"]

Priority: TypeAlias = Literal["idle", "normal", "force"]
_PRIORITIES = {"idle": 1, "normal": 2, "force": 3}


def _priority(value: Priority) -> tuple[int, ...]:
    """Optional trailing command argument. The renderer defaults to force."""
    if value not in _PRIORITIES:
        raise ValueError("priority must be idle, normal or force")
    return () if value == "force" else (_PRIORITIES[value],)


def _expression(value: str | Sequence[str] | None) -> str | list[str] | None:
    if value is None or isinstance(value, str):
        return value
    names = list(dict.fromkeys(value))
    if not names or not all(isinstance(name, str) and name for name in names):
        raise ValueError("Combine one or more expression names")
    return names


def _files(paths: Sequence[str | Path]) -> list[str]:
    if isinstance(paths, (str, Path)):
        raise ValueError("extra_motions maps each group to a list of files")
    return [str(local_path(path).resolve()) for path in paths]


class Live2D(ModelView):
    """Display a Cubism model from a native Python host in a Flet page."""

    def __init__(
        self,
        src: str | Path,
        *,
        motion: tuple[str, int] | None = None,
        action: ActionRef | None = None,
        expression: str | Sequence[str] | None = None,
        loop: bool = False,
        shuffle: str | bool = False,
        auto_blink: bool = True,
        auto_breath: bool = True,
        lip_sync_ids: list[str] | tuple[str, ...] | None = None,
        motion_lip_sync: bool = False,
        physics: bool = True,
        extra_motions: Mapping[str, Sequence[str | Path]] | None = None,
        extra_expressions: Mapping[str, str | Path] | None = None,
        discover: bool = False,
        mouse_tracking: bool = True,
        core: str | Path | None = None,
        on_motion_start: Callback | None = None,
        on_motion_end: Callback | None = None,
        on_animation_event: Callback | None = None,
        on_speech_end: Callback | None = None,
        **kwargs,
    ):
        """Shuffle loops random motions from a group, or from every group with True.

        Extra motions and expressions are files that the model settings omit.
        Discover adds every such file below the model folder: motions join the
        group named Extra and expressions use their file names.
        """
        if lip_sync_ids is not None and (
            not isinstance(lip_sync_ids, (list, tuple))
            or not lip_sync_ids
            or not all(isinstance(name, str) and name for name in lip_sync_ids)
        ):
            raise ValueError("lip_sync_ids must contain one or more parameter names")
        self._on_motion_start = on_motion_start
        self._on_motion_end = on_motion_end
        self._on_animation_event = on_animation_event
        self._on_speech_end = on_speech_end
        motions = {group: _files(paths) for group, paths in (extra_motions or {}).items()}
        expressions = {
            name: str(local_path(path).resolve())
            for name, path in (extra_expressions or {}).items()
        }
        if discover:
            found, faces = _discover(local_path(src).resolve(), reserved=expressions)
            known = {path for paths in motions.values() for path in paths}
            if rest := [str(path) for path in found if str(path.resolve()) not in known]:
                motions["Extra"] = motions.get("Extra", []) + rest
            expressions.update({name: str(path) for name, path in faces.items()})
        if shuffle is not False and motion is not None:
            raise TypeError("Specify motion or shuffle, not both")
        if motions:
            # A table prepared from the settings alone would omit these files.
            kwargs.pop("_catalog", None)
        self._extra = motions
        super().__init__(
            "flet_anim.live2d.renderer",
            src,
            action=action,
            options={
                "core": str(Path(core).expanduser().resolve()) if core else None,
                "auto_blink": auto_blink,
                "auto_breath": auto_breath,
                "lip_sync_ids": list(dict.fromkeys(lip_sync_ids)) if lip_sync_ids else None,
                "motion": motion,
                "expression": _expression(expression),
                "loop": loop,
                "shuffle": shuffle,
                "motion_lip_sync": motion_lip_sync,
                "physics": physics,
                "extra_motions": motions or None,
                "extra_expressions": expressions or None,
            },
            mouse_tracking=mouse_tracking,
            **kwargs,
        )

    _LOOK = frozenset(("parameter", "offset", "part", "part_visible", "tint", "color", "lip_sync"))
    _NAMES = {
        **dict.fromkeys(("parameter", "offset", "part", "part_visible"), ((0, False),)),
        "color": ((1, False),),
    }

    def clone(self, **overrides: Any) -> Self:
        """New, unmounted player with the same source and present look, no callbacks."""
        options = self._clone_options()
        state = self.state
        if state:
            motion = state.get("motion")
            if state.get("motion_finished") and not self.loop:
                motion = None
            shuffle = state.get("shuffle", False)
            options.update(
                motion=tuple(motion) if motion and shuffle is False else None,
                shuffle=shuffle,
                physics=state.get("physics", True),
                expression=state.get("expression"),
                loop=self.loop,
                auto_blink=state["auto_blink"],
                auto_breath=state["auto_breath"],
            )
            # A click followed immediately by export can precede the next frame.
            # Fold only pending persistent changes over the last rendered state.
            pending: Held = {}
            with self._guard:
                for command in self._commands.values():
                    self._remember(pending, command)
            changes = list(pending.values())
        else:
            changes = self._changes()
        for name, *args in changes:
            if name in ("expression", "physics"):
                options[name] = args[0]
            elif name in ("blink", "breath"):
                options[f"auto_{name}"] = args[0]
            elif name == "motion":
                options.update(motion=(args[0], args[1]), loop=args[2], shuffle=False)
            elif name == "random":
                options.update(motion=None, loop=True, shuffle=args[0])
            elif name == "stop_motion":
                options.update(motion=None, shuffle=False)
        if "action" in overrides:
            options.pop("motion", None)
        if "action" in overrides or overrides.get("motion") is not None:
            options.pop("shuffle", None)
        elif overrides.get("shuffle", False) is not False:
            options.pop("motion", None)
        options.update(overrides)
        copy = type(self)(**options)
        copy._adopt(self._look())
        return copy

    @property
    def motions(self) -> tuple[tuple[str, int], ...]:
        """Playable (group, zero-based index) pairs after the first frame."""
        return tuple(
            (group, i)
            for group, count in self._info.get("motions", {}).items()
            for i in range(count)
        )

    @property
    def motion_fps(self) -> float | None:
        """The active motion's authored frame rate, independent of preview FPS and speed."""
        return self._state.get("motion_fps")

    @property
    def model_opacity(self) -> float:
        """The active motion's model opacity before any user-supplied tint."""
        return self._state.get("model_opacity", 1.0)

    @property
    def expressions(self) -> tuple[str, ...]:
        return tuple(self._info.get("expressions", ()))

    @property
    def sounds(self) -> dict[tuple[str, int], Path]:
        """Sound files assigned to motions. Play them from on_motion_start."""
        return {(g, i): Path(path) for g, i, path in self._info.get("motion_sounds", ())}

    @property
    def events(self) -> tuple[str, ...]:
        """User data values that motions report through on_animation_event."""
        return tuple(self._info.get("events", ()))

    @property
    def user_data(self) -> dict[str, str]:
        """Notes attached to ArtMeshes in the Cubism Editor, by ArtMesh ID."""
        return dict(self._info.get("user_data", {}))

    def _file_actions(self, **options: Any) -> ActionCatalog:
        extra = {group: [stem(Path(p)) for p in paths] for group, paths in self._extra.items()}
        return super()._file_actions(extra=extra, **options)

    @property
    def follows_cursor(self) -> bool:
        """Whether the pointer over the player controls gaze."""
        return self._tracking

    def follow_cursor(self, enabled: bool = True) -> None:
        """Enable local pointer tracking. Disabling it recenters the gaze."""
        if type(enabled) is not bool:
            raise ValueError("enabled must be a boolean")
        if enabled != self._tracking:
            self._pointers(tracking=enabled)
            if not enabled:
                self.look_at()

    def look_at(self, x: float = 0.5, y: float = 0.5) -> None:
        """Aim the gaze at a normalized point, with (0, 0) at top left."""
        if not (0 <= x <= 1 and 0 <= y <= 1):
            raise ValueError("Gaze coordinates must be normalized to 0..1")
        self._send("drag", x * self._size[0], y * self._size[1], key="drag")

    def play_once(self, group: str, index: int, *, then: tuple[str, int] | None = None) -> None:
        """Play an interaction once, then return to the previous or supplied looping motion."""
        if then is not None and (
            len(then) != 2
            or not isinstance(then[0], str)
            or type(then[1]) is not int
            or then[1] < 0
        ):
            raise ValueError("then must be a (group, index) motion")
        self._send("one_shot", group, index, then)
        self.resume()

    def play_motion(
        self, group: str, index: int = 0, *, loop: bool = False, priority: Priority = "force"
    ) -> None:
        """Start a motion. Idle and normal requests never interrupt an equal or higher one."""
        if not isinstance(group, str) or type(index) is not int or index < 0:
            raise ValueError("Motions use a group name and an index from zero")
        self._send("motion", group, index, loop, *_priority(priority))

    def play_random(
        self, group: str | None = None, *, loop: bool = False, priority: Priority = "force"
    ) -> None:
        """Start a random motion of a group or of the whole model.

        With loop, a new one is chosen each time, as for an idle group.
        """
        self._send("random", True if group is None else group, loop, *_priority(priority))

    def seek(self, seconds: float) -> None:
        """Scrub the current motion. Needs a Cubism 3+ motion with a declared duration."""
        if not math.isfinite(seconds) or seconds < 0:
            raise ValueError("Time must be finite and non-negative")
        self._send("seek", float(seconds))

    def _remember(self, held: Held, command: Command) -> None:
        name, *args = command
        match name:
            case "motion" | "random":
                # Only a repeating motion is worth returning to. Its priority was
                # relative to the motion that played at the time.
                kept = 3 if name == "motion" else 2
                if args[kept - 1]:
                    hold(held, "motion", (name, *args[:kept]))
            case "one_shot":
                if args[2] is not None:
                    hold(held, "motion", ("motion", *args[2], True))
            case "stop_motion":
                hold(held, "motion", command)
            case "expression":
                if len(args) == 1:
                    hold(held, name, command)
            case "physics" | "blink" | "breath" | "highlight":
                hold(held, name, command)
            case "parameter" | "offset" | "part":
                hold(held, (name, args[0]), command if args[1] is not None else None)
            case "lip_sync":
                hold(held, (name,), command if args[0] is not None else None)
            case "tint":
                hold(held, name, command if args != [None, None] else None)
            case "color":
                key = name, *args[:2]
                hold(held, key, command if args[2:] != [None, None] else None)
            case "part_visible":
                hold(held, (name, args[0]), command if not args[1] else None)
            case "reset_visibility" | "reset_parameters":
                names = {"part_visible"}
                if name == "reset_parameters":
                    names = {"parameter", "offset", "lip_sync"}
                for key in [k for k in held if isinstance(k, tuple) and k[0] in names]:
                    hold(held, key)

    async def _dispatch(self, kind, data):
        if kind == "motion_start":
            await _emit(self._on_motion_start, self, data, "motion_start")
        elif kind == "motion_end":
            await _emit(self._on_motion_end, self, data, "motion_end")
        elif kind == "animation_event":
            await _emit(self._on_animation_event, self, data, "animation_event")
        elif kind == "speech_end":
            await _emit(self._on_speech_end, self, data, "speech_end")
        else:
            await super()._dispatch(kind, data)

    def set_part_opacity(self, name: str, value: float | None) -> None:
        """Set a Cubism Part's opacity. Use None to restore the SDK's pose."""
        if value is not None and not 0 <= value <= 1:
            raise ValueError("Expected opacity between 0 and 1")
        self._send("part", name, value, key=("part", name))

    def set_part_visible(self, name: str, visible: bool) -> None:
        """Temporarily hide a Part without losing its configured opacity."""
        self._send("part_visible", name, bool(visible), key=("part_visible", name))

    def reset_dynamics(self) -> None:
        """Reset physics and breathing without interrupting the motion or changing held parameters."""
        self._send("reset_dynamics", key="reset_dynamics")

    def reset_visibility(self) -> None:
        """Restore hidden parts while preserving explicit opacity overrides."""
        self._send("reset_visibility")

    def reset_parameters(self) -> None:
        """Release all held parameters and reset the model."""
        self._send("reset_parameters")

    def stop_motion(self) -> None:
        self._send("stop_motion")

    def set_expression(
        self, name: str | Sequence[str] | None, *, duration: float | None = None
    ) -> None:
        """Pass None to reset, or several names to combine them on Cubism 3+.

        A temporary expression lasts duration seconds, then the previous one returns.
        A paused player shows the selected expression without waiting for the fade.
        """
        name = _expression(name)
        if duration is None:
            self._send("expression", name)
        elif not isinstance(name, str) or not math.isfinite(duration) or not 0 < duration <= 3600:
            raise ValueError("Temporary expressions need a name and duration in (0, 3600]")
        else:
            self._send("expression", name, float(duration))

    def settle_expression(self) -> None:
        """Finish the current expression transition without advancing motion time."""
        self._send("settle_expression", key="settle_expression")

    def _drain_commands(self):
        commands = super()._drain_commands()
        if self.paused and (
            (not self.frames_rendered and self._options.get("expression"))
            or any(c[0] == "expression" for c in commands)
        ):
            commands.append(("settle_expression",))
        return commands

    def set_lip_sync(self, level: float | None) -> None:
        """Set a normalized mouth opening. None releases the override."""
        if level is not None and not 0 <= level <= 1:
            raise ValueError("Expected a lip sync level between 0 and 1")
        self._send("lip_sync", None if level is None else float(level), key="lip_sync")

    def speak(self, audio: str | Path, *, delay: float = 0, gain: float = 1) -> None:
        """Move the mouth to a PCM WAV file. Start playing the same file yourself.

        Delay compensates for a slower audio output. The renderer reads only
        loudness, so it works for any language. A level held by set_lip_sync
        takes precedence.
        """
        if not math.isfinite(delay) or not 0 <= delay <= 60:
            raise ValueError("delay must be between 0 and 60 seconds")
        if not math.isfinite(gain) or not 0 < gain <= 10:
            raise ValueError("gain must be in (0, 10]")
        path = Path(audio).expanduser().resolve(strict=True)
        if not path.is_file():
            raise ValueError(f"Not an audio file: {path}")
        self._send("speak", str(path), float(delay), float(gain))

    def stop_speaking(self) -> None:
        """End audio lip sync without emitting speech_end."""
        self._send("speak", None, 0.0, 1.0)

    def set_physics(self, enabled: bool) -> None:
        """Enable or freeze hair and cloth simulation of a Cubism 3+ model."""
        self._send("physics", bool(enabled), key="physics")

    def set_color(self, color: Color | None, *, screen: Color | None = None) -> None:
        """Multiply the whole model by a color, then screen it. None restores it.

        Alpha fades the composed model, without showing layers behind each
        other. A white screen color gives a solid white silhouette.
        """
        light = None if color is None else parse_color(color)
        glow = None if screen is None else parse_color(screen, 3)
        self._send("tint", light, glow, key="tint")

    def _color(self, kind: str, name: str, *colors: Color | None) -> None:
        multiply, screen = (None if c is None else parse_color(c, 3) for c in colors)
        self._send("color", kind, name, multiply, screen, key=("color", kind, name))

    def set_part_color(
        self, name: str, color: Color | None, *, screen: Color | None = None
    ) -> None:
        """Multiply a Part and its children by an RGB color. Use set_part_opacity to fade it.

        Screen brightens toward its color, black changes nothing. Pass None for
        both to return to the colors of the model.
        """
        self._color("part", name, color, screen)

    def set_layer_color(
        self, name: str, color: Color | None, *, screen: Color | None = None
    ) -> None:
        """Color one ArtMesh like set_part_color, replacing the color of its Part."""
        self._color("layer", name, color, screen)

    async def get_parameters(self) -> dict[str, float]:
        """Current value of every parameter, after motion, physics and overrides."""
        return await self._current_model().get_parameters()

    def offset_parameter(self, name: str, value: float | None) -> None:
        """Add to a parameter on top of motion, gaze and breathing. None removes the offset.

        A value held by set_parameter takes precedence.
        """
        if not isinstance(name, str) or not name:
            raise ValueError("Parameter names must be non-empty strings")
        if value is not None and not math.isfinite(value):
            raise ValueError("Parameter must be finite")
        self._send("offset", name, None if value is None else float(value), key=("offset", name))

    def set_parameter(self, name: str, value: float | None) -> None:
        """Hold one parameter at a value, or release it with None."""
        self.set_parameters({name: value})

    def set_parameters(self, values: Mapping[str, float | None]) -> None:
        """Submit one pose together. Later changes to a parameter replace pending ones."""
        pending = {}
        for name, value in values.items():
            if not isinstance(name, str) or not name:
                raise ValueError("Parameter names must be non-empty strings")
            if value is not None and not math.isfinite(value):
                raise ValueError("Parameter must be finite")
            pending["parameter", name] = (
                "parameter",
                name,
                None if value is None else float(value),
            )
        with self._guard:
            for key, command in pending.items():
                self._enqueue(command, key)
        if pending:
            self._wake()

    def set_auto_blink(self, enabled: bool) -> None:
        self._send("blink", enabled, key="blink")

    def set_auto_breath(self, enabled: bool) -> None:
        self._send("breath", enabled, key="breath")
