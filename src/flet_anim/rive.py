"""Rive control for a full Flet client. Only flet-rive owns the Flutter extension."""

import math
from dataclasses import field
from pathlib import Path

import flet as ft
from PIL import Image

from .core._paths import local_path
from .core._standalone import Standalone


# This Python descriptor serializes the Dart protocol only. The Flet 1.1.4
# client reads "art_board" (its Python extension calls this field "artboard").
# There is no Flutter package or extension registration in this distribution.
@ft.control("Rive")
class _Canvas(ft.LayoutControl):
    src: str
    art_board: str | None = None
    fit: ft.BoxFit = ft.BoxFit.CONTAIN
    alignment: ft.Alignment | None = None
    speed_multiplier: float = 1
    animations: list[str] = field(default_factory=list)
    state_machines: list[str] = field(default_factory=list)


class Rive(Standalone, ft.Container):
    """Rive artboard, timeline or state machine. Timing is controlled by Flutter."""

    def __init__(
        self,
        src: str | Path,
        *,
        artboard: str | None = None,
        web_asset: str | None = None,
        animation: str | None = None,
        animations: list[str] | None = None,
        state_machines: list[str] | None = None,
        speed: float = 1.0,
        autoplay: bool = True,
        width=480,
        height=540,
        fit=ft.BoxFit.CONTAIN,
        alignment=ft.Alignment.CENTER,
        **layout,
    ):
        if animation and animations:
            raise ValueError("Pass either animation or animations")
        self._paused = not autoplay
        self._src = self._path(src)
        self._web_asset = self._asset(web_asset, self._src)
        self._canvas = _Canvas(
            src=self._web_asset,
            art_board=artboard,
            animations=[animation] if animation else list(animations or []),
            state_machines=list(state_machines or []),
            width=width,
            height=height,
            alignment=alignment,
            fit=fit,
        )
        self._mounted = False
        self.speed = speed
        self._capture = ft.Screenshot(content=self._canvas)
        super().__init__(content=self._capture, width=width, height=height, **layout)

    @staticmethod
    def _path(src: str | Path) -> str:
        path = local_path(src)
        with path.open("rb") as f:
            if f.read(4) != b"RIVE":
                raise ValueError("Expected a Rive binary (.riv)")
        return str(path.resolve())

    @staticmethod
    def _asset(web_asset: str | None, src: str) -> str:
        if web_asset is None:
            return Path(src).name
        if (
            not isinstance(web_asset, str)
            or any(c in web_asset for c in "\\:?#%")
            or any(p in ("", ".", "..") for p in web_asset.split("/"))
        ):
            raise ValueError("web_asset must be a relative path in the Flet assets directory")
        return web_asset

    def before_update(self) -> None:
        # The browser receives only a public asset name. Asset hosting remains
        # the application's responsibility and no server files are copied.
        self._own()
        self._canvas.src = self._web_asset if self.page.web else self._src
        super().before_update()

    def did_mount(self) -> None:
        super().did_mount()
        self._mounted = True

    def will_unmount(self) -> None:
        self._mounted = False

    @property
    def src(self) -> str:
        return self._src

    @property
    def web_asset(self) -> str:
        """Relative to the Flet assets directory. Defaults to the local file name."""
        return self._web_asset

    @property
    def paused(self) -> bool:
        return self._paused

    @property
    def speed(self) -> float:
        return self._speed

    @speed.setter
    def speed(self, value: float) -> None:
        if not math.isfinite(value) or not 0 < value <= 16:
            raise ValueError("speed must be in (0, 16]")
        self._speed = float(value)
        self._refresh()

    def _refresh(self):
        self._canvas.speed_multiplier = 0.0 if self._paused else self._speed
        if self._mounted:
            self._canvas.update()

    async def capture(self) -> Image.Image:
        """Read the current Rive artboard from the attached Flutter client."""
        import io

        if not self._mounted:
            raise RuntimeError("Mount the Rive control before capture")
        png = await self._capture.capture(pixel_ratio=1)
        with Image.open(io.BytesIO(png)) as image:
            result = image.convert("RGBA")
        if self.page.web and result.getbbox() is None:
            raise RuntimeError(
                "The Flet web client returned a fully transparent Rive capture. "
                "Use a browser screenshot for a visible artboard."
            )
        return result

    def pause(self) -> None:
        self._paused = True
        self._refresh()

    def resume(self) -> None:
        self._paused = False
        self._refresh()

    play = resume

    def set_animation(self, name: str | None) -> None:
        self._canvas.animations = [name] if name else []
        self._canvas.state_machines = []
        self._refresh()

    def set_state_machine(self, name: str | None) -> None:
        self._canvas.animations = []
        self._canvas.state_machines = [name] if name else []
        self._refresh()

    def reload(self, src: str | Path | None = None, *, web_asset: str | None = None) -> None:
        import dataclasses

        source = self._path(src or self.src)
        if src is not None or web_asset is not None:
            self._web_asset = self._asset(web_asset, source)
        self._src = source
        self._canvas = dataclasses.replace(
            self._canvas, src=self._web_asset, key=f"rive-{id(self._canvas)}"
        )
        self._capture.content = self._canvas
        if self._mounted:
            self.update()

    def stop(self) -> None:
        self._paused = True
        self._canvas.speed_multiplier = 0.0
        self.reload()

    def restart(self) -> None:
        self._paused = False
        self._canvas.speed_multiplier = self._speed
        self.reload()
