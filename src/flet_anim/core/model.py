"""Model-specific controls and queries shared by Live2D and Spine."""

import asyncio
import json
import math
from copy import deepcopy
from typing import Any, Self

from ..actions import Action, ActionCatalog, ActionRef, _file_actions, _runtime_actions
from ..behavior import ModelBehavior
from ..structure import Bone, Layer, LayerMesh, LocalPose, ModelPose, ModelStructure, Part, Shape
from .session import Command, Frame, RenderError, RenderSession
from .view import AnimationView


class ModelSession(RenderSession):
    """A native session whose inventory and geometry can be queried in place."""

    def __init__(self, module, options, width, height, *, timeout=30):
        super().__init__(module, options, width, height, timeout=timeout)
        self._structure: ModelStructure | None = None
        self._actions: ActionCatalog | None = None
        self._drawn = False
        self._query_task: asyncio.Task[dict[str, Any]] | None = None

    async def __aenter__(self) -> Self:
        await super().__aenter__()
        try:
            if data := self.info.get("structure"):
                self._structure = ModelStructure.from_dict(data)
            return self
        except BaseException:
            await self.close()
            raise

    @property
    def actions(self) -> ActionCatalog:
        """Action table for this open session, including native durations when available."""
        if not self.info:
            raise RenderError("Open the model session first")
        if self._actions is None:
            self._actions = _runtime_actions(self.info)
        return self._actions

    @property
    def structure(self) -> ModelStructure:
        if self._structure is None:
            raise RenderError(self.info.get("inspection_error", "Open the model session first"))
        return self._structure

    async def frame(self, delta: float = 0, *commands: Command) -> Frame:
        result = await super().frame(delta, *commands)
        self._drawn = True
        return result

    async def _query(self, kind: str, **parameters: Any) -> dict[str, Any]:
        if not self._drawn:
            raise RenderError("Render a frame before querying its geometry")
        payload = json.dumps({"query": kind, **parameters}, allow_nan=False).encode()
        # Once the request is sent, its reply belongs to this transaction.
        # A cancelled inspector must never leave it for the next frame or
        # shut down playback. Queued callers may still cancel before sending.
        await self._lock.acquire()
        if self._closing is not None:
            self._lock.release()
            raise RenderError("No open renderer")
        task = asyncio.create_task(self._read_query(payload))
        self._query_task = task
        task.add_done_callback(self._query_finished)
        response = await asyncio.shield(task)
        if "invalid" in response:
            raise ValueError(response["invalid"])
        return response["value"]

    async def _read_query(self, payload: bytes) -> dict[str, Any]:
        try:
            return await self._request(payload)
        except BaseException:
            await self.close()
            raise

    def _query_finished(self, task: asyncio.Task[dict[str, Any]]) -> None:
        self._query_task = None
        self._lock.release()
        if not task.cancelled():
            task.exception()  # The waiting caller may already have gone away.

    async def get_pose(self) -> ModelPose:
        """Read the most recently rendered pose without applying an update."""
        return ModelPose.from_dict(await self._query("pose"))

    async def get_mesh(self, layer: str) -> LayerMesh:
        """Read one layer's current projected vertices and triangles."""
        if not isinstance(layer, str) or not layer:
            raise ValueError("Provide a non-empty layer ID")
        return LayerMesh.from_dict(await self._query("mesh", layer=layer))

    async def get_local_pose(self, *, deform: bool = False) -> LocalPose:
        """Inspect the latest Spine animation inputs without advancing the skeleton."""
        if not self.info.get("local_pose"):
            raise ValueError("Local pose inspection needs a recent Spine runtime")
        return LocalPose.from_dict(await self._query("local_pose", deform=bool(deform)))

    async def get_shapes(self) -> tuple[Shape, ...]:
        """Read Spine bounding boxes and points for the most recent pose."""
        if not self.info.get("controls"):
            raise ValueError("Shapes need a current Spine runtime")
        rows: Any = await self._query("shapes")
        return tuple(
            Shape(**dict(row, points=tuple((x, y) for x, y in row["points"]))) for row in rows
        )

    async def get_parameters(self) -> dict[str, float]:
        """Read current Live2D parameter values, after motion, physics and overrides."""
        return await self._query("parameters")

    async def hit_test(self, x: float, y: float) -> dict[str, Any]:
        """Query a rendered pixel without advancing playback or emitting an on_hit event."""
        if not all(isinstance(v, (int, float)) and math.isfinite(v) for v in (x, y)) or not (
            0 <= x < self.width and 0 <= y < self.height
        ):
            raise ValueError("Expected coordinates inside the rendered frame")
        return await self._query("hit", x=x, y=y)


class ModelView(AnimationView):
    """Read-only inventory and selection helpers on a mounted model."""

    def __init__(
        self,
        module,
        src,
        *,
        action: ActionRef | None = None,
        behavior: dict[str, Any] | None = None,
        _catalog: ActionCatalog | None = None,
        **options,
    ):
        self._behavior: ModelBehavior | None = None
        self._action_cache: tuple[int, bool, ActionCatalog] | None = None
        super().__init__(module, src, **options)
        # The model snapshot may already hold a native inventory. Keep it
        # local to this generation, replacing it with runtime data at mount.
        if _catalog is not None:
            if _catalog.kind != module.split(".")[1]:
                raise ValueError("Action table belongs to a different backend")
            self._action_cache = (self._generation, False, _catalog)
        if action is not None:
            key = "animation" if "animation" in self._options else "motion"
            if self._options.get(key) is not None:
                raise TypeError(f"Specify action or {key}, not both")
            self._options[key] = self.actions.resolve(action).motion
        if behavior is not None:
            self.behavior.configure(behavior)

    @property
    def actions(self) -> ActionCatalog:
        """Use the mounted inventory, or enumerate the file before the first mount."""
        if self.mounted and not self._info:
            raise RenderError("Wait for on_ready before accessing the loaded actions")
        if self._action_cache is None or self._action_cache[:2] != (
            self._generation,
            bool(self._info),
        ):
            if self._info:
                table = _runtime_actions(self._info)
            else:
                table = self._file_actions()
            self._action_cache = (self._generation, bool(self._info), table)
        return self._action_cache[2]

    def _file_actions(self, **extra: Any) -> ActionCatalog:
        kind, family = self._module.split(".")[1], self._options.get("family")
        return _file_actions(self.src, kind=kind, family=family, **extra)

    def play_action(self, action: ActionRef, *, loop: bool = True, once: bool = False) -> Action:
        """Select by index, key, native value or Action. Once returns to the prior loop."""
        item = self.actions.resolve(action)
        if type(once) is not bool or type(loop) is not bool:
            raise TypeError("once and loop must be booleans")
        if once:
            self.behavior._once(item.motion)
        else:
            self._send(*item.command(loop=loop))
            self.resume()
        return item

    @property
    def behavior(self) -> ModelBehavior:
        """Per-instance tap and idle rules, advanced only by visible playback."""
        if self._behavior is None:
            self._behavior = ModelBehavior(self)
        return self._behavior

    def on_tap(
        self,
        target: str,
        *,
        motion: ActionRef | None = None,
        expression: str | None = None,
        duration: float | None = None,
        cooldown: float = 0.25,
        priority: int = 0,
    ) -> Self:
        self.behavior.on_tap(
            target,
            motion=motion,
            expression=expression,
            duration=duration,
            cooldown=cooldown,
            priority=priority,
        )
        return self

    def _start(self):
        if self._behavior is not None:
            self._behavior._start()
        super()._start()

    def _check_info(self) -> None:
        super()._check_info()
        if self._behavior is not None:
            self._behavior._check_targets()

    def _advance_behavior(self, delta: float, frame: Frame, commands: list) -> None:
        if self._behavior is not None and not self.paused:
            self._behavior._advance(
                delta,
                busy=bool(commands)
                or any(kind not in ("animation_event", "speech_end") for kind, _ in frame.events),
            )

    async def _dispatch(self, kind, data):
        if kind == "hit" and self._behavior is not None and self._tap_rules:
            try:
                self._behavior.react(data)
            except ValueError as exc:
                await self._report(str(exc))
        await super()._dispatch(kind, data)

    def session(self, *, timeout: float = 30, size: tuple[int, int] | None = None) -> ModelSession:
        return ModelSession(self._module, self._options, *self._session_size(size), timeout=timeout)

    def _clone_options(self) -> dict[str, Any]:
        return dict(
            deepcopy(self._options),
            width=self.width,
            height=self.height,
            pixel_ratio=self._pixel_ratio,
            fps=self.fps,
            speed=self.speed,
            mouse_tracking=self._tracking,
            autoplay=not self.paused,
            behavior=self._behavior.to_dict() if self._behavior is not None else None,
        )

    def _current_model(self) -> ModelSession:
        if not isinstance(self._active_session, ModelSession) or not self.frames_rendered:
            raise RenderError("Wait for on_ready, or use inspect_model(path) before mounting")
        return self._active_session

    @property
    def structure(self) -> ModelStructure:
        """The current generation's immutable setup data, available from on_ready."""
        return self._current_model().structure

    def inspect(self) -> ModelStructure:
        """Reuse the mounted inventory, or synchronously inspect an unmounted source.

        For repeated offline queries keep the returned ModelStructure. Calling
        this before mounting never creates an OpenGL context.
        """
        if self.mounted or self._active_session is not None:
            return self.structure
        from ..inspection import inspect_model

        return inspect_model(
            self.src,
            kind=self._module.split(".")[1],
            atlas=self._options.get("atlas"),
            family=self._options.get("family"),
            core=self._options.get("core"),
        )

    def list_layers(
        self,
        query: str = "",
        *,
        bone: str | None = None,
        part: str | None = None,
        recursive: bool = True,
        top_first: bool = False,
    ) -> tuple[Layer, ...]:
        return self.inspect().list_layers(
            query, bone=bone, part=part, recursive=recursive, top_first=top_first
        )

    def list_bones(self, query: str = "", *, root: str | None = None) -> tuple[Bone, ...]:
        return self.inspect().list_bones(query, root=root)

    def list_parts(self, query: str = "") -> tuple[Part, ...]:
        return self.inspect().list_parts(query)

    def highlight_layer(self, identifier: str | None) -> None:
        """Toggle an inspection wireframe on this view. None clears the highlight."""
        if identifier is not None and (not isinstance(identifier, str) or not identifier):
            raise ValueError("Provide a non-empty layer ID or None")
        self._send("highlight", identifier, key="highlight")

    async def hit_test(self, x: float, y: float) -> dict[str, Any]:
        """Inspect this player's latest pose in framebuffer pixels, origin at top left."""
        return await self._current_model().hit_test(x, y)

    async def get_pose(self) -> ModelPose:
        return await self._current_model().get_pose()

    async def get_mesh(self, layer: str) -> LayerMesh:
        return await self._current_model().get_mesh(layer)
