"""Check a real Flet desktop client's mapped area and X11 SHAPE regions on Xvfb."""

import asyncio
import ctypes as c
import os
import struct
import sys

import flet_anim as anim
from flet_anim.pet._x11 import mask_bytes


def rectangles(shape, kind):
    # Query the server's result rather than checking the bitmap we submitted.
    req = shape.ext.xcb_shape_get_rectangles
    req.argtypes = c.c_void_p, c.c_uint32, c.c_uint8
    req.restype = c.c_uint32
    reply = shape.ext.xcb_shape_get_rectangles_reply
    reply.argtypes = c.c_void_p, c.c_uint32, c.c_void_p
    reply.restype = c.c_void_p
    data = shape._request("shape_get_rectangles", shape.window, kind)
    assert data
    return tuple(struct.iter_unpack("=hhHH", data[32:]))


def verify(shape, kind, expected):
    data = shape._request("get_geometry", shape.window)
    assert data
    w, h = struct.unpack_from("=HH", data, 16)
    stride = (w + shape.pad - 1) // shape.pad * shape.pad // 8
    output = bytearray(stride * h)
    for x, y, width, height in rectangles(shape, kind):
        for row in range(y, y + height):
            for col in range(x, x + width):
                assert 0 <= col < w and 0 <= row < h
                output[row * stride + col // 8] |= 1 << (col % 8 if shape.reverse else 7 - col % 8)
    assert output == expected, (kind, w, h)
    return sum(x.bit_count() for x in output)


def mapped(shape):
    req = shape.x.xcb_get_window_attributes
    req.argtypes = c.c_void_p, c.c_uint32
    req.restype = c.c_uint32
    reply = shape.x.xcb_get_window_attributes_reply
    reply.argtypes = c.c_void_p, c.c_uint32, c.c_void_p
    reply.restype = c.c_void_p
    return shape._request("get_window_attributes", shape.window)[26] == 2


async def main():
    if not sys.platform.startswith("linux") or not os.getenv("DISPLAY"):
        raise SystemExit("Run on Linux under X11 with the SHAPE extension")
    timeout = float(os.getenv("FLET_ANIM_TEST_TIMEOUT", "40"))
    model = anim.Spine(anim.sample("spine"), width=192, height=192, autoplay=False)
    async with await anim.summon(model, x=80, y=70, timeout=timeout, mode="compatible") as pet:
        shape = pet._surface._shape
        assert shape and mapped(shape)
        frame = await model.flush(timeout=timeout)
        width, height = shape.size
        expected = mask_bytes(frame, shape.size, False, 48, shape.pad, shape.reverse)
        first = verify(shape, 0, expected)
        assert first == verify(shape, 2, expected) and 0 < first < width * height
        await pet.configure(click_through=True)
        assert not rectangles(shape, 2)
        await pet.configure(click_through=False, mirror=True, scale=1.5)
        await asyncio.sleep(0.5)
        frame = await model.flush(timeout=timeout)
        assert shape.size == (round(width * 1.5), round(height * 1.5)), shape.size
        enlarged = verify(
            shape, 2, mask_bytes(frame, shape.size, True, 48, shape.pad, shape.reverse)
        )
        assert enlarged > first
        await pet.hide()
        assert not rectangles(shape, 0) and not rectangles(shape, 2)
        await pet.show()
        await model.flush(timeout=timeout)
        assert mapped(shape) and rectangles(shape, 2)
        print("X11 mapped shape and input pixels", first, enlarged, flush=True)
    assert pet.closed and not pet.last_error and model.renderer_pid is None


if __name__ == "__main__":
    asyncio.run(main())
