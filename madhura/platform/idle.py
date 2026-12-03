"""System-wide input idle time (spec §2).

Windows uses GetLastInputInfo, macOS CoreGraphics, and Linux on X11 the XScreenSaver extension
(``libXss``). Native Wayland sessions have no portable API (XWayland only sees input to X
windows, which would read as idle while you type elsewhere), so there it is None, like any other
platform.
"""

from __future__ import annotations

import logging
import os
import sys
from collections.abc import Callable, Mapping
from typing import Any

from madhura.log import warn_once

__all__ = ["get_idle_seconds", "idle_ms_from_ticks", "x11_usable"]

log = logging.getLogger(__name__)

_U32 = 0xFFFFFFFF
#: Failures already logged at WARNING (repeats go to DEBUG; see :func:`madhura.log.warn_once`).
_WARNED: set[str] = set()


class _Cache:
    """Lazily-resolved native entry points (None = unavailable)."""

    resolved: bool = False
    fn: Callable[[], float | None] | None = None


def idle_ms_from_ticks(now_tick: int, last_input_tick: int) -> int:
    """Milliseconds since last input given two 32-bit tick counts (handles the 49.7-day wrap)."""
    return (int(now_tick) - int(last_input_tick)) & _U32


def _windows_fn() -> Callable[[], float | None] | None:
    import ctypes
    from ctypes import wintypes

    class LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]

    user32: Any = ctypes.windll.user32
    kernel32: Any = ctypes.windll.kernel32
    kernel32.GetTickCount.restype = wintypes.DWORD

    def _idle() -> float | None:
        info = LASTINPUTINFO()
        info.cbSize = ctypes.sizeof(LASTINPUTINFO)
        if not user32.GetLastInputInfo(ctypes.byref(info)):
            raise OSError("GetLastInputInfo failed")
        now = int(kernel32.GetTickCount()) & _U32
        return idle_ms_from_ticks(now, info.dwTime) / 1000.0

    return _idle


def _mac_fn() -> Callable[[], float | None] | None:
    import ctypes
    import ctypes.util

    path = ctypes.util.find_library("ApplicationServices") or ctypes.util.find_library("CoreGraphics")
    if not path:
        return None
    lib: Any = ctypes.cdll.LoadLibrary(path)
    fn = lib.CGEventSourceSecondsSinceLastEventType
    fn.restype = ctypes.c_double
    fn.argtypes = [ctypes.c_int32, ctypes.c_uint32]
    combined_session_state = 0
    any_input_event = 0xFFFFFFFF

    def _idle() -> float | None:
        value = float(fn(combined_session_state, any_input_event))
        return value if value >= 0 else None

    return _idle


def x11_usable(environ: Mapping[str, str] | None = None) -> bool:
    """True when the session is X11 (a DISPLAY and no Wayland), where XScreenSaver idle is real."""
    env = os.environ if environ is None else environ
    if env.get("WAYLAND_DISPLAY") or env.get("XDG_SESSION_TYPE", "").lower() == "wayland":
        return False
    return bool(env.get("DISPLAY"))


def _linux_fn() -> Callable[[], float | None] | None:
    import ctypes
    import ctypes.util

    if not x11_usable():
        return None
    x11_path = ctypes.util.find_library("X11")
    xss_path = ctypes.util.find_library("Xss")
    if not x11_path or not xss_path:
        return None
    x11: Any = ctypes.cdll.LoadLibrary(x11_path)
    xss: Any = ctypes.cdll.LoadLibrary(xss_path)

    class XScreenSaverInfo(ctypes.Structure):
        _fields_ = [
            ("window", ctypes.c_ulong),
            ("state", ctypes.c_int),
            ("kind", ctypes.c_int),
            ("til_or_since", ctypes.c_ulong),
            ("idle", ctypes.c_ulong),
            ("eventMask", ctypes.c_ulong),
        ]

    x11.XOpenDisplay.restype = ctypes.c_void_p
    x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
    x11.XDefaultRootWindow.restype = ctypes.c_ulong
    x11.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
    xss.XScreenSaverAllocInfo.restype = ctypes.POINTER(XScreenSaverInfo)
    xss.XScreenSaverQueryInfo.restype = ctypes.c_int
    xss.XScreenSaverQueryInfo.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(XScreenSaverInfo)]
    display = x11.XOpenDisplay(None)
    if not display:
        return None
    root = x11.XDefaultRootWindow(display)
    info = xss.XScreenSaverAllocInfo()
    if not info:
        return None

    def _idle() -> float | None:
        # The display connection stays open for the life of the process (one per app).
        if not xss.XScreenSaverQueryInfo(display, root, info):
            raise OSError("XScreenSaverQueryInfo failed")
        return int(info.contents.idle) / 1000.0

    return _idle


def _resolve() -> Callable[[], float | None] | None:
    if _Cache.resolved:
        return _Cache.fn
    _Cache.resolved = True
    if sys.platform == "win32":
        factory = _windows_fn
    elif sys.platform == "darwin":
        factory = _mac_fn
    elif sys.platform.startswith("linux"):
        factory = _linux_fn
    else:
        return None  # no portable API: idle-based features are simply off (documented)
    try:
        _Cache.fn = factory()
    except Exception:  # noqa: BLE001 - platform probing must never raise
        warn_once(log, _WARNED, "resolve", "Idle-time API unavailable; away detection and idle checks are off")
        _Cache.fn = None
    else:
        if _Cache.fn is None:
            if sys.platform.startswith("linux"):
                log.info("No X11 idle time (Wayland, or libXss missing); away detection and idle checks are off")
            else:
                log.warning("Idle-time API not found; away detection and idle checks are off")
    return _Cache.fn


def get_idle_seconds() -> float | None:
    """Seconds since the last keyboard/mouse input, or None when the platform can't tell."""
    fn = _resolve()
    if fn is None:
        return None
    try:
        return fn()
    except Exception:  # noqa: BLE001 - platform probing must never raise
        warn_once(log, _WARNED, "query", "Idle-time query failed")
        return None
