"""Windows: своя «программа» на панели задач (иконка и группировка окон по exe, а не общая python/wscript)."""
import sys


def set_app_id(name: str) -> None:
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(f"BFLA.LIMIT.{name}")
    except Exception:
        pass


def exe_icon(window) -> None:
    """Windows: иконка окна прямо из .exe (WM_SETICON) — панель задач и Alt+Tab всегда с логотипом,
    даже если Qt не передал свою иконку."""
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        return
    try:
        import ctypes
        hwnd = int(window.winId())
        shell32, user32 = ctypes.windll.shell32, ctypes.windll.user32
        big, small = ctypes.c_void_p(), ctypes.c_void_p()
        if shell32.ExtractIconExW(sys.executable, 0, ctypes.byref(big), ctypes.byref(small), 1):
            user32.SendMessageW(hwnd, 0x0080, 1, big)      # WM_SETICON, ICON_BIG
            user32.SendMessageW(hwnd, 0x0080, 0, small)    # ICON_SMALL
    except Exception:
        pass
