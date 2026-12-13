"""Model-specific controls and queries shared by Live2D and Spine."""

import asyncio
import json
import math
from copy import deepcopy
from typing import Any, Self

from ..structure import Bone, Layer, LayerMesh, ModelPose, ModelStructure, Part
from .session import Command, Frame, RenderError, RenderSession
from .view import AnimationView


class ModelSession(RenderSession):
    """A native session whose inventory and geometry can be queried in place."""

    def __init__(self, module, options, width, height, *, timeout=30):
        super().__init__(module, options, width, height, timeout=timeout)
        self._structure: ModelStructure | None = None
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

    async def hit_test(self, x: float, y: float) -> dict[str, Any]:
        """Query a rendered pixel without advancing playback or emitting an on_hit event."""
        if not all(isinstance(v, (int, float)) and math.isfinite(v) for v in (x, y)) or not (
            0 <= x < self.width and 0 <= y < self.height
        ):
            raise ValueError("Expected coordinates inside the rendered frame")
        return await self._query("hit", x=x, y=y)


class ModelView(AnimationView):
    """Read-only inventory and selection helpers on a mounted model."""

    def session(self, *, timeout: float = 30) -> ModelSession:
        return ModelSession(self._module, self._options, *self._size, timeout=timeout)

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
