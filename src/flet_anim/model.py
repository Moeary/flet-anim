"""Detached model metadata and reproducible preflight checks for local files."""

from __future__ import annotations

import asyncio
import math
import sys
from dataclasses import asdict, dataclass, field, replace
from functools import partial
from pathlib import Path
from typing import Any, Literal, Self

from .actions import ActionCatalog, ActionRef, _file_actions, _live_actions, _spine_actions
from .capabilities import BackendCheck, check_backend
from .catalog import ModelFile
from .core import Frame
from .core.model import ModelSession, ModelView
from .core.session import frame_size, validate_frame
from .inspection import inspect_model
from .live2d import Live2D
from .spine import Spine
from .spine.runtime import PINS
from .structure import Bone, Layer, ModelStructure, Parameter, Part

Atlas = str | Path | list[str | Path] | tuple[str | Path, ...] | None


def _stamp(path: Path) -> tuple[int, int] | None:
    try:
        st = path.stat()
        if path.is_file():
            return st.st_size, st.st_mtime_ns
    except (OSError, ValueError):
        pass
    return None


@dataclass(frozen=True, slots=True)
class ModelResource:
    """A file referenced by the entry point. Missing files are included."""

    role: str
    path: Path
    required: bool
    stamp: tuple[int, int] | None

    @property
    def exists(self) -> bool:
        return self.stamp is not None

    @property
    def changed(self) -> bool:
        """Compare size and nanosecond timestamp, including creation and deletion."""
        return _stamp(self.path) != self.stamp


@dataclass(frozen=True, slots=True)
class ModelIssue:
    severity: Literal["error", "warning"]
    code: str
    path: Path
    message: str


@dataclass(frozen=True, slots=True)
class ModelRenderCheck:
    """One optional test frame. Pixel bytes and SDK objects are never retained."""

    status: Literal["blocked", "rendered", "error"]
    message: str = ""
    bounds: tuple[int, int, int, int] | None = None


@dataclass(frozen=True, slots=True)
class ModelValidation:
    """File problems and optional static backend readiness are independent."""

    path: Path
    kind: str
    family: str | None
    resources: tuple[ModelResource, ...]
    issues: tuple[ModelIssue, ...]
    runtime: BackendCheck | None = None
    render: ModelRenderCheck | None = None

    @property
    def errors(self) -> tuple[ModelIssue, ...]:
        return tuple(i for i in self.issues if i.severity == "error")

    @property
    def warnings(self) -> tuple[ModelIssue, ...]:
        return tuple(i for i in self.issues if i.severity == "warning")

    @property
    def missing(self) -> tuple[Path, ...]:
        return tuple(dict.fromkeys(r.path for r in self.resources if not r.exists))

    @property
    def valid(self) -> bool:
        """The model passed the requested file checks, independent of the host."""
        return not self.errors

    @property
    def ok(self) -> bool:
        """File checks and any requested dependency check passed."""
        return (
            self.valid
            and (self.runtime is None or self.runtime.ready)
            and (self.render is None or self.render.status == "rendered")
        )

    def to_dict(self) -> dict[str, Any]:
        """Return plain JSON data, including the runtime's repair hint when requested."""
        return {
            "path": str(self.path),
            "kind": self.kind,
            "family": self.family,
            "ok": self.ok,
            "valid": self.valid,
            "resources": [
                {"role": r.role, "path": str(r.path), "required": r.required, "exists": r.exists}
                for r in self.resources
            ],
            "issues": [dict(asdict(i), path=str(i.path)) for i in self.issues],
            "runtime": asdict(self.runtime) if self.runtime else None,
            "render": asdict(self.render) if self.render else None,
        }


def _paths(atlas: Atlas) -> tuple[Path, ...]:
    if atlas is None:
        return ()
    entries = (atlas,) if isinstance(atlas, (str, Path)) else atlas
    return tuple(Path(a).expanduser().resolve() for a in entries)


def validate_model(
    src: str | Path | ModelFile,
    *,
    kind: str = "auto",
    atlas: Atlas = None,
    family: str | None = None,
    check_runtime: bool = False,
    check_images: bool = True,
) -> ModelValidation:
    """Collect file problems without executing model actions or loading a native SDK.

    This synchronous check reads local references, including relative paths outside
    the entry folder. Use trusted exports only. It cannot guarantee a renderable rig.
    """
    from ._assets import scan

    files = scan(src, kind, _paths(atlas), family, check_images)
    report = files.report
    if check_runtime and (
        report.kind == "live2d" or (report.kind == "spine" and report.family in PINS)
    ):
        report = replace(report, runtime=check_backend(report.kind, family=report.family))
    return report


async def _preview(actor: Spine | Live2D, delta: float, timeout: float) -> Frame:
    validate_frame(delta, ())
    async with actor.session(timeout=timeout) as session:
        frame = await session.frame(delta)
        for event, data in frame.events:
            if event == "error":
                raise RuntimeError(str(data))
        return frame


async def probe_model(
    src: str | Path | ModelFile,
    *,
    kind: str = "auto",
    atlas: Atlas = None,
    family: str | None = None,
    timeout: float = 30,
    check_images: bool = True,
) -> ModelValidation:
    """Preflight one trusted export and try rendering a 256×256 frame in a worker."""
    if type(timeout) not in (int, float) or not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("timeout must be finite and positive")
    paths = _paths(atlas)
    check = partial(
        validate_model,
        src,
        kind=kind,
        atlas=paths,
        family=family,
        check_runtime=True,
        check_images=check_images,
    )
    report = check() if sys.platform == "emscripten" else await asyncio.to_thread(check)
    if not report.ok:
        return replace(
            report, render=ModelRenderCheck("blocked", "Resolve file or runtime errors first")
        )
    try:
        actor: Live2D | Spine
        if report.kind == "live2d":
            actor = Live2D(report.path, width=256, height=256)
        else:
            actor = Spine(
                report.path, width=256, height=256, atlas=list(paths) or None, family=family
            )
        frame = await _preview(actor, 0.1, timeout)
        bounds = frame.image().getbbox()
    except (RuntimeError, ValueError, OSError) as exc:
        return replace(report, render=ModelRenderCheck("error", str(exc) or type(exc).__name__))
    if bounds is None:
        issue = ModelIssue(
            "warning", "empty_pose", report.path, "The test pose is transparent at 0.1 seconds"
        )
        report = replace(report, issues=(*report.issues, issue))
    return replace(report, render=ModelRenderCheck("rendered", bounds=bounds))


@dataclass(frozen=True, slots=True)
class Model:
    """Reusable snapshot of a Live2D settings file or Spine skeleton and its dependencies.

    Loading never starts a worker by default. For a binary rig, request
    `inspect=True` explicitly to populate native layer and bone data.
    """

    file: ModelFile
    atlas: tuple[Path, ...]
    family: str | None
    resources: tuple[ModelResource, ...]
    structure: ModelStructure | None
    motions: tuple[tuple[str, int], ...]
    expressions: tuple[str, ...]
    hit_areas: tuple[str, ...]
    _requested_family: str | None
    _actions: ActionCatalog | None = field(default=None, repr=False, compare=False)

    @classmethod
    def load(
        cls,
        src: str | Path | ModelFile,
        *,
        kind: str = "auto",
        atlas: Atlas = None,
        family: str | None = None,
        inspect: bool = False,
        core: str | Path | None = None,
        timeout: float = 30,
    ) -> Self:
        """Read a recognized entry even when some referenced resources are missing."""
        from ._assets import scan

        if core is not None and not inspect:
            raise ValueError("Use inspect=True to read with a trusted Cubism Core")
        paths = _paths(atlas)
        result = scan(src, kind, paths, family, False)
        report = result.report
        if result.file is None:
            if not report.path.is_file():
                raise FileNotFoundError(report.path)
            raise ValueError(report.errors[0].message)
        model = cls(
            result.file,
            paths,
            report.family,
            report.resources,
            result.structure,
            tuple(result.motions),
            tuple(result.expressions),
            tuple(result.hit_areas),
            family,
            _live_actions(result.motions, result.motion_labels)
            if result.file.kind == "live2d"
            else None,
        )
        if inspect:
            return replace(model, structure=model.inspect(core=core, timeout=timeout))
        return model

    @property
    def path(self) -> Path:
        return self.file.path

    @property
    def name(self) -> str:
        return self.file.name

    @property
    def kind(self) -> Literal["live2d", "spine"]:
        return self.file.kind

    @property
    def layers(self) -> tuple[Layer, ...]:
        return self.structure.layers if self.structure else ()

    @property
    def bones(self) -> tuple[Bone, ...]:
        return self.structure.bones if self.structure else ()

    @property
    def parameters(self) -> tuple[Parameter, ...]:
        return self.structure.parameters if self.structure else ()

    @property
    def parts(self) -> tuple[Part, ...]:
        return self.structure.parts if self.structure else ()

    @property
    def skins(self) -> tuple[str, ...]:
        return self.structure.skins if self.structure else ()

    @property
    def animations(self) -> tuple[str, ...]:
        return self.structure.animations if self.structure else ()

    @property
    def actions(self) -> ActionCatalog:
        """All declared motions. First access inspects a binary rig in an isolated worker."""
        return self._get_actions(30)

    def _get_actions(self, timeout: float) -> ActionCatalog:
        if self._actions is None:
            if self.kind == "live2d":
                table = _live_actions(self.motions)
            elif self.structure is not None:
                table = _spine_actions(self.structure.animations)
            else:
                table = _file_actions(
                    self.path, kind=self.kind, family=self._requested_family, timeout=timeout
                )
            object.__setattr__(self, "_actions", table)
            return table
        return self._actions

    @property
    def changed_files(self) -> tuple[Path, ...]:
        """Files in this snapshot which have changed on disk since loading."""
        return tuple(dict.fromkeys(r.path for r in self.resources if r.changed))

    def inspect(self, *, core: str | Path | None = None, timeout: float = 30) -> ModelStructure:
        """Read full structure from disk, using a worker for binary formats."""
        return inspect_model(
            self.path,
            kind=self.kind,
            atlas=list(self.atlas) or None,
            family=self._requested_family,
            core=core,
            timeout=timeout,
        )

    def validate(
        self, *, check_runtime: bool = False, check_images: bool = True
    ) -> ModelValidation:
        """Recheck current files, including any newly declared references."""
        return validate_model(
            self.file,
            atlas=self.atlas,
            family=self._requested_family,
            check_runtime=check_runtime,
            check_images=check_images,
        )

    def refresh(
        self, *, inspect: bool = False, core: str | Path | None = None, timeout: float = 30
    ) -> Self:
        """Return a fresh snapshot without modifying other users of this one."""
        return type(self).load(
            self.file,
            atlas=self.atlas,
            family=self._requested_family,
            inspect=inspect,
            core=core,
            timeout=timeout,
        )

    async def probe(self, *, timeout: float = 30, check_images: bool = True) -> ModelValidation:
        """Validate current files and test this specific model in a disposable session."""
        return await probe_model(
            self.file,
            atlas=self.atlas,
            family=self._requested_family,
            timeout=timeout,
            check_images=check_images,
        )

    async def preview(
        self,
        *,
        width: int = 256,
        height: int = 256,
        delta: float = 0.1,
        timeout: float = 30,
        **options: Any,
    ) -> Frame:
        """Render one detached pose for a thumbnail without a mounted Flet page."""
        frame_size(width, height)
        return await _preview(self.player(width=width, height=height, **options), delta, timeout)

    def player(self, *, action: ActionRef | None = None, **options: Any) -> Spine | Live2D:
        """Make an independent player and optionally select from this snapshot."""
        if action is not None:
            key = "animation" if self.kind == "spine" else "motion"
            if options.get(key) is not None:
                raise TypeError(f"Specify action or {key}, not both")
            options[key] = self.actions.resolve(action).motion
        # Share immutable inventories without launching a binary inspection
        # for a player that did not request one.
        options["_catalog"] = self.actions if self.structure is not None else self._actions
        if self.kind == "spine":
            options.setdefault("family", self._requested_family)
            options.setdefault("atlas", list(self.atlas) or None)
            return Spine(self.path, **options)
        return Live2D(self.path, **options)


def list_actions(
    src: str | Path | ModelFile | Model | ModelView | ModelSession,
    *,
    kind: str = "auto",
    family: str | None = None,
    timeout: float = 30,
) -> ActionCatalog:
    """List model actions without rendering a frame.

    JSON needs only Python. Spine binary inspection runs in a worker, with no
    atlas or OpenGL requirement. Use asyncio.to_thread for file I/O in a UI.
    """
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("timeout must be finite and positive")
    if isinstance(src, (Model, ModelView, ModelSession)):
        if kind != "auto" or family is not None:
            raise ValueError("kind and family apply to file inputs")
        return src._get_actions(timeout) if isinstance(src, Model) else src.actions
    if isinstance(src, ModelFile):
        if kind == "auto":
            kind = src.kind
        src = src.path
    return _file_actions(src, kind=kind, family=family, timeout=timeout)
