"""Optional Flet Web entry points. Importing the player never loads an ASGI server."""

from __future__ import annotations

import asyncio
import os
from collections.abc import Awaitable, Callable
from importlib import import_module
from typing import TYPE_CHECKING, Any

import flet as ft

if TYPE_CHECKING:
    from flet.fastapi import FastAPI as _Application
else:
    # Keep introspection usable when the optional server is absent.
    _Application = Callable[
        [dict[str, Any], Callable[..., Awaitable[Any]], Callable[..., Awaitable[None]]],
        Awaitable[None],
    ]


class _FinishDisconnect:
    """Let Flet finish closing a session when its final send races a closed socket."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: dict, receive: Callable, send: Callable) -> None:
        if scope["type"] != "websocket":
            await self.app(scope, receive, send)
            return

        disconnected = False

        async def read():
            nonlocal disconnected
            if disconnected:
                return {"type": "websocket.disconnect", "code": 1006}
            event = await receive()
            if event["type"] == "websocket.disconnect":
                disconnected = True
            return event

        async def write(event):
            nonlocal disconnected
            if event["type"] != "websocket.send":
                await send(event)
            elif not disconnected:
                try:
                    await send(event)
                except OSError:
                    # ASGI 2.4: the send may detect a disconnected peer before
                    # receive does. Flet 1.1.4 awaits the sender before calling
                    # session.disconnect(), so a failed send can bypass cleanup.
                    disconnected = True

        await self.app(scope, read, write)


def web_app(main: Callable[[ft.Page], Any], **options: Any) -> _Application:
    """Create a Flet ASGI application with per-connection disconnect handling.

    Options go to flet.fastapi.app. Flet's client assets default to local hosting.
    """
    try:
        from flet.fastapi import app
    except ModuleNotFoundError as exc:
        if (exc.name or "").partition(".")[0] == "flet_web" or exc.name == "flet.fastapi":
            from ._flet_extra import requirement

            raise RuntimeError(f'Install "{requirement("web")}" on the Python host.') from exc
        raise
    options.setdefault("no_cdn", True)
    application = app(main, **options)
    application.add_middleware(_FinishDisconnect)
    return application


def run_web(
    main: Callable[[ft.Page], Any],
    *,
    host: str = "127.0.0.1",
    port: int | None = None,
    **options: Any,
) -> None:
    """Serve a local interactive app. Defaults to FLET_SERVER_PORT or port 8550.

    Use web_app() instead inside an existing ASGI process or event loop.
    """
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        pass
    else:
        raise RuntimeError("Use web_app() inside an existing event loop")
    if port is None:
        port = int(os.getenv("FLET_SERVER_PORT") or "8550")
    if type(port) is not int or not 0 <= port <= 65535:
        raise ValueError("port must be in the range 0..65535")
    app = web_app(main, **options)
    uvicorn = import_module("uvicorn")
    server = uvicorn.Server(
        uvicorn.Config(
            app, host=host, port=port, ws="websockets-sansio", timeout_graceful_shutdown=8
        )
    )
    # On Windows a reset socket can leave an asyncio Proactor transport
    # attached during shutdown. Use a selector for this server only.
    factory = asyncio.SelectorEventLoop if os.name == "nt" else None
    try:
        with asyncio.Runner(loop_factory=factory) as runner:
            runner.run(server.serve())
    except KeyboardInterrupt:
        pass
