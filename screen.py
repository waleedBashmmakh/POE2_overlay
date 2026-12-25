"""The only contact with Windows: find the game window and copy its picture from the screen.

No handle to the game process is opened, no memory is read, nothing is injected
and no key or click is ever sent.
"""
import ctypes
import time
from ctypes import wintypes as W

import numpy as np

user = ctypes.WinDLL("user32", use_last_error=True)
gdi = ctypes.WinDLL("gdi32", use_last_error=True)
P = ctypes.c_void_p
for f, res, args in (
    (user.GetForegroundWindow, W.HWND, []),
    (user.GetWindowTextW, ctypes.c_int, [W.HWND, W.LPWSTR, ctypes.c_int]),
    (user.GetClassNameW, ctypes.c_int, [W.HWND, W.LPWSTR, ctypes.c_int]),
    (user.GetClientRect, W.BOOL, [W.HWND, ctypes.POINTER(W.RECT)]),
    (user.ClientToScreen, W.BOOL, [W.HWND, ctypes.POINTER(W.POINT)]),
    (user.GetCursorPos, W.BOOL, [ctypes.POINTER(W.POINT)]),
    (user.GetDC, P, [W.HWND]), (user.ReleaseDC, ctypes.c_int, [W.HWND, P]),
    (user.PrintWindow, W.BOOL, [W.HWND, P, W.UINT]),
    (user.SetWindowDisplayAffinity, W.BOOL, [W.HWND, W.DWORD]),
    (user.RegisterHotKey, W.BOOL, [W.HWND, ctypes.c_int, W.UINT, W.UINT]),
    (user.UnregisterHotKey, W.BOOL, [W.HWND, ctypes.c_int]),
    (gdi.CreateCompatibleDC, P, [P]), (gdi.DeleteDC, W.BOOL, [P]),
    (gdi.CreateDIBSection, P, [P, P, W.UINT, ctypes.POINTER(P), P, W.DWORD]),
    (gdi.SelectObject, P, [P, P]), (gdi.DeleteObject, W.BOOL, [P]),
    (gdi.BitBlt, W.BOOL, [P, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, P, ctypes.c_int, ctypes.c_int, W.DWORD]),
):
    f.restype, f.argtypes = res, args

GAME = ("Path of Exile 2", "POEWindowClass")


class _Header(ctypes.Structure):
    _fields_ = [("size", W.DWORD), ("w", W.LONG), ("h", W.LONG), ("planes", W.WORD), ("bits", W.WORD),
                ("comp", W.DWORD), ("image", W.DWORD), ("xp", W.LONG), ("yp", W.LONG), ("used", W.DWORD), ("imp", W.DWORD)]


def game_rect():
    """(x, y, w, h) of the game picture while the game is the active window, else None."""
    h = user.GetForegroundWindow()
    if not h:
        return None
    title, cls = ctypes.create_unicode_buffer(80), ctypes.create_unicode_buffer(80)
    user.GetWindowTextW(h, title, 80)
    user.GetClassNameW(h, cls, 80)
    if title.value != GAME[0] or cls.value != GAME[1]:
        return None
    r, p = W.RECT(), W.POINT(0, 0)
    if not user.GetClientRect(h, ctypes.byref(r)) or not user.ClientToScreen(h, ctypes.byref(p)):
        return None
    return (p.x, p.y, r.right, r.bottom) if r.bottom >= 600 else None


def cursor():
    p = W.POINT()
    return (p.x, p.y) if user.GetCursorPos(ctypes.byref(p)) else (-1, -1)


shared = False      # our windows may be seen in a screen share
_last = (0.0, None, None)


def grab(x, y, w, h):
    """A copy of that part of the screen as an (h, w, 3) RGB array, or None."""
    global _last
    if not shared:
        return _copy(x, y, w, h)
    # our own windows are on the screen picture now, so ask Windows for the game window alone;
    # that is always the whole window, so one picture serves all looks of the same moment
    rect = game_rect()
    if not rect:
        return None
    when, where, picture = _last
    if where != rect or time.monotonic() - when > 0.15:
        picture = _copy(*rect, window=user.GetForegroundWindow())
        _last = (time.monotonic(), rect, picture)
    if picture is None:
        return None
    left, top = x - rect[0], y - rect[1]
    if left < 0 or top < 0 or left + w > rect[2] or top + h > rect[3]:
        return None
    return picture[top:top + h, left:left + w].copy()


def _copy(x, y, w, h, window=None):
    dc = user.GetDC(None)
    mem = gdi.CreateCompatibleDC(dc)
    head = _Header(ctypes.sizeof(_Header), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
    bits = P()
    bmp = gdi.CreateDIBSection(mem, ctypes.byref(head), 0, ctypes.byref(bits), None, 0)
    try:
        if not bmp:
            return None
        old = gdi.SelectObject(mem, bmp)
        ok = user.PrintWindow(window, mem, 3) if window else gdi.BitBlt(mem, 0, 0, w, h, dc, x, y, 0x00CC0020)
        a = np.ctypeslib.as_array(ctypes.cast(bits, ctypes.POINTER(ctypes.c_ubyte)), (h, w, 4))[:, :, 2::-1].copy() if ok else None
        gdi.SelectObject(mem, old)
        return a
    finally:
        if bmp:
            gdi.DeleteObject(bmp)
        gdi.DeleteDC(mem)
        user.ReleaseDC(None, dc)


def hide_from_capture(hwnd):
    """Keeps our own windows out of the pictures we take, and out of every screen share,
    unless the player wants them to be seen there."""
    return bool(user.SetWindowDisplayAffinity(int(hwnd), 0 if shared else 0x11))
