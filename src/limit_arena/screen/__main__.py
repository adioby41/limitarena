"""Запуск: python -m limit_arena.screen [параметры]  (в сборке — LimitScreen.exe)."""
from __future__ import annotations

import argparse
import json
import socket
import uuid
import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path


log = logging.getLogger("screen")


def home_dir() -> Path:
    from ..winapp import exe_home
    return exe_home()


def parse_geometry(text: str | None) -> tuple[int, int, int, int] | None:
    if not text:
        return None
    parts = [int(p) for p in text.replace(" ", "").replace("x", ",").split(",")]
    if len(parts) != 4:
        raise argparse.ArgumentTypeError("геометрия: X,Y,W,H, например 1920,0,336,168")
    return tuple(parts)  # type: ignore[return-value]


def free_port(want: int) -> int:
    """8094 занят другим экраном этого ПК — 8100…8119."""
    for p in [want] + list(range(8100, 8120)):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            s.bind(("0.0.0.0", p))
            return p
        except OSError:
            continue
        finally:
            s.close()
    return 0


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="LimitScreen")
    p.add_argument("--collector", default=None, help="адрес Сборщика (по умолчанию — последний, что выбрал Контроллер)")
    p.add_argument("--name", default=None, help="имя экрана для Контроллера")
    p.add_argument("--control-port", type=int, default=8094, help="порт для Контроллера (0 — любой свободный, -1 — выключить)")
    p.add_argument("--mode", choices=["full", "led", "overlay", "window"], default=None,
                   help="без --mode — окно запуска (что показывать и где)")
    p.add_argument("--type", choices=["small", "big", "ruler"], default=None, help="окно запуска: какой тип выбран")
    p.add_argument("--start", action="store_true", help="без окна запуска — как выбрано в прошлый раз")
    p.add_argument("--monitor", default=None, help="номер монитора (1, 2…) или часть его имени")
    p.add_argument("--geometry", type=parse_geometry, default=None, help="X,Y,W,H для led/overlay")
    p.add_argument("--layout", choices=["auto", "standard", "compact", "big", "ruler"], default="auto",
                   help="big — большой экран стадиона Full HD: забеги целиком таблицей")
    p.add_argument("--background", default="#000000")
    p.add_argument("--preview", dest="preview", action="store_true", default=None)
    p.add_argument("--no-preview", dest="preview", action="store_false")
    p.add_argument("--demo", choices=["field", "finish"], default=None,
                   help="встроенный Сборщик с демо-потоком")
    p.add_argument("--home", type=Path, default=None)
    a = p.parse_args(argv)

    base = home_dir()
    home = a.home or base
    (home / "logs").mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s",
                        handlers=[RotatingFileHandler(home / "logs" / "screen.log", maxBytes=5_000_000,
                                                      backupCount=3, encoding="utf-8"),
                                  logging.StreamHandler()])
    from .. import __version__
    logging.getLogger("screen").info("LIMIT Арена v%s", __version__)

    # Пиксель в пиксель: масштабирование Windows не применяется (ТЗ п. 7.1).
    os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "0")
    from ..winapp import set_app_id
    set_app_id("Screen")
    from PySide6.QtWidgets import QApplication             # QApplication — ради значка в трее и окна запуска
    app = QApplication(sys.argv[:1])
    app.setQuitOnLastWindowClosed(False)                   # окна закрыли — экран живёт в трее
    from PySide6.QtGui import QIcon
    _ico = Path(__file__).resolve().parent.parent / "screen" / "assets" / "icons" / "screen.png"
    if _ico.exists():
        app.setWindowIcon(QIcon(str(_ico)))
    app.setApplicationName("LIMIT Экран")

    launch = None
    if a.mode is None and not a.demo:                      # окно запуска: что показывать и где
        from . import launcher as L
        if a.start:
            _wait_port(8094)                               # перезапуск из трея: старый Экран ещё закрывается
            launch = L.remembered(base, a.type, len(app.screens()))
        else:
            launch = L.Launcher(base, a.type, allow_auto=not _screen_running()).run()
            if launch is None:
                return
        la = L.to_args(launch, [(s.geometry().x(), s.geometry().y(), s.geometry().width(), s.geometry().height())
                                for s in app.screens()])
        a.mode, a.layout, a.geometry, a.monitor, a.preview = (la["mode"], la["layout"], la["geometry"],
                                                              la["monitor"], la["preview"])
        if la["home"] and a.home is None:
            home = base / la["home"]
            (home / "logs").mkdir(parents=True, exist_ok=True)
        log.info("окно запуска: %s", launch)
    a.mode = a.mode or "full"
    from .app import ScreenApp

    # настройки, которые меняет Контроллер (Сборщик, имя), живут рядом с программой
    settings_path = home / "screen_settings.json"
    try:
        settings = json.loads(settings_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        settings = {}
    host = socket.gethostname()
    was = settings.get("host")
    if was is None and " · " in str(settings.get("name", "")):
        was = str(settings["name"]).split(" · ")[0]          # файл до v0.9.72: имя «ПК · режим»
    if was not in (None, host):
        # папку Экрана скопировали с другого компьютера: свой id и своё имя, иначе экраны
        # сливаются в Контроллере в один (и имя чужого ноутбука)
        settings = {k: v for k, v in settings.items() if k in ("collector", "ruler", "preview_on_top", "flags", "size")}
    if not settings.get("id"):
        settings["id"] = uuid.uuid4().hex[:12]
    settings["host"] = host
    name = a.name or settings.get("name") or f"{host} · {a.mode}"
    collector = a.collector or settings.get("collector") or "ws://127.0.0.1:8092"
    if a.collector:
        collector = a.collector if a.collector.startswith("ws") else f"ws://{a.collector}"
        if ":" not in collector.split("//", 1)[1]:
            collector += ":8092"

    def save(**kw):
        settings.update({k: v for k, v in kw.items() if v is not None})
        try:
            settings_path.write_text(json.dumps(settings, ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError:
            log.warning("не удалось сохранить %s", settings_path)

    save(name=name)
    # в демо на одном ПК бывает два экрана — каждому свой свободный порт
    control_port = None if a.control_port < 0 else (0 if a.demo else a.control_port)
    if control_port:
        control_port = free_port(control_port)     # второй экран на этом же ПК — следующий свободный

    from ..licence import Guard
    scr = ScreenApp(app, url=collector, mode=a.mode, layout=a.layout, monitor=a.monitor,
              geometry=a.geometry, background=a.background, preview=a.preview, demo=a.demo,
              control_port=control_port, ident={"id": settings["id"], "name": name, "group": settings.get("group", "")},
              on_settings=save, cache_dir=home / "cache", schedule_items=settings.get("schedule"),
              program=settings.get("program"), profile=settings.get("profile", ""),
              profiles=settings.get("profiles") or {}, pv_on_top=settings.get("preview_on_top", True),
              licence=Guard(home), ruler=settings.get("ruler"), flags=settings.get("flags", True), size=settings.get("size", ""))
    scr.launch = launch
    tray = _tray(app, scr, name, base)
    scr.tray = tray
    sys.exit(app.exec())


def _screen_running(port: int = 8094) -> bool:
    """На этом компьютере уже открыт Экран (его порт для Контроллера занят) — второй сам не запускаем."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("0.0.0.0", port))
        return False
    except OSError:
        return True
    finally:
        s.close()


def _wait_port(port: int, sec: float = 4.0) -> None:
    import time
    end = time.time() + sec
    while _screen_running(port) and time.time() < end:
        time.sleep(0.2)


def restart(launch: dict) -> None:
    """Новый Экран с выбором из окна запуска, этот — закрыть."""
    from PySide6.QtCore import QProcess
    from PySide6.QtWidgets import QApplication
    args = ["--start", "--type", launch["type"]]
    if getattr(sys, "frozen", False):
        QProcess.startDetached(sys.executable, args)
    else:
        QProcess.startDetached(sys.executable, ["-m", "limit_arena.screen", *args])
    QApplication.instance().quit()


def _tray(app, scr, name: str, base: Path | None = None):
    """Значок в трее: Экран запущен, даже если табло свёрнуто (Alt+F4) или на другом мониторе.
    Меню: Показать / свернуть табло · Показать мини-окно · Настройки запуска… · Закрыть Экран."""
    from PySide6.QtWidgets import QMenu, QSystemTrayIcon
    if not QSystemTrayIcon.isSystemTrayAvailable():
        app.setQuitOnLastWindowClosed(True)
        return None
    tray = QSystemTrayIcon(app.windowIcon(), app)
    tray.setToolTip(f"LIMIT Экран · {name}")
    menu = QMenu()
    act = menu.addAction("Свернуть табло", scr.toggle_out)
    menu.aboutToShow.connect(lambda: act.setText("Свернуть табло" if scr.out_shown() else "Показать табло"))
    menu.addAction("Показать мини-окно", scr.show_mini)

    def settings():
        from . import launcher as L
        cur = getattr(scr, "launch", None)
        got = L.Launcher(base or home_dir(), cur["type"] if cur else None, cfg=cur, allow_auto=False, restart=True).run()
        if got is not None:
            restart(got)
    menu.addAction("Настройки запуска…", settings)
    menu.addSeparator()
    menu.addAction("Закрыть Экран", scr.ask_quit)
    tray.setContextMenu(menu)
    tray.activated.connect(lambda reason: scr.show_all() if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick) else None)
    tray.show()
    tray._menu = menu
    return tray


if __name__ == "__main__":
    main()
