"""Wallpaper layer contracts independent of the CI runner's window manager."""

from types import SimpleNamespace

import pytest

from flet_anim.pet import _macos
from flet_anim.pet._explorer import DesktopHost, desktop_host
from flet_anim.pet._window import beside


class Explorer:
    """A small ordered Win32 window tree with a deliberately separate foreign process."""

    names = {1: "Progman", 2: "WorkerW", 3: "SHELLDLL_DefView", 4: "WorkerW", 5: "FletAnim"}

    def __init__(self, tree):
        self.tree = tree
        self.foreign = set()
        self.hidden = set()
        self.requests = []
        self.create_worker = False

    def shell(self):
        return 1

    def process(self, handle, out):
        out._obj.value = 900 if handle in self.foreign else 102

    def find_ex(self, parent, after, name, title):
        children = self.tree.get(parent, [])
        start = children.index(after) + 1 if after else 0
        return next((i for i in children[start:] if self.names[i] == name), None)

    def parent(self, handle):
        return next((p for p, children in self.tree.items() if handle in children), None)

    def get_window(self, handle, command):
        assert command == 2
        peers = self.tree[self.parent(handle)]
        index = peers.index(handle) + 1
        return peers[index] if index < len(peers) else None

    def is_visible(self, handle):
        return handle not in self.hidden

    def is_window(self, handle):
        return any(handle in children for children in self.tree.values())

    def send_timeout(self, parent, message, wp, lp, flags, timeout, result):
        self.requests.append((parent, message, wp, lp, flags, timeout))
        if self.create_worker:
            self.tree[None].append(4)

    def screen_to_client(self, handle, out):
        assert handle == 4
        out._obj.x += 1600
        out._obj.y -= 40
        return True

    def check(self, value):
        assert value


def test_raised_desktop_requires_order_below_icons_above_background():
    api = Explorer({None: [1], 1: [3, 4]})
    host = desktop_host(api)
    assert host == DesktopHost(1, 3, 3, 4)
    assert not api.requests
    api.tree[1] = [3, 5, 4]
    host.verify(api, 5)
    for invalid in ([5, 3, 4], [3, 4, 5]):
        api.tree[1] = invalid
        with pytest.raises(RuntimeError, match="between"):
            host.verify(api, 5)


@pytest.mark.parametrize("owner", [1, 2])
def test_legacy_worker_uses_desktop_coordinates(owner):
    api = Explorer({None: [1, 2, 4] if owner == 2 else [1, 4], owner: [3], 4: [5]})
    host = desktop_host(api)
    assert host == DesktopHost(4, 0, 3, 4)
    assert host.origin(api, 5, -1400, 195) == (200, 155)
    host.verify(api, 5)
    api.tree[4].clear()
    with pytest.raises(RuntimeError, match="lost"):
        host.origin(api, 5, 0, 0)
    with pytest.raises(RuntimeError, match="closed"):
        host.verify(api, 5)


def test_shell_request_is_bounded_and_discovers_new_worker():
    api = Explorer({None: [1, 2], 2: [3]})
    api.create_worker = True
    assert desktop_host(api) == DesktopHost(4, 0, 3, 4)
    assert api.requests == [(1, 0x052C, 0x0D, 1, 2, 1000)]


@pytest.mark.parametrize("fault", ["hidden", "foreign", "foreign_icons", "no_shell", "no_icons"])
def test_unknown_desktop_never_falls_back_to_foreground(fault):
    api = Explorer({None: [1, 2, 4], 2: [3]})
    if fault == "hidden":
        api.hidden.add(4)
    elif fault == "foreign":
        api.foreign.add(4)
    elif fault == "foreign_icons":
        api.foreign.add(3)
    elif fault == "no_shell":
        api.shell = lambda: None
    else:
        api.tree[2] = []
    with pytest.raises(RuntimeError, match="Explorer"):
        desktop_host(api)
    assert len(api.requests) == (0 if fault == "no_shell" else 1)


def test_mac_layer_values_come_from_windowserver(monkeypatch):
    levels = {2: -800, 18: -797, 4: 0, 5: 2}
    monkeypatch.setattr(_macos, "_api", lambda: SimpleNamespace(level=levels.get))
    assert _macos.wallpaper_levels() == (-799, 0, 2)
    levels[18] = -799
    with pytest.raises(RuntimeError, match="between"):
        _macos.wallpaper_levels()


def test_companions_wrap_and_respect_monitor_offsets():
    work = (-640, 30, 0, 600)
    right = (-300, 300, -20, 580)
    left = (-580, 300, -300, 580)
    assert beside(work, [right], (280, 280)) == (-580, 300)
    assert beside(work, [right, left], (200, 200)) == (-500, 100)
    assert beside(work, [right, left], (800, 640)) == (-640, 30)
