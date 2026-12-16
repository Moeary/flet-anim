"""Controls that manage their own content, also inside Flet components."""

import itertools
from dataclasses import fields, is_dataclass
from typing import Any

import flet as ft

_serial = itertools.count(1)


def fresh_key(prefix: str) -> str:
    """A key that no other control has, so the client never reuses a widget for it."""
    return f"flet-anim-{prefix}-{next(_serial)}"


def _thaw(control: Any) -> None:
    """Allow changes to a control and everything below it."""
    waiting = [control]
    while waiting:
        item = waiting.pop()
        if isinstance(item, (list, tuple)):
            waiting.extend(item)
        elif is_dataclass(item) and not isinstance(item, (type, ft.Page)):
            vars(item).pop("_frozen", None)
            waiting.extend(
                getattr(item, f.name, None)
                for f in fields(item)
                if not f.name.startswith("_") and f.name not in ("data", "parent", "page")
            )


class Standalone(ft.Control):
    """Flet components freeze what they return and compare it with the next render.

    These controls update themselves and own resources such as a renderer. They stay
    changeable, and one that a render creates anew replaces its predecessor instead
    of silently taking over its identity.
    """

    @property
    def _frozen(self) -> Any:
        raise AttributeError("_frozen")

    @_frozen.setter
    def _frozen(self, value: Any) -> None:
        pass

    @_frozen.deleter
    def _frozen(self) -> None:
        pass

    def _own(self) -> None:
        _thaw(self)

    def init(self) -> None:
        super().init()
        if self.key is None:
            # Different keys make Flet unmount the old control and mount the new one.
            self.key = fresh_key(type(self).__name__)

    def did_mount(self) -> None:
        self._own()
        super().did_mount()

    def _migrate_state(self, other: Any) -> None:
        """The application gave both the same key. Flet calls neither mount hook."""
        super()._migrate_state(other)
        if isinstance(other, Standalone) and other is not self:
            page = other.page

            async def hand_over() -> None:
                other.will_unmount()
                self.did_mount()

            page.run_task(hand_over)
