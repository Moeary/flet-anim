"""Desktop checks start hidden. A late snapshot must not hide their window again."""

import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from run_example import show_window  # noqa: E402


async def test_late_snapshot_cannot_hide_the_window():
    page = SimpleNamespace(window=SimpleNamespace(visible=False), update=Mock())
    task = asyncio.create_task(show_window(page, settle=0, steady=0.15))
    await asyncio.sleep(0.05)
    assert page.window.visible and not task.done()
    page.window.visible = False
    await asyncio.wait_for(task, 2)
    assert page.window.visible and page.update.call_count == 3
