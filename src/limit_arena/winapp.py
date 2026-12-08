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
