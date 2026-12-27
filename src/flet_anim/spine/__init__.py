"""Spine skeleton animation for Python Flet."""

import math
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, Literal, Self, TypeAlias

from flet_anim.actions import ActionRef
from flet_anim.core import AnimationEvent
from flet_anim.core._paths import local_path
from flet_anim.core.model import ModelView
from flet_anim.core.session import Command
from flet_anim.core.tint import Color, parse_color
from flet_anim.core.view import Callback, EventName, Held, _emit, _EventKey, hold
from flet_anim.structure import Constraint, LocalPose, Shape

__all__ = ["Spine", "AnimationEvent"]

TextureFilter: TypeAlias = Literal["atlas", "nearest", "linear", "mipmap"]


def _skin(value: str | Sequence[str] | None) -> str | list[str] | None:
    if value is None or isinstance(value, str):
        return value
    names = list(value)
    if not names or not all(isinstance(name, str) and name for name in names):
        raise ValueError("Combine one or more skin names")
    return names


def _finite(values: dict[str, float | None]) -> dict[str, float]:
    result = {key: float(value) for key, value in values.items() if value is not None}
    if not result or not all(map(math.isfinite, result.values())):
        raise ValueError("Provide one or more finite values")
    return result


class Spine(ModelView):
    """Display a JSON or binary skeleton with its atlas and texture pages."""

    def __init__(
        self,
        src: str | Path,
        *,
        atlas: str | Path | list[str | Path] | None = None,
        animation: str | None = None,
        action: ActionRef | None = None,
        skin: str | Sequence[str] | None = None,
        family: str | None = None,
        loop: bool = True,
        pma: bool | None = None,
        fit: float = 0.9,
        texture_filter: TextureFilter = "atlas",
        default_mix: float = 0.0,
        follow: str | None = None,
        on_animation_change: Callback | None = None,
        on_animation_event: Callback | None = None,
        on_track_event: Callback | None = None,
        **kwargs,
    ):
        self._on_animation_change = on_animation_change
        self._on_animation_event = on_animation_event
        self._on_track_event = on_track_event
        if texture_filter not in ("atlas", "nearest", "linear", "mipmap"):
            raise ValueError("texture_filter must be atlas, nearest, linear or mipmap")
        if follow is not None:
            kwargs.setdefault("mouse_tracking", True)
        if not 0 < fit <= 4:
            raise ValueError("fit must be in (0, 4]")
        super().__init__(
            "flet_anim.spine.renderer",
            src,
            action=action,
            options={
                "atlas": [str(local_path(p).resolve()) for p in atlas]
                if isinstance(atlas, (tuple, list))
                else str(local_path(atlas).resolve())
                if atlas
                else None,
                "animation": animation,
                "skin": _skin(skin),
                "family": family,
                "loop": loop,
                "pma": pma,
                "fit": fit,
                "texture_filter": texture_filter,
                "default_mix": self._mix_time(default_mix),
                "follow": follow,
                "track_events": on_track_event is not None,
            },
            **kwargs,
        )

    _LOOK = frozenset(
        ("attachment", "tint", "bone", "constraint", "slot", "bone_visible")
        + ("mix", "overlay", "track")
    )
    _NAMES = {
        **dict.fromkeys(
            ("animation", "queue", "bone", "move_bone", "constraint", "slot", "bone_visible"),
            ((0, False),),
        ),
        "one_shot": ((0, False), (1, True)),
        "attachment": ((0, False), (1, True)),
        "mix": ((0, True), (1, True)),
        "tint": ((0, True),),
        "overlay": ((1, True),),
        "bones": ((1, True),),
    }

    def clone(self, **overrides: Any) -> Self:
        """New, unmounted player with the same source and present look, no callbacks."""
        options = self._clone_options()
        state = self.state
        if state:
            options.update(
                animation=state.get("animation"),
                skin=state.get("skin"),
                loop=self.loop,
                follow=state.get("follow"),
            )
        else:  # Not shown yet. Its changes still wait for the first frame.
            for name, *args in self._changes():
                if name == "skin":
                    options["skin"] = args[0]
                elif name == "animation":
                    options.update(animation=args[0], loop=args[1])
        options.pop("track_events", None)
        if "action" in overrides:
            options.pop("animation", None)
        options.update(overrides)
        copy = type(self)(**options)
        other = "action" in overrides or "animation" in overrides
        # Track values belong to the animation that they were set for.
        copy._adopt(c for c in self._look() if not (other and c[:2] == ("track", 0)))
        return copy

    def subscribe(self, name: EventName | _EventKey, callback: Callback[Any]) -> Callable[[], None]:
        remove = super().subscribe(name, callback)
        if name == "track_event" and not self._options["track_events"]:
            # The renderer omits these frequent notices until somebody listens.
            self._options["track_events"] = True
            self._send("track_events", True)
        return remove

    @staticmethod
    def _mix_time(seconds):
        if not math.isfinite(seconds) or not 0 <= seconds <= 3600:
            raise ValueError("Mix duration must be between zero and 3600 seconds")
        return float(seconds)

    @staticmethod
    def _track_speed(value):
        if not math.isfinite(value) or not 0 <= value <= 16:
            raise ValueError("Track speed must be between 0 and 16")
        return float(value)

    def set_animation(
        self,
        name: str,
        *,
        loop: bool = True,
        mix: float | None = None,
        speed: float = 1.0,
        reverse: bool = False,
    ) -> None:
        """Replace track zero and discard its queue.

        Mix is a crossfade in seconds. None uses set_mix() and the default mix.
        Speed and reverse only affect this animation, unlike the player's speed.
        """
        fade = None if mix is None else self._mix_time(mix)
        if speed != 1 or reverse:
            self._send("animation", name, loop, fade, self._track_speed(speed), bool(reverse))
        elif fade is not None:
            self._send("animation", name, loop, fade)
        else:
            self._send("animation", name, loop)

    def set_mix(self, source: str, target: str, seconds: float) -> None:
        """Crossfade used for this change of animation when no explicit mix is given."""
        if not source or not target:
            raise ValueError("Provide two animation names")
        self._send("mix", source, target, self._mix_time(seconds))

    def set_default_mix(self, seconds: float) -> None:
        """Crossfade for every pair of animations without its own set_mix() entry."""
        self._options["default_mix"] = self._mix_time(seconds)
        self._send("mix", None, None, self._options["default_mix"])

    def set_track(
        self,
        track: int = 0,
        *,
        speed: float | None = None,
        alpha: float | None = None,
        reverse: bool | None = None,
        additive: bool | None = None,
    ) -> None:
        """Adjust a playing track. Starting another animation there resets these values."""
        if type(track) is not int or not 0 <= track <= 31:
            raise ValueError("Tracks use indices 0..31")
        if alpha is not None and not 0 <= alpha <= 1:
            raise ValueError("Track alpha must be in [0, 1]")
        if track == 0 and additive:
            raise ValueError("Track zero has nothing below it to add to")
        values = {
            "speed": None if speed is None else self._track_speed(speed),
            "alpha": alpha,
            "reverse": reverse,
            "additive": additive,
        }
        changed = {key: value for key, value in values.items() if value is not None}
        if not changed:
            raise ValueError("Provide a track value to change")
        self._send("track", track, changed)

    @property
    def animations(self) -> tuple[str, ...]:
        """Available animation names after the first frame."""
        return tuple(self._info.get("animations", ()))

    @property
    def skins(self) -> tuple[str, ...]:
        return tuple(self._info.get("skins", ()))

    @property
    def events(self) -> tuple[str, ...]:
        """Names of the keyed events defined by the skeleton."""
        return tuple(self._info.get("events", ()))

    @property
    def constraints(self) -> tuple[Constraint, ...]:
        """Constraints accepted by set_constraint(), after the first frame."""
        return tuple(
            Constraint(name, kind, target or None)
            for name, kind, target in self._info.get("constraints", ())
        )

    def play_once(self, name: str, *, then: str | None = None, mix: float = 0.12) -> None:
        """Play a reaction, then loop the specified or previously looping animation."""
        if not name or (then is not None and not then):
            raise ValueError("Provide non-empty animation names")
        self._send("one_shot", name, then, self._mix_time(mix))
        self.resume()

    def queue_animation(self, name: str, *, loop: bool = False, mix: float | None = None) -> None:
        """Start the next animation at the end of the current cycle, with optional overlap."""
        self._send("queue", name, loop, None if mix is None else self._mix_time(mix))

    def clear_queue(self) -> None:
        self._send("clear_queue")

    def set_overlay(
        self,
        track: int,
        name: str | None,
        *,
        loop: bool = True,
        mix: float = 0.0,
        alpha: float = 1.0,
        speed: float = 1.0,
        additive: bool = False,
        reverse: bool = False,
    ) -> None:
        """Start an overlay track (1..31), or fade it out by supplying None.

        An additive track is added to the tracks below instead of replacing them.
        """
        if type(track) is not int or not 1 <= track <= 31 or not 0 <= alpha <= 1:
            raise ValueError("Overlay tracks use indices 1..31 and alpha in [0, 1]")
        options: dict[str, float | bool] = {}
        if speed != 1:
            options["speed"] = self._track_speed(speed)
        if additive:
            options["additive"] = True
        if reverse:
            options["reverse"] = True
        command = ("overlay", track, name, loop, self._mix_time(mix), alpha)
        self._send(*command, *([options] if options else []))

    def _remember(self, held: Held, command: Command) -> None:
        # The followed bone and the default mix are stored in the creation options.
        name, *args = command
        match name:
            case "animation" | "one_shot":
                if name == "one_shot":
                    if args[1] is None:
                        return  # Returns to the animation that is held already.
                    args = [args[1], True]
                # Start without a crossfade. A new animation resets its track.
                hold(held, ("track", 0))
                hold(held, "queued")
                hold(held, "animation", ("animation", *args[:2], 0.0, *args[3:]))
            case "queue" if args[1]:
                # A repeating animation at the end of a queue is where it was heading.
                hold(held, "queued", ("animation", args[0], True, 0.0))
            case "clear_queue":
                queued = held.get("queued")
                if queued is not None and queued[1] != self._state.get("animation"):
                    hold(held, "queued")  # The queue had not reached it yet.
            case "skin" | "bones" | "highlight" | "refit":
                hold(held, name, command)
            case "physics":
                hold(held, name, (name, args[0]))
            case "mix":
                if args[0] is not None:
                    hold(held, (name, *args[:2]), command)
            case "overlay":
                hold(held, ("track", args[0]))
                hold(held, (name, args[0]), command if args[1] is not None else None)
            case "track":
                # Separate calls may each change some of the values.
                key = name, args[0]
                known = held[key][2] if key in held else {}
                hold(held, key, (name, args[0], known | args[1]))
            case "constraint":
                if args[1] is None:
                    for key in [
                        k for k in held if isinstance(k, tuple) and k[:2] == (name, args[0])
                    ]:
                        hold(held, key)
                else:
                    target = name, args[0], args[2]
                    known = held[target][2] if target in held else {}
                    hold(held, target, (name, args[0], known | args[1], args[2]))
            case "attachment":
                hold(held, (name, args[0]), command if len(args) < 3 else None)
            case "bone" | "move_bone":
                hold(held, ("bone", args[0]), command if args[1] is not None else None)
            case "tint":
                hold(held, (name, args[0]), command if args[1:] != [None, None] else None)
            case "slot" | "bone_visible":
                hold(held, (name, args[0]), command)
            case "reset_visibility":
                for key in [k for k in held if k[0] in ("slot", "bone_visible")]:
                    hold(held, key)

    async def _dispatch(self, kind, data):
        if kind == "animation_change":
            await _emit(self._on_animation_change, self, data, "animation_change")
        elif kind == "animation_event":
            await _emit(self._on_animation_event, self, data, "animation_event")
        elif kind == "track_event":
            await _emit(self._on_track_event, self, data, "track_event")
        else:
            await super()._dispatch(kind, data)

    def set_skin(self, name: str | Sequence[str]) -> None:
        """Select a skin, or combine several. Later names replace earlier attachments."""
        self._send("skin", _skin(name))

    def set_attachment(self, slot: str, name: str | None) -> None:
        """Hold an attachment of the current skin in a slot. None leaves the slot empty."""
        self._send("attachment", slot, name, key=("attachment", slot))

    def reset_attachment(self, slot: str) -> None:
        """Return a slot's attachment to the skin and animation."""
        self._send("attachment", slot, None, True, key=("attachment", slot))

    def set_color(self, color: Color | None, *, dark: Color | None = None) -> None:
        """Multiply the whole skeleton by a color. Alpha fades it, None restores it.

        Dark replaces the black point. White light with a white dark color
        therefore gives a solid white silhouette, for example as a hit flash.
        """
        self._tint(None, color, dark)

    def set_slot_color(self, slot: str, color: Color | None, *, dark: Color | None = None) -> None:
        """Multiply one slot by a color, on top of its animated color. None restores it."""
        if not isinstance(slot, str) or not slot:
            raise ValueError("Provide a slot name")
        self._tint(slot, color, dark)

    def _tint(self, slot, color, dark):
        light = None if color is None else parse_color(color)
        shade = None if dark is None else parse_color(dark, 3)
        self._send("tint", slot, light, shade, key=("tint", slot))

    def set_bone(
        self,
        name: str,
        *,
        x: float | None = None,
        y: float | None = None,
        rotation: float | None = None,
        scale_x: float | None = None,
        scale_y: float | None = None,
        shear_x: float | None = None,
        shear_y: float | None = None,
        add: bool = False,
    ) -> None:
        """Hold local bone values after the animation, before constraints are solved.

        Values use skeleton units and degrees. With add, they offset the
        animated pose and scales multiply it. Each call replaces the last one.
        """
        values = _finite(
            {
                "x": x,
                "y": y,
                "rotation": rotation,
                "scale_x": scale_x,
                "scale_y": scale_y,
                "shear_x": shear_x,
                "shear_y": shear_y,
            }
        )
        self._send("bone", name, values, "add" if add else "set", key=("bone", name))

    def move_bone(self, name: str, x: float, y: float) -> None:
        """Hold a bone at a framebuffer pixel, for example an IK target or an eye control."""
        if not math.isfinite(x) or not math.isfinite(y):
            raise ValueError("Expected finite coordinates")
        self._send("move_bone", name, x, y, key=("bone", name))

    def reset_bone(self, name: str) -> None:
        """Return a bone to its animation."""
        self._send("bone", name, None, key=("bone", name))

    def follow_pointer(self, bone: str | None) -> None:
        """Keep a bone under the pointer, or release it with None."""
        if bone is not None and (not isinstance(bone, str) or not bone):
            raise ValueError("Provide a bone name or None")
        self._options["follow"] = bone
        with self._guard:
            self._commands.pop("drag", None)
        self._pointers(tracking=bone is not None)
        self._send("follow", bone, key="follow")

    def _refuse(self, command: Command, state: dict[str, Any]) -> None:
        if command[0] == "follow":
            # An unknown bone in the creation options would stop the next renderer.
            self._options["follow"] = state.get("follow")

    def set_constraint(
        self,
        name: str,
        *,
        kind: Literal["ik", "transform", "path", "physics", "slider"] | None = None,
        **values: float,
    ) -> None:
        """Hold constraint values such as mix, bend, position, strength, wind or gravity."""
        from ._native import CONSTRAINT_FIELDS

        if unknown := set(values) - set(CONSTRAINT_FIELDS):
            raise ValueError(f"Unknown constraint values: {', '.join(sorted(unknown))}")
        self._send("constraint", name, _finite(dict(values)), kind)

    def reset_constraint(self, name: str) -> None:
        """Return a constraint to its setup values and animation."""
        self._send("constraint", name, None)

    def set_physics(self, enabled: bool) -> None:
        """Enable or disable Spine 4.2+ physics constraints."""
        self._send("physics", bool(enabled), key="physics")

    def reset_physics(self) -> None:
        """Drop accumulated physics motion and settle at the current pose."""
        self._send("physics", True, True)

    def nudge_physics(self, x: float, y: float) -> None:
        """Apply physics forces as if the skeleton had moved by this many pixels."""
        if not math.isfinite(x) or not math.isfinite(y):
            raise ValueError("Expected a finite offset")
        self._send("physics_move", x, y)

    async def get_local_pose(self, *, deform: bool = False) -> LocalPose:
        """Local bone and constraint inputs, plus slot colors and optional deformation."""
        return await self._current_model().get_local_pose(deform=deform)

    async def get_shapes(self) -> tuple[Shape, ...]:
        """Bounding boxes and points of the latest pose, front to back, in pixels."""
        return await self._current_model().get_shapes()

    def seek(self, seconds: float, *, overlays: Mapping[int, float] | None = None) -> None:
        """Scrub the main track and optionally assign local times to active overlay tracks.

        Unlisted overlays keep their time. A jump skips events and keeps the queue.
        Multi-track seeking requires a bridge with info["seek_overlays"] enabled.
        """
        if not math.isfinite(seconds) or seconds < 0:
            raise ValueError("Time must be finite and non-negative")
        if overlays is not None and not isinstance(overlays, Mapping):
            raise ValueError("Expected a mapping of overlay track numbers to seconds")
        if not overlays:
            self._send("seek", seconds)
            return
        positions = []
        for track, value in overlays.items():
            if type(track) is not int or not 1 <= track <= 31:
                raise ValueError("Overlay tracks use indices 1..31")
            if type(value) not in (int, float) or not 0 <= value <= 3.40282346e38:
                raise ValueError("Overlay times must be finite, non-negative float32 seconds")
            positions.append((track, value))
        self._send("seek", seconds, positions)

    def _enqueue(self, command, key=None):
        # Coalescing consecutive seeks must retain the last request for each track.
        if command[0] == "seek" and self._commands:
            previous = next(reversed(self._commands.values()))
            if previous[0] == "seek" and len(previous) == 3:
                times = dict(previous[2])
                if len(command) == 3:
                    times.update(command[2])
                command = ("seek", command[1], list(times.items()))
        super()._enqueue(command, key)

    def set_slot_visible(self, name: str, visible: bool) -> None:
        """Toggle a slot without changing the underlying animation."""
        self._send("slot", name, visible, key=("slot", name))

    def show_bones(self, visible: bool = True, *, selected: str | None = None) -> None:
        """Draw joint positions and bone links. An optional selection is emphasized."""
        self._send("bones", bool(visible), selected, key="bones")

    def set_bone_visible(self, name: str, visible: bool, *, recursive: bool = True) -> None:
        """Hide slots bound to a bone and, by default, to its descendants."""
        self._send("bone_visible", name, bool(visible), bool(recursive), key=("bone_visible", name))

    def reset_visibility(self) -> None:
        """Clear per-slot and per-bone visibility overrides together."""
        self._send("reset_visibility")

    def refit(self) -> None:
        """Fit to the next pose, then keep those bounds during playback."""
        self._send("refit")
