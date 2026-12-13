"""Optional X11 shape masks for our own Flet client. No global Xlib handlers."""

from __future__ import annotations

import ctypes as c
import struct

from PIL import Image

from ..core.session import Frame
from ._window import PetMode, PetSettings, Point

_P, _ID, _U16, _S16, _U8 = c.c_void_p, c.c_uint32, c.c_uint16, c.c_int16, c.c_uint8


class _Iterator(c.Structure):
    _fields_ = [("data", _P), ("rem", c.c_int), ("offset", c.c_int)]


def mask_bytes(
    frame: Frame, size: Point, mirror: bool, threshold: int, pad: int, reverse: bool
) -> bytes:
    """A one-bit shape, fitted like BoxFit.CONTAIN and padded per X11 scanline."""
    width, height = size
    s = min(width / frame.width, height / frame.height)
    dims = max(1, round(frame.width * s)), max(1, round(frame.height * s))
    alpha = Image.frombytes("L", (frame.width, frame.height), frame.pixels[3::4])
    if dims != alpha.size:
        alpha = alpha.resize(dims, Image.Resampling.BILINEAR)
    if mirror:
        alpha = alpha.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    bits = alpha.point([0] * threshold + [255] * (256 - threshold), mode="1")
    target = Image.new("1", ((width + pad - 1) // pad * pad, height))
    target.paste(bits, ((width - dims[0]) // 2, (height - dims[1]) // 2))
    return target.tobytes("raw", "1;R" if reverse else "1")


class Shape:
    """A private XCB connection owned by one additional window."""

    def __init__(self):
        self.x = c.CDLL("libxcb.so.1")
        self.ext = c.CDLL("libxcb-shape.so.0")
        self.free = c.CDLL(None).free
        self.free.argtypes = [_P]
        self.free.restype = None
        self.conn = None
        self.window = 0
        self.pixmap = self.gc = 0
        self.size = (0, 0)
        self._bind()

    def _bind(self):
        def fn(name, ret, *args):
            lib = self.ext if name.startswith("shape_") else self.x
            f = getattr(lib, "xcb_" + name)
            f.argtypes = list(args)
            f.restype = ret

        fn("connect", _P, c.c_char_p, c.POINTER(c.c_int))
        fn("disconnect", None, _P)
        fn("connection_has_error", c.c_int, _P)
        fn("get_setup", _P, _P)
        fn("setup_roots_iterator", _Iterator, _P)
        fn("screen_next", None, c.POINTER(_Iterator))
        fn("generate_id", _ID, _P)
        fn("flush", c.c_int, _P)
        for name, params in (
            ("intern_atom", (_U8, _U16, c.c_char_p)),
            ("get_selection_owner", (_ID,)),
            ("query_tree", (_ID,)),
            ("get_property", (_U8, _ID, _ID, _ID, _ID, _ID)),
            ("get_geometry", (_ID,)),
            ("shape_query_version", ()),
        ):
            fn(name, _ID, _P, *params)
            fn(name + "_reply", _P, _P, _ID, _P)
        fn("create_pixmap", _ID, _P, _U8, _ID, _ID, _U16, _U16)
        fn("create_gc", _ID, _P, _ID, _ID, _ID, _P)
        fn("free_gc", _ID, _P, _ID)
        fn("free_pixmap", _ID, _P, _ID)
        fn("put_image", _ID, _P, _U8, _ID, _ID, _U16, _U16, _S16, _S16, _U8, _U8, _ID, _P)
        fn("shape_mask", _ID, _P, _U8, _U8, _ID, _S16, _S16, _ID)
        fn("shape_rectangles", _ID, _P, _U8, _U8, _U8, _ID, _S16, _S16, _ID, _P)

    def _request(self, name, *args):
        lib = self.ext if name.startswith("shape_") else self.x
        seq = getattr(lib, "xcb_" + name)(self.conn, *args)
        ptr = getattr(lib, "xcb_" + name + "_reply")(self.conn, seq, None)
        if not ptr:
            return b""
        try:
            length = struct.unpack_from("=I", c.string_at(ptr, 8), 4)[0]
            if length > 1_000_000:
                return b""
            return c.string_at(ptr, 32 + length * 4)
        finally:
            self.free(ptr)

    def _atom(self, name: bytes) -> int:
        return struct.unpack_from("=I", self._request("intern_atom", 0, len(name), name), 8)[0]

    def _property(self, window: int, key: int, count: int = 256) -> bytes:
        data = self._request("get_property", 0, window, key, 0, 0, count)
        if not data:
            return b""
        length = struct.unpack_from("=I", data, 16)[0] * (data[1] // 8)
        return data[32 : 32 + length]

    def attach(self, pid: int, title: str) -> bool:
        screen = c.c_int()
        self.conn = self.x.xcb_connect(None, c.byref(screen))
        if not self.conn or self.x.xcb_connection_has_error(self.conn):
            return False
        setup = self.x.xcb_get_setup(self.conn)
        header = c.string_at(setup, 40)
        self.reverse = header[31] == 0
        self.pad = header[33]
        if self.pad not in (8, 16, 32):
            return False
        roots = self.x.xcb_setup_roots_iterator(setup)
        for _ in range(screen.value):
            self.x.xcb_screen_next(c.byref(roots))
        if not roots.data or roots.rem < 1:
            return False
        root = _ID.from_address(roots.data).value
        version = self._request("shape_query_version")
        if not version or struct.unpack_from("=HH", version, 8) < (1, 1):
            return False
        cm = self._atom(f"_NET_WM_CM_S{screen.value}".encode())
        self.composite = bool(
            struct.unpack_from("=I", self._request("get_selection_owner", cm), 8)[0]
        )
        pid_key = self._atom(b"_NET_WM_PID")
        title_key = self._atom(b"_NET_WM_NAME")
        clients = self._property(root, self._atom(b"_NET_CLIENT_LIST"), 16384)
        if not clients:
            clients = self._request("query_tree", root)[32:]
        # Inspect titles only on the client process we just started. Require
        # both its PID and the unique title before changing any window shape.
        for (win,) in struct.iter_unpack("=I", clients):
            if self._property(win, pid_key, 1) != struct.pack("=I", pid):
                continue
            if self._property(win, title_key).rstrip(b"\0") != title.encode():
                continue
            self.window = win
            return True
        return False

    def _allocate(self, size: Point):
        if self.size == size:
            return
        x, conn = self.x, self.conn
        if self.gc:
            x.xcb_free_gc(conn, self.gc)
            x.xcb_free_pixmap(conn, self.pixmap)
        self.pixmap = x.xcb_generate_id(conn)
        self.gc = x.xcb_generate_id(conn)
        x.xcb_create_pixmap(conn, 1, self.pixmap, self.window, *size)
        x.xcb_create_gc(conn, self.gc, self.pixmap, 4 | 8, (_ID * 2)(1, 0))
        self.size = size

    def update(self, frame: Frame, opts: PetSettings) -> None:
        if not opts.visible:
            for kind in (0, 2):
                self.ext.xcb_shape_rectangles(self.conn, 0, kind, 0, self.window, 0, 0, 0, None)
            self.x.xcb_flush(self.conn)
            return
        data = self._request("get_geometry", self.window)
        if not data:
            raise OSError("Desktop client no longer has an X11 window")
        width, height = struct.unpack_from("=HH", data, 16)
        if not (1 <= width <= 8192 and 1 <= height <= 8192):
            raise ValueError("Unexpected X11 window size")
        cutout = opts.mode != PetMode.PANEL
        bounding = cutout and (not self.composite or opts.mode == PetMode.COMPATIBLE)
        conn = self.conn
        if cutout and (bounding or not opts.click_through):
            self._allocate((width, height))
            bits = mask_bytes(
                frame, self.size, opts.mirror, 48 if bounding else 1, self.pad, self.reverse
            )
            stride = len(bits) // height
            rows = max(1, 131072 // stride)
            for y in range(0, height, rows):
                block = bits[y * stride : (y + rows) * stride]
                self.x.xcb_put_image(
                    conn,
                    0,
                    self.pixmap,
                    self.gc,
                    width,
                    len(block) // stride,
                    0,
                    y,
                    0,
                    1,
                    len(block),
                    block,
                )
        # SHAPE Set: bounding=0, input=2. None restores the rectangular default.
        self.ext.xcb_shape_mask(conn, 0, 0, self.window, 0, 0, self.pixmap if bounding else 0)
        if opts.click_through:
            self.ext.xcb_shape_rectangles(conn, 0, 2, 0, self.window, 0, 0, 0, None)
        else:
            self.ext.xcb_shape_mask(conn, 0, 2, self.window, 0, 0, self.pixmap if cutout else 0)
        if self.x.xcb_flush(conn) <= 0:
            raise OSError("Disconnected X11 display")

    def close(self) -> None:
        if self.conn:
            self.x.xcb_disconnect(self.conn)
            self.conn = None
