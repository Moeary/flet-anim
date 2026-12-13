"""Native Live2D for Python Flet."""

import math
from collections.abc import Mapping
from pathlib import Path

from flet_anim.core import AnimationEvent
from flet_anim.core.model import ModelView

from ..core.view import Callback, _emit

__all__ = ["Live2D", "AnimationEvent"]


class Live2D(ModelView):
    """Display a Cubism model from a native Python host in a Flet page."""

    def __init__(
        self,
        src: str | Path,
        *,
        motion: tuple[str, int] | None = None,
        loop: bool = False,
        auto_blink: bool = True,
        auto_breath: bool = True,
        lip_sync_ids: list[str] | tuple[str, ...] | None = None,
        mouse_tracking: bool = True,
        core: str | Path | None = None,
        on_motion_start: Callback | None = None,
        on_motion_end: Callback | None = None,
        **kwargs,
    ):
        if lip_sync_ids is not None and (
            not isinstance(lip_sync_ids, (list, tuple))
            or not lip_sync_ids
            or not all(isinstance(name, str) and name for name in lip_sync_ids)
        ):
            raise ValueError("lip_sync_ids must contain one or more parameter names")
        self._on_motion_start = on_motion_start
        self._on_motion_end = on_motion_end
        super().__init__(
            "flet_anim.live2d.renderer",
            src,
            options={
                "core": str(Path(core).expanduser().resolve()) if core else None,
                "auto_blink": auto_blink,
                "auto_breath": auto_breath,
                "lip_sync_ids": list(dict.fromkeys(lip_sync_ids)) if lip_sync_ids else None,
                "motion": motion,
                "loop": loop,
            },
            mouse_tracking=mouse_tracking,
            **kwargs,
        )

    def play_motion(self, group: str, index: int = 0, *, loop: bool = False) -> None:
        self._send("motion", group, index, loop)

    async def _dispatch(self, kind, data):
        if kind == "motion_start":
            await _emit(self._on_motion_start, self, data, "motion_start")
        elif kind == "motion_end":
            await _emit(self._on_motion_end, self, data, "motion_end")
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

    def reset_visibility(self) -> None:
        """Restore hidden parts while preserving explicit opacity overrides."""
        with self._guard:
            for key in list(self._coalesced):
                if isinstance(key, tuple) and key[0] == "part_visible":
                    del self._coalesced[key]
            self._commands.append(("reset_visibility",))
        self._wake()

    def reset_parameters(self) -> None:
        """Release all held parameters and reset the model."""
        with self._guard:
            self._coalesced.pop("lip_sync", None)
            for key in list(self._coalesced):
                if isinstance(key, tuple) and key[0] == "parameter":
                    del self._coalesced[key]
        self._send("reset_parameters")

    def stop_motion(self) -> None:
        self._send("stop_motion")

    def set_expression(self, name: str | None, *, duration: float | None = None) -> None:
        """Pass None to reset. A temporary expression lasts duration seconds."""
        if duration is None:
            self._send("expression", name)
        elif name is None or not math.isfinite(duration) or not 0 < duration <= 3600:
            raise ValueError("Temporary expressions need a name and duration in (0, 3600]")
        else:
            self._send("expression", name, float(duration))

    def set_lip_sync(self, level: float | None) -> None:
        """Set a normalized mouth opening. None releases the override."""
        if level is not None and not 0 <= level <= 1:
            raise ValueError("Expected a lip sync level between 0 and 1")
        self._send("lip_sync", None if level is None else float(level), key="lip_sync")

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
            self._coalesced.update(pending.items())
        if pending:
            self._wake()

    def set_auto_blink(self, enabled: bool) -> None:
        self._send("blink", enabled, key="blink")

    def set_auto_breath(self, enabled: bool) -> None:
        self._send("breath", enabled, key="breath")
