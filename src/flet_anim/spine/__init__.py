"""Spine skeleton animation for Python Flet."""

import math
from pathlib import Path
from typing import Any, Self

from flet_anim.actions import ActionRef, _file_actions
from flet_anim.core import AnimationEvent
from flet_anim.core.model import ModelView
from flet_anim.core.view import Callback, _emit

__all__ = ["Spine", "AnimationEvent"]


class Spine(ModelView):
    """Display a JSON or binary skeleton with its atlas and texture pages."""

    def __init__(
        self,
        src: str | Path,
        *,
        atlas: str | Path | list[str | Path] | None = None,
        animation: str | None = None,
        action: ActionRef | None = None,
        skin: str | None = None,
        family: str | None = None,
        loop: bool = True,
        pma: bool | None = None,
        fit: float = 0.9,
        on_animation_change: Callback | None = None,
        **kwargs,
    ):
        if action is not None:
            if animation is not None:
                raise TypeError("Specify action or animation, not both")
            selected = _file_actions(src, kind="spine", family=family).resolve(action).motion
            assert isinstance(selected, str)
            animation = selected
        self._on_animation_change = on_animation_change
        if not 0 < fit <= 4:
            raise ValueError("fit must be in (0, 4]")
        super().__init__(
            "flet_anim.spine.renderer",
            src,
            options={
                "atlas": [str(Path(p).expanduser().resolve()) for p in atlas]
                if isinstance(atlas, (tuple, list))
                else str(Path(atlas).expanduser().resolve())
                if atlas
                else None,
                "animation": animation,
                "skin": skin,
                "family": family,
                "loop": loop,
                "pma": pma,
                "fit": fit,
            },
            **kwargs,
        )

    def clone(self, **overrides: Any) -> Self:
        """New, unmounted player with the same source, current track and skin, no callbacks."""
        options = self._clone_options()
        state = self.state
        if state:
            options.update(animation=state.get("animation"), skin=state.get("skin"), loop=self.loop)
        if "action" in overrides:
            options.pop("animation", None)
        options.update(overrides)
        return type(self)(**options)

    @staticmethod
    def _mix_time(seconds):
        if not math.isfinite(seconds) or not 0 <= seconds <= 3600:
            raise ValueError("Mix duration must be between zero and 3600 seconds")
        return float(seconds)

    def set_animation(self, name: str, *, loop: bool = True, mix: float = 0.0) -> None:
        """Replace track zero and discard its queue. Mix is a crossfade in seconds."""
        if mix:
            self._send("animation", name, loop, self._mix_time(mix))
        else:
            self._send("animation", name, loop)

    @property
    def animations(self) -> tuple[str, ...]:
        """Available animation names after the first frame."""
        return tuple(self._info.get("animations", ()))

    @property
    def skins(self) -> tuple[str, ...]:
        return tuple(self._info.get("skins", ()))

    def play_once(self, name: str, *, then: str | None = None, mix: float = 0.12) -> None:
        """Play a reaction, then loop the specified or previously looping animation."""
        if not name or (then is not None and not then):
            raise ValueError("Provide non-empty animation names")
        self._send("one_shot", name, then, self._mix_time(mix))
        self.resume()

    def queue_animation(self, name: str, *, loop: bool = False, mix: float = 0.0) -> None:
        """Start the next animation at the end of the current cycle, with optional overlap."""
        self._send("queue", name, loop, self._mix_time(mix))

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
    ) -> None:
        """Start an overlay track (1..31), or fade it out by supplying None."""
        if type(track) is not int or not 1 <= track <= 31 or not 0 <= alpha <= 1:
            raise ValueError("Overlay tracks use indices 1..31 and alpha in [0, 1]")
        self._send("overlay", track, name, loop, self._mix_time(mix), alpha)

    async def _dispatch(self, kind, data):
        if kind == "animation_change":
            await _emit(self._on_animation_change, self, data, "animation_change")
        else:
            await super()._dispatch(kind, data)

    def set_skin(self, name: str) -> None:
        self._send("skin", name)

    def seek(self, seconds: float) -> None:
        """Scrub the active track, resolving a pending blend and keeping overlays and queue."""
        if not math.isfinite(seconds) or seconds < 0:
            raise ValueError("Time must be finite and non-negative")
        self._send("seek", seconds)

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
        with self._guard:
            for key in list(self._coalesced):
                if isinstance(key, tuple) and key[0] in ("slot", "bone_visible"):
                    del self._coalesced[key]
            self._commands.append(("reset_visibility",))
        self._wake()

    def refit(self) -> None:
        """Fit to the next pose, then keep those bounds during playback."""
        self._send("refit")
