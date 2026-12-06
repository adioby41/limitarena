"""Запуск: python -m limit_arena.screen [параметры]  (в сборке — LimitScreen.exe)."""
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


def parse_geometry(text: str | None) -> tuple[int, int, int, int] | None:
    if not text:
        return None
    parts = [int(p) for p in text.replace(" ", "").replace("x", ",").split(",")]
    if len(parts) != 4:
        raise argparse.ArgumentTypeError("геометрия: X,Y,W,H, например 1920,0,336,168")
    return tuple(parts)  # type: ignore[return-value]


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="LimitScreen")
    p.add_argument("--collector", default="ws://127.0.0.1:8092", help="адрес Сборщика")
    p.add_argument("--mode", choices=["full", "led", "overlay", "window"], default="full")
    p.add_argument("--monitor", default=None, help="номер монитора (1, 2…) или часть его имени")
    p.add_argument("--geometry", type=parse_geometry, default=None, help="X,Y,W,H для led/overlay")
    p.add_argument("--layout", choices=["auto", "standard", "compact"], default="auto")
    p.add_argument("--background", default="#000000")
    p.add_argument("--preview", dest="preview", action="store_true", default=None)
    p.add_argument("--no-preview", dest="preview", action="store_false")
    p.add_argument("--demo", choices=["field", "finish"], default=None,
                   help="встроенный Сборщик с демо-потоком")
    p.add_argument("--home", type=Path, default=None)
    a = p.parse_args(argv)

    home = a.home or home_dir()
    (home / "logs").mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s",
                        handlers=[RotatingFileHandler(home / "logs" / "screen.log", maxBytes=5_000_000,
                                                      backupCount=3, encoding="utf-8"),
                                  logging.StreamHandler()])

    # Пиксель в пиксель: масштабирование Windows не применяется (ТЗ п. 7.1).
    os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "0")
    from PySide6.QtGui import QGuiApplication
    from .app import ScreenApp

    app = QGuiApplication(sys.argv[:1])
    app.setApplicationName("LIMIT Экран")
    ScreenApp(app, url=a.collector, mode=a.mode, layout=a.layout, monitor=a.monitor,
              geometry=a.geometry, background=a.background, preview=a.preview, demo=a.demo)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
