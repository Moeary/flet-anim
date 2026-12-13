"""Per-application ownership of desktop pets and portable layouts."""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine, Iterator, Mapping
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Self, TypeVar, overload

import flet as ft

from ..core.session import finish_cleanup
from ..core.view import AnimationView
from ..model import Model
from . import Closed, DesktopPet, _active, _desktop_page, summon
from ._profile import load_profile, pet_name, snapshot, write_profile
from ._window import Backend

_T = TypeVar("_T", bound=AnimationView)
_R = TypeVar("_R")
_Pet = DesktopPet[Any]


async def _group(action: str, pets: Mapping[str, _Pet]) -> None:
    """Attempt every requested operation and preserve each named failure."""
    if not pets:
        return
    results = await asyncio.gather(
        *(getattr(pet, action)() for pet in pets.values()), return_exceptions=True
    )
    errors = []
    for name, result in zip(pets, results, strict=True):
        if isinstance(result, BaseException):
            result.add_note(f"Desktop pet {name!r}, action {action}")
            errors.append(result)
    if errors:
        raise BaseExceptionGroup(f"Could not {action} all desktop pets", errors)


@dataclass(slots=True)
class _Removed:
    manager: PetManager
    name: str
    callback: Closed | None

    def __call__(self, pet: _Pet):
        owner = self.manager
        if pet not in owner._published:
            return None
        owner._published.remove(pet)
        if owner._pets.get(self.name) is pet:
            del owner._pets[self.name]
        handler = self.callback if self.callback is not None else owner._on_close
        return handler(pet) if handler else None


class PetManager(Mapping[str, DesktopPet[Any]]):
    """Named pets belonging to one page or standalone event loop.

    The manager is a read-only mapping of successfully opened pets. An explicit
    close_all() leaves it reusable. The async context manager closes it permanently.
    """

    def __init__(
        self,
        page: ft.Page | None = None,
        *,
        on_close: Closed | None = None,
        backend: Backend = "auto",
    ):
        self._page = _desktop_page(page)
        self._backend = backend
        self._on_close = on_close
        self._pets: dict[str, _Pet] = {}
        self._published: set[_Pet] = set()
        self._pending: dict[str | None, asyncio.Task[Any]] = {}
        self._drain: asyncio.Task[None] | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._closed = False

    def __getitem__(self, name: str) -> _Pet:
        return self._pets[name]

    def __iter__(self) -> Iterator[str]:
        return iter(tuple(self._pets))

    def __len__(self) -> int:
        return len(self._pets)

    @property
    def closed(self) -> bool:
        return self._closed

    @property
    def busy(self) -> bool:
        return bool(self._pending) or bool(self._drain and not self._drain.done())

    def _bind(self) -> None:
        loop = asyncio.get_running_loop()
        if self._loop is not None and self._loop is not loop:
            raise RuntimeError("Use PetManager from its owning event loop")
        self._loop = loop

    def _check(self, *, exclusive: bool = False) -> None:
        self._bind()
        if self.closed:
            raise RuntimeError("This PetManager is closed")
        if self._drain and not self._drain.done():
            raise RuntimeError("PetManager is closing its windows")
        if None in self._pending or (exclusive and self._pending):
            raise RuntimeError("Wait for pending desktop pets before changing the layout")

    async def _run(self, name: str | None, operation: Coroutine[Any, Any, _R]) -> _R:
        # Only the owned task can be cancelled by close_all. Never cancel a UI handler.
        task = asyncio.create_task(operation, name="flet-anim-pet-open")
        self._pending[name] = task
        try:
            return await task
        finally:
            if self._pending.get(name) is task:
                del self._pending[name]

    def _check_close(self) -> None:
        self._bind()
        # on_ready can run before the handle is published in the mapping.
        for pet in tuple(_active):
            handler = pet._on_close
            if (
                isinstance(handler, _Removed)
                and handler.manager is self
                and pet.player._render_task is asyncio.current_task()
            ):
                raise RuntimeError("Schedule close_all() outside the player's callback")

    @overload
    async def summon(self, name: str, source: _T, **options: Any) -> DesktopPet[_T]: ...

    @overload
    async def summon(
        self, name: str, source: str | Path | Model, **options: Any
    ) -> DesktopPet[AnimationView]: ...

    async def summon(
        self, name: str, source: AnimationView | str | Path | Model, **options: Any
    ) -> _Pet:
        """Open one unique name. Options follow summon(), with the page owned here."""
        self._check()
        name = pet_name(name)
        if name in self._pets or name in self._pending:
            raise ValueError(f"A pet named {name!r} already exists")
        if "page" in options:
            raise TypeError("Pass the owning page to PetManager")
        options.setdefault("backend", self._backend)
        options["on_close"] = _Removed(self, name, options.get("on_close"))

        async def create() -> _Pet:
            pet = await summon(source, page=self._page, **options)
            self._pets[name] = pet
            self._published.add(pet)
            return pet

        return await self._run(name, create())

    async def dismiss(self, name: str) -> None:
        """Close a running pet by name."""
        self._check()
        await self[name].close()

    async def hide_all(self) -> None:
        self._check(exclusive=True)
        await _group("hide", self._pets.copy())

    async def show_all(self) -> None:
        self._check(exclusive=True)
        await _group("show", self._pets.copy())

    def pause_all(self) -> None:
        self._check(exclusive=True)
        for pet in self._pets.values():
            pet.pause()

    def play_all(self) -> None:
        self._check(exclusive=True)
        for pet in self._pets.values():
            pet.play()

    async def save(self, path: str | Path) -> Path:
        """Save a declarative layout. Never serialize native libraries or callbacks."""
        self._check(exclusive=True)
        dest = Path(path).expanduser().absolute()
        data = snapshot(self._pets, dest)
        await finish_cleanup(asyncio.create_task(asyncio.to_thread(write_profile, dest, data)))
        return dest

    async def restore(
        self,
        path: str | Path,
        *,
        replace: bool = False,
        timeout: float = 30,
    ) -> tuple[str, ...]:
        """Load a trusted layout. A name collision requires explicit replacement.

        Existing pets are retained until every new window has rendered a frame.
        Names absent from the file remain untouched. Backend selection stays local.
        """
        self._check(exclusive=True)
        return await self._run(
            None, self._restore(Path(path).expanduser().absolute(), replace, timeout)
        )

    async def _restore(self, path: Path, replace: bool, timeout: float) -> tuple[str, ...]:
        plans = await asyncio.to_thread(load_profile, path)
        collisions = self._pets.keys() & plans.keys()
        if collisions and not replace:
            raise ValueError(f"Pet names already in use: {', '.join(sorted(collisions))}")
        staged: dict[str, _Pet] = {}
        try:
            for name, (actor, settings) in plans.items():
                options = asdict(settings)
                options["visible"] = False
                staged[name] = await summon(
                    actor,
                    page=self._page,
                    backend=self._backend,
                    on_close=_Removed(self, name, None),
                    timeout=timeout,
                    **options,
                )
            for name, pet in staged.items():
                if plans[name][1].visible:
                    await pet.show()
            if any(pet._closing.is_set() for pet in staged.values()):
                raise RuntimeError("A desktop pet closed during restore")
        except BaseException as exc:
            try:
                await finish_cleanup(asyncio.create_task(_group("close", staged)))
            except ExceptionGroup as cleanup:
                exc.add_note(f"Restore cleanup: {cleanup.exceptions!r}")
            raise
        previous = {name: self._pets[name] for name in staged if name in self._pets}
        self._pets.update(staged)
        self._published.update(staged.values())
        if previous:
            await finish_cleanup(asyncio.create_task(_group("close", previous)))
        return tuple(staged)

    async def _release(self) -> None:
        pending = list(self._pending.values())
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
        await _group("close", self._pets.copy())

    async def close_all(self) -> None:
        """Cancel pending opens, then wait for all releases, even on cancellation."""
        self._check_close()
        if not self._drain or self._drain.done():
            self._drain = asyncio.create_task(self._release(), name="flet-anim-pets-close")
        await finish_cleanup(self._drain)

    async def close(self) -> None:
        """End this manager's lifetime, rejecting any subsequent summons."""
        self._check_close()
        self._closed = True
        try:
            await self.close_all()
        finally:
            self._page = None
            self._on_close = None

    async def __aenter__(self) -> Self:
        self._check()
        return self

    async def __aexit__(self, exc_type: Any, exc: BaseException | None, tb: Any) -> None:
        try:
            await self.close()
        except ExceptionGroup as cleanup:
            if exc is None:
                raise
            exc.add_note(f"PetManager cleanup: {cleanup.exceptions!r}")
