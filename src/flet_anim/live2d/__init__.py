"""Native Live2D for Python Flet."""

import math
from pathlib import Path

from flet_anim.core import AnimationEvent, AnimationView

from ..core.view import Callback, _emit

__all__ = ["Live2D", "AnimationEvent"]


class Live2D(AnimationView):
    """Display a Cubism model in a Flet desktop page. No Qt or WebView."""

    def __init__(
        self,
        src: str | Path,
        *,
        motion: tuple[str, int] | None = None,
        loop: bool = False,
        auto_blink: bool = True,
        auto_breath: bool = True,
        mouse_tracking: bool = True,
        on_motion_start: Callback | None = None,
        on_motion_end: Callback | None = None,
        **kwargs,
    ):
        self._on_motion_start = on_motion_start
        self._on_motion_end = on_motion_end
        super().__init__(
            "flet_anim.live2d.renderer",
            src,
            options={
                "auto_blink": auto_blink,
                "auto_breath": auto_breath,
                "motion": motion,
                "loop": loop,
            },
            mouse_tracking=mouse_tracking,
            **kwargs,
        )

    def play_motion(self, group: str, index: int = 0, *, loop: bool = False):
        self._send("motion", group, index, loop)

    async def _dispatch(self, kind, data):
        if kind == "motion_start":
            await _emit(self._on_motion_start, self, data)
        elif kind == "motion_end":
            await _emit(self._on_motion_end, self, data)
        else:
            await super()._dispatch(kind, data)

    def set_part_opacity(self, name: str, value: float | None):
        """Set a Cubism Part's opacity. Use None to restore the SDK's pose."""
        if value is not None and not 0 <= value <= 1:
            raise ValueError("Expected opacity between 0 and 1")
        self._send("part", name, value, key=("part", name))

    def reset_parameters(self):
        """Release all held parameters and reset the model."""
        with self._guard:
            for key in list(self._coalesced):
                if isinstance(key, tuple) and key[0] == "parameter":
                    del self._coalesced[key]
        self._send("reset_parameters")

    def stop_motion(self):
        self._send("stop_motion")

    def set_expression(self, name: str | None):
        """Pass None to reset the expression."""
        self._send("expression", name)

    def set_parameter(self, name: str, value: float | None):
        """Hold one parameter at a value, or release it with None."""
        if value is not None and not math.isfinite(value):
            raise ValueError("Parameter must be finite")
        self._send("parameter", name, value, key=("parameter", name))

    def set_auto_blink(self, enabled: bool):
        self._send("blink", enabled, key="blink")

    def set_auto_breath(self, enabled: bool):
        self._send("breath", enabled, key="breath")
