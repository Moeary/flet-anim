"""Drive the action browser through real Flet frames and asset-only fallback."""

import asyncio
import json
import os
import runpy
import sys
import tempfile
import traceback
from pathlib import Path
from types import SimpleNamespace

import flet as ft

import flet_anim as anim

passed = False


async def main(page: ft.Page):
    global passed
    page.window.skip_task_bar = True
    page.window.opacity = 0
    if sys.platform != "linux":
        page.window.top = page.window.left = -12000
    entry = (
        Path(sys.argv[1])
        if len(sys.argv) > 1
        else Path(__file__).resolve().parents[1] / "examples/actions.py"
    )
    browser = runpy.run_path(str(entry))["ActionBrowser"](page)
    shot = ft.Screenshot(content=browser.root, expand=True)
    page.add(shot)
    page.window.visible = True
    page.update()
    try:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "naked.model3.json"
            path.write_text(
                json.dumps(
                    {
                        "FileReferences": {
                            "Moc": "missing.moc3",
                            "Textures": ["x.png"],
                            "Motions": {
                                "group": [{"File": f"{i}.motion3.json"} for i in range(51)]
                            },
                        }
                    }
                ),
                encoding="utf8",
            )
            await browser.load(path)
            assert browser.actor is None and len(browser.actions) == 51
            browser.turn(1)
            assert browser.rows.controls[0].data == 24
            browser.search.value = "group[50]"
            browser.filter(None)
            assert len(browser.rows.controls) == 1
            browser.rows.controls[0].on_click(None)
            assert browser.selected.index == 50 and browser.copy.disabled is False
            assert browser.loop.disabled and browser.code.value.endswith("(50)")
        source = anim.sample("spine")
        inputs = [source]
        if anim.available("live2d") and os.getenv("LIVE2D_MODEL"):
            inputs.append(Path(os.environ["LIVE2D_MODEL"]))
        if os.getenv("SPINE_MODEL"):
            inputs.append(Path(os.environ["SPINE_MODEL"]))
        for current in inputs:
            old = browser.actor
            await browser.load(current)
            if old is not None:
                assert old.renderer_pid is None and not old.mounted
            actor = browser.actor
            if not anim.available("spine", family="4.2"):
                assert actor is None and len(browser.actions) == 2
                break
            assert actor
            async with asyncio.timeout(float(os.environ.get("FLET_ANIM_TEST_TIMEOUT", "45"))):
                while actor.frames_rendered < 2:
                    if actor.last_error:
                        raise RuntimeError(actor.last_error)
                    await asyncio.sleep(0.04)
            items = browser.actions
            assert items and items.pairs() == actor.actions.pairs()
            if current == source and os.getenv("FLET_ANIM_ACTION_SHOT"):
                await asyncio.sleep(0.6)
                Path(os.environ["FLET_ANIM_ACTION_SHOT"]).write_bytes(
                    await shot.capture(pixel_ratio=1)
                )
            for item in items:
                browser.activate(item)
                state = (await actor.flush()).state
                assert not actor.last_error
                if isinstance(actor, anim.Live2D):
                    assert tuple(state["motion"]) == item.motion
                else:
                    assert state["animation"] == item.motion
            browser.toggle(None)
            assert actor.paused
            browser.play_once(None)
            await actor.flush()
            assert not actor.paused
            print("Browser played", len(items), items.kind, "actions", flush=True)
        passed = True
    except Exception:
        traceback.print_exc()
    finally:
        await browser.close(SimpleNamespace(type=ft.WindowEventType.CLOSE))


def check():
    """A successful Python run must also close the native window cleanly."""
    from unittest.mock import patch

    import flet_desktop

    clients = []
    launch = flet_desktop.open_flet_view_async

    async def tracked(*args, **kwargs):
        client, pid_file = await launch(*args, **kwargs)
        clients.append(client)
        return client, pid_file

    with patch.object(flet_desktop, "open_flet_view_async", tracked):
        anim.run_desktop(main, view=ft.AppView.FLET_APP_HIDDEN)
    codes = [client.returncode for client in clients]
    print("Action browser client exit codes", codes, flush=True)
    if not passed or not clients or any(code != 0 for code in codes):
        raise SystemExit(1)


if __name__ == "__main__":
    check()
