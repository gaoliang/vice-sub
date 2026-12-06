"""Render Tk widgets at the current monitor's physical DPI on Windows."""

import ctypes
from ctypes import wintypes
import sys


def enable_per_monitor_dpi():
    if sys.platform != "win32":
        return
    user32 = ctypes.windll.user32
    process = getattr(user32, "SetProcessDpiAwarenessContext", None)
    thread = getattr(user32, "SetThreadDpiAwarenessContext", None)
    if process is None or thread is None:
        user32.SetProcessDPIAware()
        return
    # pythonw.exe owns the UI. The launcher's manifest applies to the launcher only.
    process.argtypes = (ctypes.c_void_p,)
    thread.argtypes = (ctypes.c_void_p,)
    thread.restype = ctypes.c_void_p
    process(ctypes.c_void_p(-4))
    thread(ctypes.c_void_p(-4))


def window_dpi(root):
    if sys.platform != "win32":
        return 96
    get_dpi = getattr(ctypes.windll.user32, "GetDpiForWindow", None)
    if get_dpi is None:
        return round(root.winfo_fpixels("1i")) or 96
    get_dpi.argtypes = (wintypes.HWND,)
    get_dpi.restype = wintypes.UINT
    return get_dpi(root.winfo_id()) or 96
