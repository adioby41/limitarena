"""Запуск: python -m limit_arena.control  (в сборке — LimitControl.exe)."""
from __future__ import annotations

import argparse
import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path


def home_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path.cwd()


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="LimitControl")
    p.add_argument("--screen", action="append", default=[], help="добавить экран вручную: IP или IP:порт")
    p.add_argument("--home", type=Path, default=None)
    a = p.parse_args(argv)
    home = a.home or home_dir()
    (home / "logs").mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s",
                        handlers=[RotatingFileHandler(home / "logs" / "control.log", maxBytes=5_000_000,
                                                      backupCount=3, encoding="utf-8"),
                                  logging.StreamHandler()])
    from .. import __version__
    logging.getLogger("control").info("LIMIT Арена v%s", __version__)
    os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")
    from PySide6.QtGui import QGuiApplication
    from .app import ControlBridge, make_window
    from .core import ControlCore

    from ..winapp import set_app_id
    set_app_id("Control")
    app = QGuiApplication(sys.argv[:1])
    from PySide6.QtGui import QIcon
    _ico = Path(__file__).resolve().parent.parent / "screen" / "assets" / "icons" / "control.png"
    if _ico.exists():
        app.setWindowIcon(QIcon(str(_ico)))
    app.setApplicationName("LIMIT Контроллер")
    core = ControlCore(media_dir=home / "media")
    core.load_profiles(home / "profiles.json")
    core.reports_dir = home / "reports"
    from .athletes import Athletes
    adir = home / "athletes"
    (adir / "photos").mkdir(parents=True, exist_ok=True)
    if not (adir / "athletes.csv").exists() and not (adir / "athletes.zip").exists():   # образец
        (adir / "athletes.csv").write_text("номер;фамилия;имя;вид;PB;SB;команда;фото\n", encoding="utf-8-sig")
    core.athletes = Athletes(adir)
    bridge = ControlBridge(core)

    # пульт для телефона работает и без ключа: с телефона можно ввести ключ (iPhone)
    from .web import WebRemote
    from ..licence import Guard
    guard = Guard(home)
    core.locked = not guard.check()
    remote = WebRemote(core)
    remote.guard = guard
    remote.start()
    bridge.remote_url, bridge.remote_code, bridge.web = remote.url, remote.code, remote
    from PySide6.QtCore import QUrl
    qr = home / "logs" / "pult_qr.png"
    if remote.url and remote.qr_png(qr):
        bridge.qr_url = QUrl.fromLocalFile(str(qr)).toString()

    def start_network():
        """Сеть с экранами и Сборщиками, медиа — только с действующим ключом."""
        core.start_media_server()
        for s in a.screen:
            core.add_manual(s)
        core.start_thread()
        bridge.changed.emit()

    bridge.set_guard(guard, start_network)
    logging.getLogger("control").info("%s", bridge.guard.status())
    win = make_window(bridge)
    bridge.window = win
    win.setIcon(app.windowIcon())
    win.show()
    from ..winapp import exe_icon
    exe_icon(win)
    logging.getLogger("control").info("controller started")
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
