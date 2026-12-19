"""Pure Win32 SendInput mouse and keyboard engine with multi-monitor DPI awareness."""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import os
import time
from typing import Sequence

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
user32.WindowFromPoint.argtypes = [wt.POINT]
user32.WindowFromPoint.restype = wt.HWND
user32.GetAncestor.argtypes = [wt.HWND, wt.UINT]
user32.GetAncestor.restype = wt.HWND
user32.GetForegroundWindow.restype = wt.HWND
kernel32.GetConsoleWindow.restype = wt.HWND

# Virtual screen system metrics
_SM_XVIRTUALSCREEN = 76
_SM_YVIRTUALSCREEN = 77
_SM_CXVIRTUALSCREEN = 78
_SM_CYVIRTUALSCREEN = 79

# Input types
_INPUT_MOUSE = 0
_INPUT_KEYBOARD = 1

# Mouse flags
_MOUSEEVENTF_MOVE = 0x0001
_MOUSEEVENTF_LEFTDOWN = 0x0002
_MOUSEEVENTF_LEFTUP = 0x0004
_MOUSEEVENTF_RIGHTDOWN = 0x0008
_MOUSEEVENTF_RIGHTUP = 0x0010
_MOUSEEVENTF_MIDDLEDOWN = 0x0020
_MOUSEEVENTF_MIDDLEUP = 0x0040
_MOUSEEVENTF_WHEEL = 0x0800
_MOUSEEVENTF_HWHEEL = 0x1000
_MOUSEEVENTF_VIRTUALDESK = 0x4000
_MOUSEEVENTF_ABSOLUTE = 0x8000
_WHEEL_DELTA = 120

# Keyboard flags
_KEYEVENTF_EXTENDEDKEY = 0x0001
_KEYEVENTF_KEYUP = 0x0002
_KEYEVENTF_UNICODE = 0x0004
_MAPVK_VK_TO_VSC = 0

_ULONG_PTR = ctypes.c_uint64 if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_uint32


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wt.LONG),
        ("dy", wt.LONG),
        ("mouseData", wt.DWORD),
        ("dwFlags", wt.DWORD),
        ("time", wt.DWORD),
        ("dwExtraInfo", _ULONG_PTR),
    ]


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wt.WORD),
        ("wScan", wt.WORD),
        ("dwFlags", wt.DWORD),
        ("time", wt.DWORD),
        ("dwExtraInfo", _ULONG_PTR),
    ]


class _HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wt.DWORD),
        ("wParamL", wt.WORD),
        ("wParamH", wt.WORD),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [
        ("mi", _MOUSEINPUT),
        ("ki", _KEYBDINPUT),
        ("hi", _HARDWAREINPUT),
    ]


class _INPUT(ctypes.Structure):
    _fields_ = [
        ("type", wt.DWORD),
        ("union", _INPUT_UNION),
    ]


_VK_MAP: dict[str, int] = {
    "backspace": 0x08,
    "tab": 0x09,
    "enter": 0x0D,
    "return": 0x0D,
    "shift": 0x10,
    "lshift": 0xA0,
    "rshift": 0xA1,
    "ctrl": 0x11,
    "control": 0x11,
    "lctrl": 0xA2,
    "rctrl": 0xA3,
    "alt": 0x12,
    "lalt": 0xA4,
    "ralt": 0xA5,
    "pause": 0x13,
    "capslock": 0x14,
    "esc": 0x1B,
    "escape": 0x1B,
    "space": 0x20,
    "pageup": 0x21,
    "page_up": 0x21,
    "pagedown": 0x22,
    "page_down": 0x22,
    "end": 0x23,
    "home": 0x24,
    "left": 0x25,
    "up": 0x26,
    "right": 0x27,
    "down": 0x28,
    "printscreen": 0x2C,
    "insert": 0x2D,
    "delete": 0x2E,
    "del": 0x2E,
    "win": 0x5B,
    "windows": 0x5B,
    "super": 0x5B,
    "cmd": 0x5B,
    "lwin": 0x5B,
    "rwin": 0x5C,
    "f1": 0x70,
    "f2": 0x71,
    "f3": 0x72,
    "f4": 0x73,
    "f5": 0x74,
    "f6": 0x75,
    "f7": 0x76,
    "f8": 0x77,
    "f9": 0x78,
    "f10": 0x79,
    "f11": 0x7A,
    "f12": 0x7B,
}

_EXTENDED_VKS = {
    0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28,  # PageUp..Down
    0x2D, 0x2E,  # Insert, Delete
    0x5B, 0x5C,  # Win keys
    0xA3, 0xA5,  # Right Ctrl, Right Alt
}


def resolve_vk(name: str) -> tuple[int, bool]:
    """Resolve a key name to (virtual_key_code, needs_shift)."""
    cleaned = name.strip().lower()
    if cleaned in _VK_MAP:
        return _VK_MAP[cleaned], False
    if len(cleaned) == 1:
        vk_scan = user32.VkKeyScanW(wt.WCHAR(cleaned))
        if vk_scan == -1:
            raise ValueError(f"No virtual-key mapping for {name!r}")
        vk = vk_scan & 0xFF
        shift_state = (vk_scan >> 8) & 0xFF
        return vk, bool(shift_state & 1)
    raise ValueError(f"Unknown key name: {name!r}")


def _send_inputs(inputs: Sequence[_INPUT]) -> None:
    if not inputs:
        return
    arr = (_INPUT * len(inputs))(*inputs)
    sent = user32.SendInput(len(inputs), arr, ctypes.sizeof(_INPUT))
    if sent != len(inputs):
        err = ctypes.get_last_error()
        raise OSError(f"SendInput sent {sent}/{len(inputs)} events (WinError {err}).")


def get_cursor_pos() -> tuple[int, int]:
    """Return physical (x, y) cursor position."""
    pt = wt.POINT()
    if not user32.GetCursorPos(ctypes.byref(pt)):
        raise OSError("GetCursorPos failed.")
    return int(pt.x), int(pt.y)


def _window_info(hwnd: int | None) -> tuple[int, int, str]:
    """Return (root_hwnd, pid, title) for a Win32 window handle."""
    if not hwnd:
        return 0, 0, ""
    root = user32.GetAncestor(hwnd, 2) or hwnd  # GA_ROOT = 2
    pid = wt.DWORD(0)
    user32.GetWindowThreadProcessId(root, ctypes.byref(pid))
    length = user32.GetWindowTextLengthW(root)
    title = ""
    if length > 0:
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(root, buf, length + 1)
        title = buf.value
    return int(root), int(pid.value), title


def get_window_at(px: int, py: int) -> tuple[int, int, str]:
    """Return (root_hwnd, pid, title) of the window at physical screen coordinates."""
    hwnd = user32.WindowFromPoint(wt.POINT(int(px), int(py)))
    return _window_info(hwnd)


def get_foreground_window_info() -> tuple[int, int, str]:
    """Return (root_hwnd, pid, title) of the active foreground window."""
    return _window_info(user32.GetForegroundWindow())


def is_protected_window(hwnd: int, pid: int, title: str) -> bool:
    """Return True if (hwnd, pid, title) belongs to this assistant or its host console."""
    if pid and pid == os.getpid():
        return True
    console_hwnd = int(kernel32.GetConsoleWindow() or 0)
    if console_hwnd and hwnd == console_hwnd:
        return True
    if title.strip() == "Gemini 4 Live":
        return True
    return False


def _to_virtual_desk_coords(px: int, py: int) -> tuple[int, int]:
    vx = user32.GetSystemMetrics(_SM_XVIRTUALSCREEN)
    vy = user32.GetSystemMetrics(_SM_YVIRTUALSCREEN)
    vw = max(2, user32.GetSystemMetrics(_SM_CXVIRTUALSCREEN))
    vh = max(2, user32.GetSystemMetrics(_SM_CYVIRTUALSCREEN))
    nx = int(round(((px - vx) * 65535.0) / (vw - 1)))
    ny = int(round(((py - vy) * 65535.0) / (vh - 1)))
    return max(0, min(65535, nx)), max(0, min(65535, ny))


def move_cursor(px: int, py: int) -> str | None:
    """Move cursor via SendInput virtual-desktop coordinates and verify movement."""
    nx, ny = _to_virtual_desk_coords(px, py)
    _send_inputs(
        [
            _INPUT(
                type=_INPUT_MOUSE,
                union=_INPUT_UNION(
                    mi=_MOUSEINPUT(
                        dx=nx,
                        dy=ny,
                        dwFlags=_MOUSEEVENTF_MOVE | _MOUSEEVENTF_ABSOLUTE | _MOUSEEVENTF_VIRTUALDESK,
                    )
                ),
            )
        ]
    )
    user32.SetCursorPos(px, py)
    time.sleep(0.005)
    ax, ay = get_cursor_pos()
    if abs(ax - px) > 6 or abs(ay - py) > 6:
        return (
            f"Cursor stayed at ({ax}, {ay}) instead of ({px}, {py}); "
            "foreground window may be running as Administrator (run run.bat as Administrator)."
        )
    return None


def mouse_click(px: int, py: int, *, button: str = "left", clicks: int = 1) -> str | None:
    """Move cursor to (px, py) and perform hardware-level SendInput click(s)."""
    err = move_cursor(px, py)
    if err:
        return err
    b = button.strip().lower()
    if b == "right":
        down_flag, up_flag = _MOUSEEVENTF_RIGHTDOWN, _MOUSEEVENTF_RIGHTUP
    elif b == "middle":
        down_flag, up_flag = _MOUSEEVENTF_MIDDLEDOWN, _MOUSEEVENTF_MIDDLEUP
    else:
        down_flag, up_flag = _MOUSEEVENTF_LEFTDOWN, _MOUSEEVENTF_LEFTUP

    count = max(1, int(clicks))
    for i in range(count):
        _send_inputs(
            [_INPUT(type=_INPUT_MOUSE, union=_INPUT_UNION(mi=_MOUSEINPUT(dwFlags=down_flag)))]
        )
        time.sleep(0.008)
        _send_inputs(
            [_INPUT(type=_INPUT_MOUSE, union=_INPUT_UNION(mi=_MOUSEINPUT(dwFlags=up_flag)))]
        )
        if i < count - 1:
            time.sleep(0.025)
    return None


def mouse_drag(sx: int, sy: int, ex: int, ey: int, *, button: str = "left") -> str | None:
    """Move to (sx, sy), hold mouse button, smoothly drag to (ex, ey), and release."""
    err = move_cursor(sx, sy)
    if err:
        return err
    b = button.strip().lower()
    down_flag, up_flag = (
        (_MOUSEEVENTF_RIGHTDOWN, _MOUSEEVENTF_RIGHTUP)
        if b == "right"
        else (_MOUSEEVENTF_LEFTDOWN, _MOUSEEVENTF_LEFTUP)
    )
    _send_inputs(
        [_INPUT(type=_INPUT_MOUSE, union=_INPUT_UNION(mi=_MOUSEINPUT(dwFlags=down_flag)))]
    )
    try:
        time.sleep(0.015)
        steps = 5
        for i in range(1, steps + 1):
            ix = sx + int(round((ex - sx) * (i / steps)))
            iy = sy + int(round((ey - sy) * (i / steps)))
            nx, ny = _to_virtual_desk_coords(ix, iy)
            _send_inputs(
                [
                    _INPUT(
                        type=_INPUT_MOUSE,
                        union=_INPUT_UNION(
                            mi=_MOUSEINPUT(
                                dx=nx,
                                dy=ny,
                                dwFlags=_MOUSEEVENTF_MOVE
                                | _MOUSEEVENTF_ABSOLUTE
                                | _MOUSEEVENTF_VIRTUALDESK,
                            )
                        ),
                    )
                ]
            )
            user32.SetCursorPos(ix, iy)
            time.sleep(0.008)
    finally:
        _send_inputs(
            [_INPUT(type=_INPUT_MOUSE, union=_INPUT_UNION(mi=_MOUSEINPUT(dwFlags=up_flag)))]
        )
    return None


def mouse_scroll(direction: str, ticks: int = 5) -> None:
    """Scroll vertically or horizontally via SendInput wheel events."""
    d = direction.strip().lower()
    steps = max(1, abs(int(ticks)))
    if d == "up":
        flag, delta = _MOUSEEVENTF_WHEEL, steps * _WHEEL_DELTA
    elif d == "down":
        flag, delta = _MOUSEEVENTF_WHEEL, -steps * _WHEEL_DELTA
    elif d == "left":
        flag, delta = _MOUSEEVENTF_HWHEEL, -steps * _WHEEL_DELTA
    elif d == "right":
        flag, delta = _MOUSEEVENTF_HWHEEL, steps * _WHEEL_DELTA
    else:
        raise ValueError(f"Unsupported scroll direction: {direction}")

    _send_inputs(
        [
            _INPUT(
                type=_INPUT_MOUSE,
                union=_INPUT_UNION(mi=_MOUSEINPUT(mouseData=wt.DWORD(delta).value, dwFlags=flag)),
            )
        ]
    )


def _vk_input(vk: int, *, keyup: bool = False) -> _INPUT:
    scan = user32.MapVirtualKeyW(vk, _MAPVK_VK_TO_VSC)
    flags = _KEYEVENTF_KEYUP if keyup else 0
    if vk in _EXTENDED_VKS:
        flags |= _KEYEVENTF_EXTENDEDKEY
    return _INPUT(
        type=_INPUT_KEYBOARD,
        union=_INPUT_UNION(ki=_KEYBDINPUT(wVk=vk, wScan=scan, dwFlags=flags)),
    )


def press_key(key: str, presses: int = 1) -> None:
    """Press and release a single key via Win32 SendInput with scan codes."""
    vk, needs_shift = resolve_vk(key)
    count = max(1, int(presses))
    for i in range(count):
        seq: list[_INPUT] = []
        if needs_shift:
            seq.append(_vk_input(0x10, keyup=False))
        seq.append(_vk_input(vk, keyup=False))
        seq.append(_vk_input(vk, keyup=True))
        if needs_shift:
            seq.append(_vk_input(0x10, keyup=True))
        _send_inputs(seq)
        if i < count - 1:
            time.sleep(0.03)


def press_hotkey(keys: Sequence[str]) -> None:
    """Press a chord of keys together and release them in reverse order."""
    resolved = [resolve_vk(k)[0] for k in keys if k.strip()]
    if not resolved:
        raise ValueError("No keys provided.")
    downs = [_vk_input(vk, keyup=False) for vk in resolved]
    ups = [_vk_input(vk, keyup=True) for vk in reversed(resolved)]
    _send_inputs(downs)
    time.sleep(0.008)
    _send_inputs(ups)


def type_unicode_text(text: str, *, press_enter: bool = False) -> None:
    """Type arbitrary Unicode/Hindi/English text via KEYEVENTF_UNICODE SendInput."""
    events: list[_INPUT] = []
    for ch in text:
        if ch == "\n":
            events.append(_vk_input(0x0D, keyup=False))
            events.append(_vk_input(0x0D, keyup=True))
            continue
        if ch == "\r":
            continue
        utf16 = ch.encode("utf-16-le")
        for i in range(0, len(utf16), 2):
            unit = utf16[i] | (utf16[i + 1] << 8)
            events.append(
                _INPUT(
                    type=_INPUT_KEYBOARD,
                    union=_INPUT_UNION(
                        ki=_KEYBDINPUT(wVk=0, wScan=unit, dwFlags=_KEYEVENTF_UNICODE)
                    ),
                )
            )
            events.append(
                _INPUT(
                    type=_INPUT_KEYBOARD,
                    union=_INPUT_UNION(
                        ki=_KEYBDINPUT(
                            wVk=0, wScan=unit, dwFlags=_KEYEVENTF_UNICODE | _KEYEVENTF_KEYUP
                        )
                    ),
                )
            )
    if press_enter:
        events.append(_vk_input(0x0D, keyup=False))
        events.append(_vk_input(0x0D, keyup=True))

    # Send in batches of 64 events so SendInput buffers never overflow on long strings.
    for start in range(0, len(events), 64):
        _send_inputs(events[start : start + 64])
