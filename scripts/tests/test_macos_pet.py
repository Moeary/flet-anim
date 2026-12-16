"""macOS transport contracts. The native probe also has a real-desktop check."""

import asyncio
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import pytest

import flet_anim as anim
from flet_anim.pet import _flet, _macos


def native(x=64, y=100, number=1001):
    return _macos.WindowInfo(7123, number, x, y, 192, 192, 0.35, True)


def frame(byte=2):
    return anim.Frame(2, 2, bytes([byte] * 16), {}, [])


async def client(monkeypatch, *, visible=True):
    monkeypatch.setattr(_flet, "sys", SimpleNamespace(platform="darwin"))
    monkeypatch.setattr(_macos, "screen_of", lambda _: (0, 0, 1024, 768))
    notify = Mock()
    surface = _flet.FletWindow((192, 192), notify)
    surface._options = anim.PetSettings(x=64, y=100, opacity=0.35, visible=visible)
    win = SimpleNamespace(
        wait_until_ready_to_show=AsyncMock(),
        left=None,
        top=None,
        width=None,
        height=None,
        ignore_mouse_events=False,
    )
    changes = []

    def update():
        changes.append((win.left, win.top, win.visible, win.opacity, win.ignore_mouse_events))

    win.update = update
    page = SimpleNamespace(
        window=win,
        app_visible=True,
        add=lambda _: None,
        update=update,
        wait_until_visible=AsyncMock(),
    )
    surface._placed.set()
    # The next test covers the real intervals.
    monkeypatch.setattr(surface, "_settle", AsyncMock())
    monkeypatch.setattr(surface, "_keep_shown", AsyncMock())
    await surface._connected(SimpleNamespace(page=page))
    await surface._ready
    surface._client_pid = 7123
    render = AsyncMock()
    monkeypatch.setattr(surface._image, "render_rgba", render)
    with patch.object(_macos, "window_info", return_value=native()):
        await surface.draw(frame())
    return surface, win, changes, render, notify


async def test_window_is_shown_only_after_its_moves_were_reported(monkeypatch):
    """A state collected before the window was shown would hide it again."""
    monkeypatch.setattr(_flet, "sys", SimpleNamespace(platform="darwin"))
    surface = _flet.FletWindow((192, 192), Mock())
    surface._options = anim.PetSettings(x=64, y=100)
    surface._placed.set()
    win = SimpleNamespace(wait_until_ready_to_show=AsyncMock())
    loop, shown = asyncio.get_running_loop(), []

    def update():
        if win.visible:
            shown.append(loop.time())

    page = SimpleNamespace(window=win, app_visible=True, add=lambda _: None, update=update)
    opening = asyncio.create_task(surface._connected(SimpleNamespace(page=page)))
    for _ in range(4):  # AppKit animates the window to its corner.
        await asyncio.sleep(0.12)
        await surface._event(SimpleNamespace(type=_flet.ft.WindowEventType.BLUR))
        moved = loop.time()
        assert not shown
    await asyncio.wait_for(surface._ready, 2)
    assert len(shown) == 1 and shown[0] - moved >= 0.28

    win.visible = False
    await asyncio.wait_for(opening, 3)
    assert win.visible and len(shown) == 2


class MacClient:
    """Window geometry as Flet 1.1.4 and AppKit handle it on macOS."""

    def __init__(self, surface):
        self.surface = surface
        self.window = SimpleNamespace(wait_until_ready_to_show=AsyncMock(), visible=True)
        self.page = SimpleNamespace(
            window=self.window,
            app_visible=True,
            add=lambda _: self.update(),
            update=self.update,
            wait_until_visible=AsyncMock(),
        )
        self.frame = [112, 84, 800, 600]
        self.bar = False
        self.known, self.control, self.applied = {}, {}, {}
        self.running, self.tasks = None, set()

    def update(self):
        # Only properties that changed in Python are sent.
        now = {k: getattr(self.window, k, None) for k in ("left", "top", "width", "height")}
        now["bar"] = getattr(self.window, "title_bar_hidden", False)
        now["fixed"] = getattr(self.window, "resizable", True) is False
        now["maximized"] = getattr(self.window, "maximized", None)
        patch = {k: v for k, v in now.items() if self.known.get(k) != v}
        self.known.update(patch)
        self.control.update(patch)
        if patch and (self.running is None or self.running.done()):
            self.running = self.spawn(self.apply())

    def spawn(self, coroutine):
        task = asyncio.ensure_future(coroutine)
        self.tasks.add(task)
        return task

    async def apply(self):
        await asyncio.sleep(0.01)
        x, y, width, height = self.frame

        def changed(*keys):
            new = {k: self.control.get(k) for k in keys}
            if None in new.values() or all(self.applied.get(k) == v for k, v in new.items()):
                return None
            if "bar" not in new and self.control.get("maximized"):
                return None
            self.applied.update(new)
            return list(new.values())

        if size := changed("width", "height"):
            self.frame = [x, y, *size]
            self.spawn(self.report())
        if place := changed("left", "top"):
            self.frame[:2] = place
        if changed("bar") == [True]:
            self.shrink()

    def shrink(self):
        x, y, width, height = self.frame
        self.frame = [x, y + 32, width, height - 32]
        self.spawn(self.report())

    async def report(self):
        """A new layout updates the control, but not the values applied last."""
        await asyncio.sleep(0.03)
        values: dict = dict(zip(("left", "top", "width", "height"), self.frame, strict=True))
        values["maximized"] = self.control.get("fixed", False)
        self.control.update(values)
        self.known.update(values)
        vars(self.window).update(values)
        await self.surface._event(SimpleNamespace(type=_flet.ft.WindowEventType.RESIZED))

    def info(self, *args, **kwargs):
        x, y, width, height = self.frame
        return _macos.WindowInfo(7123, 58, x, y, width, height, 0.35, True)


async def test_title_bar_height_is_not_taken_off_the_window(monkeypatch):
    monkeypatch.setattr(_flet, "sys", SimpleNamespace(platform="darwin"))
    surface = _flet.FletWindow((192, 192), Mock())
    surface._options = anim.PetSettings(x=212, y=170)
    mac = MacClient(surface)
    monkeypatch.setattr(_macos, "window_info", mac.info)
    monkeypatch.setattr(surface, "_keep_shown", AsyncMock())
    await asyncio.wait_for(surface._connected(SimpleNamespace(page=mac.page)), 5)
    await surface._ready
    assert mac.frame == [212, 170, 192, 192]
    surface._client_pid = 7123
    await surface._confirm_mac_position(surface._options)

    # The client skips values that it has applied before. A window that AppKit
    # changed needs another value first.
    for number in (58, None):
        surface._window_number = number
        mac.shrink()
        await asyncio.sleep(0.05)
        assert mac.frame == [212, 202, 192, 160]
        await asyncio.wait_for(surface._confirm_mac_position(surface._options), 10)
        assert mac.frame == [212, 170, 192, 192]
        await asyncio.gather(*mac.tasks)
        assert mac.control["height"] == 192 and mac.control["top"] == 170
    surface._notify.assert_not_called()


async def test_automatic_corner_keeps_the_requested_size(monkeypatch):
    """A window that cannot be resized counts as maximized, which blocks its size."""
    monkeypatch.setattr(_flet, "sys", SimpleNamespace(platform="darwin"))
    surface = _flet.FletWindow((192, 192), Mock())
    surface._options = anim.PetSettings()
    mac = MacClient(surface)
    monkeypatch.setattr(surface, "_keep_shown", AsyncMock())
    await asyncio.wait_for(surface._connected(SimpleNamespace(page=mac.page)), 5)
    await surface._ready
    await asyncio.gather(*mac.tasks)
    assert mac.frame[2:] == [192, 192] and mac.control["fixed"]


async def test_unconfirmed_windows_are_described(monkeypatch):
    surface, _, _, _, _ = await client(monkeypatch)
    api = SimpleNamespace(windows=lambda pid: [replace(native(), width=800)] * 2)
    monkeypatch.setattr(_macos, "_api", lambda: api)
    monkeypatch.setattr(_flet.asyncio, "sleep", AsyncMock())
    surface._window_number = None
    with pytest.raises(RuntimeError, match=r"corner.*'width': 192.*Native windows: \[\(1001, 64"):
        await surface.mac_corner()


@pytest.mark.parametrize("move", [False, True])
async def test_hide_does_not_order_out_and_show_reuses_client(monkeypatch, move):
    surface, win, changes, render, notify = await client(monkeypatch)
    identity = surface._page, surface._image
    read = Mock(return_value=native(212, 170) if move else native())
    monkeypatch.setattr(_macos, "window_info", read)
    if move:
        await surface.apply(replace(surface._options, x=212, y=170))
    pos = (212, 170) if move else (64, 100)
    await surface.apply(replace(surface._options, visible=False))
    assert changes[-1] == (*pos, True, 0, True)
    # Only the style and the first position are sent to a hidden window.
    assert [entry[2] for entry in changes[:3]] == [False, False, True]
    assert all(entry[2] for entry in changes[2:])
    await surface.apply(replace(surface._options, visible=True))
    assert changes[-1] == (*pos, True, 0.35, False)
    await surface.draw(frame(3))
    assert render.await_count == 2
    assert identity == (surface._page, surface._image)
    assert surface._window_number == 1001
    notify.assert_not_called()


async def test_hidden_restore_primes_one_frame_without_an_invisible_ack(monkeypatch):
    surface, win, changes, render, notify = await client(monkeypatch, visible=False)
    assert changes[-1] == (64, 100, True, 0, True)
    render.assert_not_awaited()
    monkeypatch.setattr(_macos, "window_info", Mock(return_value=native(212, 170)))
    await surface.apply(replace(surface._options, x=212, y=170))
    await surface.apply(replace(surface._options, visible=True))
    render.assert_awaited_once_with(2, 2, frame().pixels, premultiplied=True)
    assert surface._last is None
    assert changes[-1] == (212, 170, True, 0.35, False)
    await surface.draw(frame(5))
    assert render.await_count == 2


async def test_moved_event_cannot_reinstate_an_old_snapshot(monkeypatch):
    surface, win, changes, render, notify = await client(monkeypatch)
    read = Mock(side_effect=[native(), native(212, 170), native(212, 170)])
    monkeypatch.setattr(_macos, "window_info", read)
    await surface.apply(replace(surface._options, x=212, y=170))
    assert read.call_count == 2 and read.call_args.kwargs == {"number": 1001, "settling": True}
    # Flet reports a delayed window snapshot after the move has settled.
    win.left, win.top = 64, 100
    await surface._event(SimpleNamespace(type=_flet.ft.WindowEventType.MOVED))
    notify.assert_called_once_with("move", 212, 170)
    assert (surface._options.x, surface._options.y) == (212, 170)
    await surface.apply(replace(surface._options, visible=False))
    # The next update must never replay stale coordinates.
    assert changes[-1] == (212, 170, True, 0, True)


async def test_ignored_move_has_one_native_retry_and_an_explicit_error(monkeypatch):
    surface, win, changes, _, notify = await client(monkeypatch)
    monkeypatch.setattr(_macos, "window_info", Mock(return_value=native()))
    monkeypatch.setattr(_flet.asyncio, "sleep", AsyncMock())
    with pytest.raises(RuntimeError, match=r"did not confirm move.*212.*64"):
        await surface.apply(replace(surface._options, x=212, y=170))
    assert [item[:2] for item in changes[-4:]] == [(212, 170), (64, 100), (212, 170), (64, 100)]
    notify.assert_called_once_with("move", 64, 100)
    assert not surface._placing and surface._options.x == 64


async def test_wrong_window_id_is_not_substituted(monkeypatch):
    app = SimpleNamespace(
        windows=lambda pid: [native(number=9), replace(native(number=10), width=800)]
    )
    monkeypatch.setattr(_macos, "_api", lambda: app)
    assert _macos.window_info(7123, (192, 192)).number == 9
    assert _macos.window_info(7123, (192, 192), number=21) is None
    assert _macos.window_info(7123, (192, 192), number=10).width == 800


async def test_hide_waits_for_inflight_frame_without_issuing_another(monkeypatch):
    surface, win, changes, render, _ = await client(monkeypatch)
    entered = asyncio.Event()
    finish = asyncio.Event()

    async def slow(*args, **kwargs):
        entered.set()
        await finish.wait()

    render.side_effect = slow
    in_flight = asyncio.create_task(surface.draw(frame(3)))
    await asyncio.wait_for(entered.wait(), timeout=2)
    hiding = asyncio.create_task(surface.apply(replace(surface._options, visible=False)))
    await asyncio.sleep(0)
    assert not hiding.done() and win.opacity == 0.35
    finish.set()
    await asyncio.gather(in_flight, hiding)
    await surface.draw(frame(4))
    assert render.await_count == 2 and changes[-1][3:] == (0, True)
    assert surface._last.pixels == frame(4).pixels


async def test_launcher_exit_is_not_a_client_close(monkeypatch):
    surface, _, _, _, notify = await client(monkeypatch)
    surface._server = SimpleNamespace(session=object())
    surface._process = SimpleNamespace(wait=AsyncMock(return_value=0))
    alive = Mock(return_value=True)
    monkeypatch.setattr(_macos, "running", alive)
    watcher = asyncio.create_task(surface._wait_for_exit())
    await asyncio.sleep(0)
    assert not watcher.done()
    notify.assert_not_called()
    alive.return_value = False
    await asyncio.wait_for(watcher, timeout=1)
    notify.assert_called_once_with("exit", 0, 0)


def test_client_pid_is_the_app_pid_not_the_launcher(tmp_path):
    path = tmp_path / "client.pid"
    path.write_text("7123\n", encoding="ascii")
    assert _macos.client_pid(str(path)) == 7123
    for invalid in ("0", "-1", "not pid"):
        path.write_text(invalid, encoding="ascii")
        with pytest.raises((ValueError, RuntimeError)):
            _macos.client_pid(str(path))


async def test_mac_disposal_attempts_both_steps_and_propagates_error(monkeypatch):
    surface, win, changes, render, notify = await client(monkeypatch)
    surface._process = SimpleNamespace(returncode=0)
    surface._server = SimpleNamespace(session=object(), close=AsyncMock())
    server = surface._server
    surface._page.controls = []
    win.destroy = AsyncMock(side_effect=OSError("macOS destroy failed"))
    with pytest.raises(OSError, match="macOS destroy failed"):
        await surface.close()
    win.destroy.assert_awaited_once()
    server.close.assert_awaited_once()
    assert surface._page is None and surface._server is None


async def test_position_retry_confirms_second_native_position(monkeypatch):
    surface, win, changes, render, notify = await client(monkeypatch)
    read = Mock(side_effect=[native()] * 12 + [native(212, 170)])
    monkeypatch.setattr(_macos, "window_info", read)
    monkeypatch.setattr(_flet.asyncio, "sleep", AsyncMock())
    result = await surface.apply(replace(surface._options, x=212, y=170))
    assert (result.x, result.y) == (212, 170)
    win.wait_until_ready_to_show.assert_awaited_once()
    assert [item[:2] for item in changes[-3:]] == [(212, 170), (64, 100), (212, 170)]
    assert win.maximized is False and win.minimized is False
    assert surface._window_number == 1001
    notify.assert_not_called()


async def test_hidden_frame_replay_errors_propagate_and_are_retryable(monkeypatch):
    surface, win, changes, render, notify = await client(monkeypatch, visible=False)
    monkeypatch.setattr(_macos, "window_info", Mock(return_value=native()))
    render.side_effect = [RuntimeError("frame confirmation failed"), None]
    visible = replace(surface._options, visible=True)
    with pytest.raises(RuntimeError, match="frame confirmation failed"):
        await surface.apply(visible)
    assert surface._last and not surface._options.visible
    assert win.opacity == 0 and win.ignore_mouse_events
    await surface.apply(visible)
    assert surface._options.visible and surface._last is None
    assert render.await_count == 2


async def test_new_move_invalidates_pending_native_read(monkeypatch):
    surface, win, changes, render, notify = await client(monkeypatch)
    entered = asyncio.Event()
    done = asyncio.Event()

    async def read(settings):
        if settings.x == 64:
            entered.set()
            await done.wait()
            return native(99, 99)
        return native(212, 170)

    monkeypatch.setattr(surface, "_read_mac_window", read)
    event = asyncio.create_task(
        surface._event(SimpleNamespace(type=_flet.ft.WindowEventType.MOVED))
    )
    await asyncio.wait_for(entered.wait(), 2)
    await surface.apply(replace(surface._options, x=212, y=170))
    done.set()
    await event
    notify.assert_not_called()
    assert (surface._options.x, surface._options.y) == (212, 170)


def test_native_window_info_releases_its_snapshot_even_on_failure(monkeypatch):
    server = object.__new__(_macos._WindowServer)
    server.copy = Mock(return_value=100)
    server.count = Mock(return_value=1)
    server.item = Mock(return_value=7)
    server.integer = Mock(side_effect=RuntimeError("window record unreadable"))
    server.release = Mock()
    with pytest.raises(RuntimeError, match="window record unreadable"):
        server.windows(7123)
    server.release.assert_called_once_with(100)


def test_ignores_other_processes_before_reading_native_geometry():
    server = object.__new__(_macos._WindowServer)
    server.copy = Mock(return_value=100)
    server.count = Mock(return_value=1)
    server.item = Mock(return_value=7)
    server.integer = Mock(return_value=4432)
    server.get = Mock()
    server.release = Mock()
    assert server.windows(7123) == []
    server.get.assert_not_called()
    server.release.assert_called_once_with(100)


def test_windowserver_onscreen_fallback_is_identity_specific(monkeypatch):
    server = SimpleNamespace(windows=Mock(return_value=[native(number=555)]))
    monkeypatch.setattr(_macos, "_api", lambda: server)
    assert _macos.is_onscreen(native())
    assert not _macos.is_onscreen(replace(native(), onscreen=False))
    server.windows.assert_not_called()
    assert not _macos.is_onscreen(replace(native(), onscreen=None))
    server.windows.assert_called_once_with(7123, onscreen_only=True)
    assert _macos.is_onscreen(replace(native(number=555), onscreen=None))


@pytest.mark.parametrize("disconnect,alive_at_exit", [(False, False), (True, False), (True, True)])
async def test_lost_destroy_reply_needs_real_process_and_session_shutdown(
    monkeypatch, disconnect, alive_at_exit
):
    import sys

    surface, win, changes, render, notify = await client(monkeypatch)
    surface._process = SimpleNamespace(returncode=0)
    surface._pid_file = "app.pid"
    surface._server = SimpleNamespace(session=object(), close=AsyncMock())
    server = surface._server
    surface._page.controls = []

    async def loss():
        if disconnect:
            server.session = None
        raise RuntimeError("Session closed")

    win.destroy = loss
    remove_pid_file = Mock()
    monkeypatch.setitem(
        sys.modules, "flet_desktop", SimpleNamespace(close_flet_view=remove_pid_file)
    )
    monkeypatch.setattr(_macos, "running", lambda pid: alive_at_exit)
    if alive_at_exit:
        # Exercise the timeout path without waiting for a full app shutdown.
        monkeypatch.setattr(_flet.asyncio, "sleep", AsyncMock(side_effect=TimeoutError))
        with pytest.raises(ExceptionGroup) as exc:
            await surface.close()
        assert {type(e) for e in exc.value.exceptions} == {RuntimeError, TimeoutError}
    elif disconnect:
        await surface.close()
    else:
        with pytest.raises(RuntimeError, match="Session closed"):
            await surface.close()
    server.close.assert_awaited_once()
    remove_pid_file.assert_called_once_with("app.pid")


async def test_explicit_same_move_still_verifies_the_native_location(monkeypatch):
    surface, win, changes, render, notify = await client(monkeypatch)
    read = Mock(side_effect=[native(13, 20), native()])
    monkeypatch.setattr(_macos, "window_info", read)
    await surface.apply(surface._options)
    assert read.call_count == 2 and surface._window_number == 1001
    notify.assert_not_called()


async def test_startup_ignores_transient_matches_until_native_frame_settles(monkeypatch):
    surface, win, _, _, _ = await client(monkeypatch)
    surface._window_number = None
    read = Mock(
        side_effect=[
            native(),
            native(64, 132),
            replace(native(), height=160),
            None,
            native(number=60),
            native(number=61),
            native(number=61),
            # Matched twice, but not once the client had reported everything.
            replace(native(number=61), height=160),
            native(number=61),
            native(number=61),
            native(number=61),
        ]
    )
    monkeypatch.setattr(_macos, "window_info", read)
    monkeypatch.setattr(_flet.asyncio, "sleep", AsyncMock())
    assert await surface._confirm_mac_position(surface._options) == surface._options
    assert read.call_count == 11 and surface._window_number == 61
    assert all(call.kwargs["number"] is None for call in read.call_args_list)


async def test_unmatched_startup_size_is_reasserted_before_position_is_accepted(monkeypatch):
    surface, win, changes, render, notify = await client(monkeypatch)

    async def read(settings):
        if win.height != 192:
            return None
        return native()

    monkeypatch.setattr(surface, "_read_mac_window", read)
    monkeypatch.setattr(_flet.asyncio, "sleep", AsyncMock())
    win.height = 160
    assert await surface._confirm_mac_position(surface._options) == surface._options
    assert (win.width, win.height) == (192, 192)
    assert changes[-1][:2] == (64, 100)
    notify.assert_not_called()


def test_unsettled_sizes_are_only_used_for_unambiguous_startup_recovery(monkeypatch):
    initial = replace(native(x=112, y=68), width=800, height=632)
    snapshots = [initial]
    server = SimpleNamespace(windows=lambda pid: snapshots)
    monkeypatch.setattr(_macos, "_api", lambda: server)
    assert _macos.window_info(7123, (192, 192)) is None
    assert _macos.window_info(7123, (192, 192), settling=True) == initial
    assert _macos.window_info(7123, (192, 192), number=222, settling=True) is None
    snapshots.append(replace(initial, number=4711))
    assert _macos.window_info(7123, (192, 192), settling=True) is None
    snapshots.append(native(number=9))
    assert _macos.window_info(7123, (192, 192), settling=True).number == 9


async def test_right_position_wrong_size_cannot_pass_mac_confirmation(monkeypatch):
    surface, win, changes, render, notify = await client(monkeypatch)
    old = replace(native(), height=160)
    read = Mock(return_value=old)
    monkeypatch.setattr(_macos, "window_info", read)
    monkeypatch.setattr(_flet.asyncio, "sleep", AsyncMock())
    with pytest.raises(RuntimeError, match="Observed .*160"):
        await surface._confirm_mac_position(surface._options)


async def test_visible_initial_placement_waits_for_client_paint(monkeypatch):
    surface, win, _, render, _ = await client(monkeypatch)
    surface._shown = False
    surface._window_number = None
    render.reset_mock()

    def inspect(*args, **kwargs):
        render.assert_awaited_once()
        return native()

    read = Mock(side_effect=inspect)
    monkeypatch.setattr(_macos, "window_info", read)
    await surface.draw(frame())
    assert read.call_count == 3
    assert surface._window_number == 1001


def test_title_bar_transition_can_be_found_among_menu_windows(monkeypatch):
    bars = [replace(native(number=i), x=0, y=0, width=1470, height=33) for i in range(4)]
    frame = replace(native(639, 370), height=160, alpha=0)
    rows = [*bars, frame]
    monkeypatch.setattr(_macos, "_api", lambda: SimpleNamespace(windows=lambda pid: rows))
    assert _macos.window_info(7123, (192, 192)) is None
    assert _macos.window_info(7123, (192, 192), settling=True) == frame
    rows.append(replace(frame, number=5))
    assert _macos.window_info(7123, (192, 192), settling=True) is None
    assert _macos.window_info(7123, (192, 192), number=5, settling=True).number == 5


async def test_hidden_replacement_reconciles_height_and_position_without_publishing(monkeypatch):
    surface, win, changes, render, notify = await client(monkeypatch, visible=False)
    surface._options = replace(surface._options, x=212, y=170)
    old = replace(native(639, 370), height=160, alpha=0)
    ready = replace(native(212, 170), alpha=0)
    read = Mock(side_effect=[None] * 4 + [old] * 8 + [ready] * 3)
    monkeypatch.setattr(_macos, "window_info", read)
    monkeypatch.setattr(_flet.asyncio, "sleep", AsyncMock())
    assert await surface._confirm_mac_position(surface._options) == surface._options
    # The first entry only styles the window, which is not shown yet.
    assert changes[0][2:4] == (False, 0)
    assert all(entry[3:] == (0, True) for entry in changes[1:])
    assert [u[:2] for u in changes[-2:]] == [(639, 370), (212, 170)]
    assert (win.width, win.height) == (192, 192)
    assert surface._window_number == ready.number
    render.assert_not_awaited()
    notify.assert_not_called()


async def test_final_geometry_observation_is_used_for_confirmation(monkeypatch):
    surface, win, changes, render, notify = await client(monkeypatch)
    surface._window_number = None
    # The first usable observation is at the very end of the last retry.
    read = Mock(side_effect=[None] * (12 + 24 + 36 - 1) + [native()] * 3)
    monkeypatch.setattr(_macos, "window_info", read)
    monkeypatch.setattr(_flet.asyncio, "sleep", AsyncMock())
    assert await surface._confirm_mac_position(surface._options) == surface._options
    assert surface._window_number == 1001
    assert read.call_count == 74


async def test_already_disconnected_session_never_receives_destroy(monkeypatch):
    surface, win, _, _, _ = await client(monkeypatch)
    surface._process = SimpleNamespace(returncode=0)
    server = surface._server = SimpleNamespace(session=None, close=AsyncMock())
    surface._page.controls = []
    surface._page.update = Mock(side_effect=RuntimeError("Session closed"))
    win.destroy = AsyncMock(side_effect=RuntimeError("Session closed"))
    await surface.close()
    win.destroy.assert_not_awaited()
    server.close.assert_awaited_once()


async def test_disconnect_during_control_removal_must_not_start_a_destroy_rpc(monkeypatch):
    surface, win, _, _, _ = await client(monkeypatch)
    surface._process = SimpleNamespace(returncode=0)
    server = surface._server = SimpleNamespace(session=object(), close=AsyncMock())
    surface._page.controls = []
    surface._page.update = lambda: setattr(server, "session", None)
    win.destroy = AsyncMock(side_effect=RuntimeError("Session closed"))
    await surface.close()
    win.destroy.assert_not_awaited()
    server.close.assert_awaited_once()


async def test_auto_corner_is_read_before_zoom_without_an_initial_moved_event(monkeypatch):
    from flet_anim import pet as desktop

    monkeypatch.setattr(desktop, "sys", SimpleNamespace(platform="darwin"))
    surface, _, _, _, _ = await client(monkeypatch)
    settings = anim.PetSettings(scale=0.6, opacity=0.35)
    surface._logical = (320, 320)
    surface._options = settings
    monkeypatch.setattr(desktop, "_surface", lambda *args: surface)
    pet = desktop.DesktopPet(
        anim.Gif(anim.sample("gif"), width=320, height=320), settings, "flet", None, None
    )
    snapshots = [
        None,
        *[replace(native(832, 546), height=160)] * 40,
        native(728, 410),
        replace(native(728, 410), width=272, height=272),
    ]
    read = Mock(side_effect=snapshots)
    monkeypatch.setattr(_macos, "window_info", read)
    monkeypatch.setattr(_flet.asyncio, "sleep", AsyncMock())
    await pet.configure(scale=0.85)
    assert [call.args[1] for call in read.call_args_list] == [(192, 192)] * 42 + [(272, 272)]
    assert (pet.settings.x, pet.settings.y) == (728, 410)
    assert pet.size == (272, 272)


async def test_zoom_ignores_transient_frames_during_native_alignment(monkeypatch):
    surface, _, _, _, _ = await client(monkeypatch)
    surface._window_number = None
    snapshots = [
        # A slow runner kept the decorated startup frame for over 0.24 seconds.
        *[replace(native(112, 84), height=160)] * 12,
        native(410, 245),
        native(652, 401),
        native(772, 478),
        native(811, 503),
        *[native(832, 516, number=1010)] * 3,
        *[native(832, 516, number=1011)] * 6,
    ]
    read = Mock(side_effect=snapshots)
    monkeypatch.setattr(_macos, "window_info", read)
    monkeypatch.setattr(_flet.asyncio, "sleep", AsyncMock())
    assert await surface.mac_corner() == (1024, 708)
    assert surface._window_number == 1011
    assert read.call_count == len(snapshots)


async def test_resting_startup_window_is_not_the_aligned_corner(monkeypatch):
    surface, _, _, _, _ = await client(monkeypatch)
    surface._window_number = None
    # The final size was already there, but alignment had not started yet.
    snapshots = [*[native(88, 27)] * 20, native(112, 51), *[native(816, 500)] * 6]
    monkeypatch.setattr(_macos, "window_info", Mock(side_effect=snapshots))
    monkeypatch.setattr(_flet.asyncio, "sleep", AsyncMock())
    assert await surface.mac_corner() == (1008, 692)


@pytest.mark.parametrize("top", [31, 300])
async def test_menu_bar_limits_a_window_growing_upward(monkeypatch, top):
    surface, win, _, _, _ = await client(monkeypatch)
    monkeypatch.setattr(_macos, "window_info", Mock(return_value=native(64, top)))
    monkeypatch.setattr(_flet.asyncio, "sleep", AsyncMock())
    change = surface.apply(replace(surface._options, y=-53))
    if top == 31:
        assert (await change).y == 31 and surface._options.y == 31 and win.top == 31
    else:
        # Any other position means that the move was ignored.
        with pytest.raises(RuntimeError, match="did not confirm move"):
            await change


def test_screen_of_uses_the_window_center(monkeypatch):
    screens = [(0, 0, 1440, 900), (-1920, -200, 0, 880)]
    monkeypatch.setattr(_macos, "_api", lambda: SimpleNamespace(screens=lambda: screens))
    assert _macos.screen_of(native(1300, 10)) == screens[0]
    assert _macos.screen_of(native(-150, -190)) == screens[1]
    assert _macos.screen_of(native(1400, 10)) is None


async def test_continuous_auto_motion_does_not_save_a_bad_anchor(monkeypatch):
    surface, _, _, _, _ = await client(monkeypatch)
    frames = [native(i, 50) for i in range(100)]
    monkeypatch.setattr(_macos, "window_info", Mock(side_effect=frames))
    monkeypatch.setattr(_flet.asyncio, "sleep", AsyncMock())
    with pytest.raises(RuntimeError, match="stable automatic corner"):
        await surface.mac_corner()
