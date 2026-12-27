"""Optional progress and error UI for installing a missing Live2D runtime."""

import asyncio
import os
import sys
from contextlib import suppress
from pathlib import Path

import flet as ft

from .._python import has_python
from ..capabilities import check_backend
from . import license as terms
from .build import SDK_PAGE
from .runtime import core_library, uses_bundled

_TEXT = {
    "en": {
        "title": "Enable Live2D",
        "notice": terms.NOTICE,
        "close": "Close",
        "build": "Downloading the official SDK and compiling. This can take several minutes.",
        "local": "Compiling the bridge with your SDK. This can take several minutes.",
        "failed": "Live2D could not be installed",
        "sdk": "Get the Cubism SDK for Native",
        "packaged": "The Live2D runtime is missing from this application. Contact its developer.",
    },
    "zh": {
        "title": "启用 Live2D",
        "notice": "下载、安装或使用 Live2D 组件即表示接受相应的 Live2D 协议。",
        "close": "关闭",
        "build": "正在下载官方 SDK 并编译，可能需要几分钟。",
        "local": "正在用你的 SDK 编译桥接库，可能需要几分钟。",
        "failed": "Live2D 安装失败",
        "sdk": "下载 Cubism SDK for Native",
        "packaged": "此应用缺少 Live2D 运行时，请联系应用开发者。",
    },
}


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
        self.closed = asyncio.Event()
        self.body = ft.Column(tight=True, width=440, spacing=12)
        self.dialog = ft.AlertDialog(
            modal=True, title=ft.Text(self.text["title"]), content=self.body
        )

    async def fail(self, message: str, *, link: bool = False) -> None:
        self.body.controls = [ft.Text(message, selectable=True, size=12)]
        if link:
            self.body.controls.append(ft.TextButton(self.text["sdk"], url=SDK_PAGE))
        self.dialog.title = ft.Text(self.text["failed"])
        self.dialog.actions = [
            ft.TextButton(self.text["close"], on_click=lambda _: self.closed.set())
        ]
        self.page.update()
        await self.closed.wait()

    async def install(self) -> bool:
        if not has_python():
            await self.fail(self.text["packaged"])
            return False
        sdk = self.sdk or os.environ.get("CUBISM_SDK")
        self.body.controls = [
            ft.Text(self.text["local" if sdk else "build"]),
            ft.ProgressBar(),
            ft.Text(self.text["notice"]),
            *(ft.TextButton(name, url=url) for name, url in terms.AGREEMENTS.items()),
        ]
        self.page.update()
        try:
            error = await _build(self.sdk)
        except OSError as exc:
            error = str(exc)
        if error is None:
            check = check_backend("live2d")
            if not check.ready:
                error = f"{check.message} {check.hint}"
        if error is not None:
            await self.fail(error, link=not sdk)
            return False
        return True

    async def run(self) -> bool:
        self.page.show_dialog(self.dialog)
        try:
            return await self.install()
        finally:
            self.page.pop_dialog()


async def setup_live2d(
    page: ft.Page, *, sdk: str | Path | None = None, language: str = "en"
) -> bool:
    """Return immediately if the runtime is present, otherwise install it on desktop.

    Calling this function with a missing runtime starts a local build and may
    download the SDK and Framework. Show progress and return False on failure.
    A damaged desktop wheel or invalid Core override needs repair in place.
    On a web server, install the runtime on the host before serving requests.
    """
    if language not in _TEXT:
        raise ValueError("language must be en or zh")
    check = check_backend("live2d")
    if check.ready:
        return True
    core = core_library()
    if (
        check.code != "live2d_runtime_missing"
        or uses_bundled()
        or (core is not None and not core.is_file())
    ):
        raise RuntimeError(f"{check.message}. {check.hint}")
    if page.web:
        raise RuntimeError("Run python -m flet_anim build-live2d on the server instead")
    return await _Setup(page, sdk, language).run()
