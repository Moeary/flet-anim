"""Flet picker for packaged samples and discovered Live2D and Spine models."""

import asyncio
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from types import MappingProxyType
from typing import Any

import flet as ft

from .catalog import ModelFile, find_models
from .core._standalone import Standalone
from .model import ModelValidation, validate_model


class ModelBrowser(Standalone, ft.Dropdown):
    """An ordinary Flet dropdown whose value is a unique human-readable title.

    Supply optional named samples and await scan(folder) for local models. Use
    selected_path in on_select. Scans do not open a file dialog or start a renderer.
    """

    def __init__(self, samples: Mapping[str, str | Path] | None = None, **kwargs: Any):
        self._samples = {k: Path(v).expanduser().resolve() for k, v in (samples or {}).items()}
        self._paths: dict[str, Path] = {}
        self._entries: dict[str, ModelFile] = {}
        self._generation = 0
        self._attached = False
        kwargs.setdefault("hint_text", "Select a model")
        kwargs.setdefault("dense", True)
        super().__init__(**kwargs)
        self.set_models(())

    @property
    def paths(self) -> Mapping[str, Path]:
        return MappingProxyType(self._paths)

    @property
    def selected_path(self) -> Path | None:
        return self._paths.get(self.value) if self.value is not None else None

    @property
    def selected_model(self) -> ModelFile | None:
        """The discovered entry. Preset paths may refer to any supported animation."""
        return self._entries.get(self.value) if self.value is not None else None

    def did_mount(self) -> None:
        super().did_mount()
        self._attached = True

    def will_unmount(self) -> None:
        self._generation += 1
        self._attached = False
        super().will_unmount()

    def set_models(self, models: Sequence[ModelFile]) -> None:
        """Replace discovered entries while retaining samples and any matching selection."""
        self._generation += 1
        previous = self.selected_path
        paths = self._samples.copy()
        entries: dict[str, ModelFile] = {}
        known = set(paths.values())
        for model in models:
            if model.path in known:
                continue
            title = f"{model.name} · {'Spine' if model.kind == 'spine' else 'Live2D'}"
            key = title
            index = 1
            while key in paths:
                index += 1
                key = f"{title} ({index})"
            paths[key] = model.path
            entries[key] = model
            known.add(model.path)
        self._paths = paths
        self._entries = entries
        self.options = [ft.DropdownOption(key=k, text=k) for k in paths]
        self.disabled = not paths
        self.select_path(previous)

    def select_path(self, path: str | Path | None) -> None:
        """Select a listed path silently. An unlisted file clears the selection."""
        current = Path(path).expanduser().resolve() if path is not None else None
        self.value = next((k for k, p in self._paths.items() if p == current), None)
        if self._attached:
            self.update()

    async def scan(self, folder: str | Path, *, recursive: bool = True) -> tuple[ModelFile, ...]:
        """Only the most recent scan may update this picker. A superseded scan returns ()."""
        self._generation += 1
        generation = self._generation
        result = (
            find_models(folder, recursive=recursive)
            if sys.platform == "emscripten"
            else await asyncio.to_thread(find_models, folder, recursive=recursive)
        )
        if generation != self._generation:
            return ()
        self.set_models(result)
        return result

    async def validate_selected(
        self, *, check_runtime: bool = False, check_images: bool = True
    ) -> ModelValidation:
        path = self.selected_path
        if path is None:
            raise ValueError("Select a model to check")
        if sys.platform == "emscripten":
            return validate_model(path, check_runtime=check_runtime, check_images=check_images)
        return await asyncio.to_thread(
            validate_model, path, check_runtime=check_runtime, check_images=check_images
        )
