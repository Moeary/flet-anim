"""A dialog that lets the user accept the Live2D agreements and install the runtime."""

import asyncio
import os
import re
import sys
from contextlib import suppress
from pathlib import Path

import flet as ft

from ..capabilities import missing_dependencies
from . import license as terms
from .build import SDK_PAGE
from .runtime import runtime_installed

_TEXT = {
    "en": {
        "title": "Enable Live2D",
        "intro": "Live2D support uses software that Live2D Inc. licenses to you directly. "
        "Read both agreements before you continue.",
        "publish": "Publishing an application can need a separate license",
        "check": "I have read and accept both agreements",
        "accept": "Accept and continue",
        "decline": "Decline",
        "close": "Close",
        "build": "Downloading the official SDK and compiling. This can take several minutes.",
        "local": "Compiling the bridge with your SDK. This can take several minutes.",
        "failed": "Live2D could not be installed",
        "sdk": "Get the Cubism SDK for Native",
        "packaged": "The Live2D runtime is missing from this application. Contact its developer.",
    },
    "zh": {
        "title": "启用 Live2D",
        "intro": "Live2D 功能使用由 Live2D Inc. 直接授权给你的软件。继续之前请阅读两份协议。",
        "publish": "发布应用可能另需许可",
        "check": "我已阅读并接受两份协议",
        "accept": "接受并继续",
        "decline": "不接受",
        "close": "关闭",
        "build": "正在下载官方 SDK 并编译，可能需要几分钟。",
        "local": "正在用你的 SDK 编译桥接库，可能需要几分钟。",
        "failed": "Live2D 安装失败",
        "sdk": "下载 Cubism SDK for Native",
        "packaged": "此应用缺少 Live2D 运行时，请联系应用开发者。",
    },
}


def _can_build() -> bool:
    """A packaged app has no Python command line. Its executable must not be started again."""
    name = Path(sys.executable or "").name.lower().removesuffix(".exe")
    # An application can be called PythonPlayer.
    return not getattr(sys, "frozen", False) and bool(re.fullmatch(r"python[\d.]*[tw]*", name))


async def _build(sdk: str | Path | None) -> str | None:
    """Run build-live2d and return the end of its output if it failed."""
    command = [sys.executable, "-X", "utf8", "-m", "flet_anim", "build-live2d"]
    if sdk is not None:
        command += ["--sdk", str(Path(sdk).expanduser().resolve())]
    process = await asyncio.create_subprocess_exec(
        *command,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    try:
        output, _ = await process.communicate()
    except BaseException:
        with suppress(ProcessLookupError):
            process.kill()
        await process.wait()
        raise
    lines = [line for line in output.decode("utf-8", "replace").splitlines() if line.strip()]
    return "\n".join(lines[-8:]) or "No output" if process.returncode else None


class _Setup:
    def __init__(self, page: ft.Page, sdk: str | Path | None, language: str):
        self.page, self.sdk = page, sdk
        self.text = _TEXT[language]
        self.answer: asyncio.Future[bool] = asyncio.get_running_loop().create_future()
        self.check = ft.Checkbox(label=self.text["check"], value=False, on_change=self._checked)
        self.accept = ft.FilledButton(
            self.text["accept"], disabled=True, on_click=lambda _: self._reply(True)
        )
        self.decline = ft.TextButton(self.text["decline"], on_click=lambda _: self._reply(False))
        self.body = ft.Column(tight=True, width=440, spacing=12)
        self.dialog = ft.AlertDialog(
            modal=True, title=ft.Text(self.text["title"]), content=self.body
        )

    def _checked(self, event) -> None:
        self.accept.disabled = not self.check.value
        self.page.update()

    def _reply(self, value: bool) -> None:
        # The button is disabled in the client. Do not rely on that alone.
        if not self.answer.done() and (not value or self.check.value):
            self.answer.set_result(value)

    async def _wait(self) -> bool:
        self.answer = asyncio.get_running_loop().create_future()
        self.page.update()
        return await self.answer

    async def ask(self) -> bool:
        self.body.controls = [
            ft.Text(self.text["intro"]),
            *(ft.TextButton(name, url=url) for name, url in terms.AGREEMENTS.items()),
            ft.TextButton(self.text["publish"], url=terms.PUBLISHING),
            self.check,
        ]
        self.dialog.actions = [self.decline, self.accept]
        return await self._wait()

    async def fail(self, message: str, *, link: bool = False) -> None:
        self.body.controls = [ft.Text(message, selectable=True, size=12)]
        if link:
            self.body.controls.append(ft.TextButton(self.text["sdk"], url=SDK_PAGE))
        self.dialog.title = ft.Text(self.text["failed"])
        self.decline.content = self.text["close"]
        self.dialog.actions = [self.decline]
        await self._wait()

    async def install(self) -> bool:
        if not _can_build():
            await self.fail(self.text["packaged"])
            return False
        sdk = self.sdk or os.environ.get("CUBISM_SDK")
        self.body.controls = [ft.Text(self.text["local" if sdk else "build"]), ft.ProgressBar()]
        self.dialog.actions = []
        self.page.update()
        error = await _build(self.sdk)
        if error is None and not runtime_installed():
            error = "build-live2d finished without installing the runtime"
        if error is not None:
            await self.fail(error, link=not sdk)
            return False
        return True

    async def run(self) -> bool:
        self.page.show_dialog(self.dialog)
        try:
            if not terms.accepted():
                if not await self.ask():
                    return False
                terms.accept()
            return runtime_installed() or await self.install()
        finally:
            self.page.pop_dialog()


async def setup_live2d(
    page: ft.Page, *, sdk: str | Path | None = None, language: str = "en"
) -> bool:
    """Make Live2D usable, asking the user for everything that only they may decide.

    Shows the Live2D agreements with an empty check box. After the user accepts
    them, installs a missing runtime from an SDK folder or ZIP, or from Live2D's
    website. Returns True once models can play and False if the user declined or
    the installation failed. Returns at once when Live2D is already set up.

    Call it from a desktop app before creating a Live2D control. Visitors of a
    website cannot accept for its server. The operator runs build-live2d there.
    """
    if language not in _TEXT:
        raise ValueError("language must be en or zh")
    if missing := missing_dependencies("live2d"):
        raise RuntimeError(f"Missing {', '.join(missing)}. Install flet-anim[live2d]")
    if terms.accepted() and runtime_installed():
        return True
    if page.web:
        raise RuntimeError("Run python -m flet_anim build-live2d on the server instead")
    return await _Setup(page, sdk, language).run()
