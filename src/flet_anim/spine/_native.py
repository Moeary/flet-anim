"""ctypes binding for the versioned local bridge. No Python ABI in the DLL."""

import ctypes as c
from pathlib import Path

from .runtime import ABI, LIBRARY, runtime_dir
from .source import Source

P, S, Int, F = c.c_void_p, c.c_char_p, c.c_int, c.c_float


class Batch(c.Structure):
    _fields_ = [("page", Int), ("blend", Int), ("first", Int), ("count", Int)]


class Geometry(c.Structure):
    _fields_ = [
        ("vertices", P),
        ("batches", c.POINTER(Batch)),
        ("vertex_count", Int),
        ("batch_count", Int),
    ]


def bind(path: Path, family: str):
    if not path.is_file():
        raise FileNotFoundError(
            f"Spine {family} runtime missing at {path}. Run python -m flet_anim build-spine {family}"
        )
    lib = c.CDLL(str(path))
    lib.fs_version.argtypes = []
    lib.fs_version.restype = Int
    if lib.fs_version() != ABI * 100 + int(family.replace(".", "")):
        raise RuntimeError(
            f"Spine ABI mismatch. Rebuild with python -m flet_anim build-spine {family}"
        )
    signatures = {
        "version": (Int,),
        "create": (P,),
        "destroy": (None, P),
        "error": (S, P),
        "load": (Int, P, S, Int, Int, S, Int),
        "frame": (Int, P, F, c.POINTER(Geometry)),
        "slots": (Int, P),
        "slot": (S, P, Int),
        "slot_visible": (Int, P, S, Int),
        "hit": (S, P, F, F),
        "pages": (Int, P),
        "page": (S, P, Int),
        "pma": (Int, P, Int),
        "skins": (Int, P),
        "skin": (S, P, Int),
        "set_skin": (Int, P, S),
        "animations": (Int, P),
        "animation": (S, P, Int),
        "duration": (F, P, Int),
        "play": (Int, P, S, Int),
        "mix": (Int, P, S, Int, Int, F, F),
        "clear_overlay": (Int, P, Int, F),
        "seek": (Int, P, F),
    }
    for name, (restype, *types) in signatures.items():
        function = getattr(lib, "fs_" + name)
        function.restype = restype
        function.argtypes = types
    return lib


class Skeleton:
    def __init__(self, source: Source):
        self.lib = lib = bind(runtime_dir(source.version) / LIBRARY, source.version)
        self.handle = h = lib.fs_create()
        if not h:
            raise MemoryError("Could not allocate Spine skeleton")
        try:
            self._check(
                lib.fs_load(
                    h,
                    source.skeleton,
                    len(source.skeleton),
                    source.binary,
                    source.atlas,
                    len(source.atlas),
                )
            )
            self.pages = [
                (source.page(i, lib.fs_page(h, i).decode()), bool(lib.fs_pma(h, i)))
                for i in range(lib.fs_pages(h))
            ]
            self.slots = [lib.fs_slot(h, i).decode() for i in range(lib.fs_slots(h))]
            self.skins = [lib.fs_skin(h, i).decode() for i in range(lib.fs_skins(h))]
            self.animations = {
                lib.fs_animation(h, i).decode(): lib.fs_duration(h, i)
                for i in range(lib.fs_animations(h))
            }
        except BaseException:
            self.close()
            raise

    def _check(self, success):
        if not success:
            raise RuntimeError(
                self.lib.fs_error(self.handle).decode(errors="replace") or "Spine runtime error"
            )

    def play(self, name, loop):
        if name not in self.animations:
            raise ValueError(f"Unknown animation: {name}")
        self._check(self.lib.fs_play(self.handle, name.encode(), loop))

    def mix(self, name, loop, track, mix, alpha):
        if name not in self.animations:
            raise ValueError(f"Unknown animation: {name}")
        self._check(self.lib.fs_mix(self.handle, name.encode(), loop, track, mix, alpha))

    def clear_overlay(self, track, mix):
        self._check(self.lib.fs_clear_overlay(self.handle, track, mix))

    def skin(self, name):
        if name not in self.skins:
            raise ValueError(f"Unknown skin: {name}")
        self._check(self.lib.fs_set_skin(self.handle, name.encode()))

    def hit(self, x, y):
        return self.lib.fs_hit(self.handle, x, y).decode() or None

    def slot_visible(self, name, visible):
        if name not in self.slots:
            raise ValueError(f"Unknown slot: {name}")
        self._check(self.lib.fs_slot_visible(self.handle, name.encode(), visible))

    def seek(self, seconds):
        self._check(self.lib.fs_seek(self.handle, seconds))

    def frame(self, delta):
        """Returned pointers are only valid until the next frame or close."""
        frame = Geometry()
        self._check(self.lib.fs_frame(self.handle, delta, c.byref(frame)))
        return frame

    def close(self):
        if self.handle:
            self.lib.fs_destroy(self.handle)
            self.handle = None
