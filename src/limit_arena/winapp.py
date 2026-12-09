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


# с v1.0 папки программ по-английски; данные (ключи, базы, медиа, настройки экранов) — из старых папок
_OLD_DIR = {"Controller": "Контроллер", "Collector": "Сборщик", "Screen": "Экран"}
_SKIP_SUFFIX = {".exe", ".dll", ".vbs", ".txt", ".lss", ".bat", ".pyd"}
_SKIP_NAME = {"_internal", "logs"}


def migrate_home(home) -> None:
    """Папка Controller/Collector/Screen рядом со старой Контроллер/Сборщик/Экран: один раз переносит
    из старой то, чего в новой нет (limit.key, portal.key, data, media, big/led/ruler…). Программы,
    запуск и инструкции не трогает. Старая папка остаётся как была."""
    import shutil
    from pathlib import Path
    home = Path(home)
    old = home.parent / _OLD_DIR.get(home.name, "")
    mark = home / ".migrated"
    if home.name not in _OLD_DIR or not old.is_dir() or mark.exists():
        return
    try:
        for p in old.iterdir():
            if p.name in _SKIP_NAME or p.suffix.lower() in _SKIP_SUFFIX or (home / p.name).exists():
                continue
            if p.is_dir():
                shutil.copytree(p, home / p.name)
            else:
                shutil.copy2(p, home / p.name)
        mark.write_text(f"из {old}\n", encoding="utf-8")
    except OSError:
        pass


def exe_home():
    """Portable: всё хранится в папке рядом с .exe; при первом запуске v1.0 — перенос из старой папки."""
    from pathlib import Path
    if getattr(sys, "frozen", False):
        home = Path(sys.executable).resolve().parent
        migrate_home(home)
        return home
    return Path.cwd()
