"""Win32 declarations used only by the owning presentation thread."""

import ctypes as c
import sys
from ctypes import wintypes as w

if sys.platform != "win32":
    raise ImportError("Win32 desktop windows require Windows")

user = c.WinDLL("user32", use_last_error=True)
gdi = c.WinDLL("gdi32", use_last_error=True)
kernel = c.WinDLL("kernel32", use_last_error=True)
P, INT, D, H = c.c_void_p, c.c_int, w.DWORD, w.HANDLE
S = c.c_ssize_t
WNDPROC = c.WINFUNCTYPE(S, w.HWND, w.UINT, w.WPARAM, w.LPARAM)


class WindowClass(c.Structure):
    _fields_ = [
        ("style", w.UINT),
        ("proc", WNDPROC),
        ("class_extra", INT),
        ("window_extra", INT),
        ("instance", H),
        ("icon", H),
        ("cursor", H),
        ("background", H),
        ("menu", w.LPCWSTR),
        ("name", w.LPCWSTR),
    ]


class Monitor(c.Structure):
    _fields_ = [("size", D), ("monitor", w.RECT), ("work", w.RECT), ("flags", D)]


class Paint(c.Structure):
    _fields_ = [
        ("dc", H),
        ("erase", w.BOOL),
        ("rect", w.RECT),
        ("restore", w.BOOL),
        ("incremental", w.BOOL),
        ("reserved", c.c_byte * 32),
    ]


class BitmapInfo(c.Structure):
    _fields_ = [
        ("size", D),
        ("width", w.LONG),
        ("height", w.LONG),
        ("planes", w.WORD),
        ("bits", w.WORD),
        ("compression", D),
        ("bytes", D),
        ("x_ppm", w.LONG),
        ("y_ppm", w.LONG),
        ("used", D),
        ("important", D),
        ("palette", D),
    ]


class Blend(c.Structure):
    _fields_ = [
        ("op", c.c_ubyte),
        ("flags", c.c_ubyte),
        ("opacity", c.c_ubyte),
        ("alpha", c.c_ubyte),
    ]


def _bind(lib, name, result, *params):
    fn = getattr(lib, name)
    fn.argtypes = params
    fn.restype = result
    return fn


module = _bind(kernel, "GetModuleHandleW", H, w.LPCWSTR)
register = _bind(user, "RegisterClassW", w.ATOM, P)
unregister = _bind(user, "UnregisterClassW", w.BOOL, w.LPCWSTR, H)
cursor = _bind(user, "LoadCursorW", H, H, P)
create = _bind(
    user, "CreateWindowExW", H, D, w.LPCWSTR, w.LPCWSTR, D, INT, INT, INT, INT, H, H, H, P
)
destroy = _bind(user, "DestroyWindow", w.BOOL, H)
shell = _bind(user, "GetShellWindow", H)
find_ex = _bind(user, "FindWindowExW", H, H, H, w.LPCWSTR, w.LPCWSTR)
process = _bind(user, "GetWindowThreadProcessId", D, H, P)
is_visible = _bind(user, "IsWindowVisible", w.BOOL, H)
is_window = _bind(user, "IsWindow", w.BOOL, H)
get_window = _bind(user, "GetWindow", H, H, w.UINT)
parent = _bind(user, "GetParent", H, H)
screen_to_client = _bind(user, "ScreenToClient", w.BOOL, H, P)
send_timeout = _bind(
    user, "SendMessageTimeoutW", S, H, w.UINT, w.WPARAM, w.LPARAM, w.UINT, w.UINT, P
)
position = _bind(user, "SetWindowPos", w.BOOL, H, H, INT, INT, INT, INT, w.UINT)
show = _bind(user, "ShowWindow", w.BOOL, H, INT)
style = _bind(user, "SetWindowLongPtrW" if c.sizeof(H) == 8 else "SetWindowLongW", S, H, INT, S)
monitor = _bind(user, "MonitorFromRect", H, P, D)
monitor_info = _bind(user, "GetMonitorInfoW", w.BOOL, H, P)
dpi_context = (
    _bind(user, "SetThreadDpiAwarenessContext", H, H)
    if hasattr(user, "SetThreadDpiAwarenessContext")
    else None
)

receive = _bind(user, "GetMessageW", INT, P, H, w.UINT, w.UINT)
dispatch = _bind(user, "DispatchMessageW", S, P)
default = _bind(user, "DefWindowProcW", S, H, w.UINT, w.WPARAM, w.LPARAM)
post = _bind(user, "PostMessageW", w.BOOL, H, w.UINT, w.WPARAM, w.LPARAM)
quit_loop = _bind(user, "PostQuitMessage", None, INT)
capture = _bind(user, "SetCapture", H, H)
release = _bind(user, "ReleaseCapture", w.BOOL)
begin = _bind(user, "BeginPaint", H, H, P)
end = _bind(user, "EndPaint", w.BOOL, H, P)
invalidate = _bind(user, "InvalidateRect", w.BOOL, H, P, w.BOOL)
update = _bind(user, "UpdateWindow", w.BOOL, H)
attributes = _bind(user, "SetLayeredWindowAttributes", w.BOOL, H, D, c.c_ubyte, D)
layered = _bind(user, "UpdateLayeredWindow", w.BOOL, H, H, P, P, H, P, D, P, D)
dc = _bind(gdi, "CreateCompatibleDC", H, H)
delete_dc = _bind(gdi, "DeleteDC", w.BOOL, H)
dib = _bind(gdi, "CreateDIBSection", H, H, P, w.UINT, P, H, D)
select = _bind(gdi, "SelectObject", H, H, H)
delete_object = _bind(gdi, "DeleteObject", w.BOOL, H)
copy = _bind(gdi, "BitBlt", w.BOOL, H, INT, INT, INT, INT, H, INT, INT, D)


def check(value):
    if not value:
        raise c.WinError(c.get_last_error())
    return value
