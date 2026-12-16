"""Drive the action browser through real Flet frames and asset-only fallback."""

import ast
import asyncio
import io
import json
import os
import runpy
import sys
import tempfile
import traceback
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import flet as ft
from PIL import Image

import flet_anim as anim

# Isolated runs (python -I) leave this directory out of the path.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_example import show_window  # noqa: E402

passed = False


async def wait_for_browser_paint(page: ft.Page, shot: ft.Screenshot) -> None:
    # GTK can acknowledge the native window while Flutter still exposes the
    # initial 1x1 surface. Require an actual render before closing the client.
    last = None
    try:
        async with asyncio.timeout(float(os.environ.get("FLET_ANIM_TEST_TIMEOUT", "45"))):
            await page.window.wait_until_ready_to_show()
            while True:
                preview = await shot.capture(pixel_ratio=0.5)
                with Image.open(io.BytesIO(preview)) as screen:
                    low, high = screen.convert("L").getextrema()
                    last = screen.size, low, high
                    if screen.width > 100 and screen.height > 100 and low < high:
                        print("Asset-only browser painted", screen.size, flush=True)
                        return
                await asyncio.sleep(0.1)
    except TimeoutError as exc:
        raise TimeoutError(
            f"No painted browser frame. Last size and intensity range: {last}"
        ) from exc


async def main(page: ft.Page):
    global passed
    page.window.skip_task_bar = True
    page.window.opacity = 0
    if sys.platform != "linux":
        page.window.top = page.window.left = -12000
    entry = (
        Path(sys.argv[1])
        if len(sys.argv) > 1
        else Path(__file__).resolve().parents[2] / "examples/actions.py"
    )
    browser = runpy.run_path(str(entry))["ActionBrowser"](page)
    shot = ft.Screenshot(content=browser.root, expand=True)
    page.add(shot)
    try:
        await show_window(page)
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
            assert not browser.copy_table.disabled
            # Never touch the user's clipboard in automated runs.
            with patch.object(browser, "_copy", new_callable=AsyncMock) as clipboard:
                for menu in browser.copy_table.items:
                    await menu.on_click(SimpleNamespace(control=menu))
                    content = clipboard.await_args.args[0]
                    if menu.data == "pairs":
                        assert ast.literal_eval(content) == list(browser.actions.pairs())
                    elif menu.data == "dict":
                        assert ast.literal_eval(content) == browser.actions.as_dict()
                    else:
                        assert json.loads(content) == browser.actions.to_list()
                assert clipboard.await_count == 3
            print("Filtered view exported all 51 actions in three formats", flush=True)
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
                # This path has no renderer to send frame acknowledgements.
                await wait_for_browser_paint(page, shot)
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
            assert browser.code.value.endswith(", once=True)")
            assert browser.key_code.value.endswith(", once=True)")
            await actor.flush()
            browser.repeat(None)
            assert "once=" not in browser.code.value
            assert not actor.paused
            print("Browser played", len(items), items.kind, "actions", flush=True)
        passed = True
    except Exception:
        traceback.print_exc()
    finally:
        await browser.close(SimpleNamespace(type=ft.WindowEventType.CLOSE))


def check():
    """A successful Python run must also close the native window cleanly."""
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
