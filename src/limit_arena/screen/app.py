"""Окно экрана LIMIT Арена: три режима и предпросмотр (ТЗ п. 7.1).

  full    — весь экран на выбранном мониторе;
  led     — окно ровно X, Y, W, H в пикселях устройства (LED-табло, 2-й экран);
  overlay — прозрачное окно поверх всех, клики проходят насквозь, без панели задач;
  window  — обычное окно с рамкой (демо и проверка на ноутбуке без 2-го монитора).

Масштабирование Windows (125 %, 150 %) отключено до запуска Qt, поэтому
координаты и размеры — настоящие пиксели. Положение проверяется раз в 2 с:
окно возвращается на свой монитор, если Windows перенумеровала мониторы
(например, после закрытия крышки ноутбука).
"""
from __future__ import annotations

import logging
import queue
import time

from PySide6.QtCore import QRect, Qt, QTimer
from PySide6.QtGui import QWindow, QGuiApplication

from .bridge import ScreenView, make_view
from .client import CollectorClient
from .model import ScreenModel
from .power import keep_awake

log = logging.getLogger("screen")


class ScreenApp:
    def __init__(self, app: QGuiApplication, *, url: str, mode: str, layout: str,
                 monitor: str | None, geometry: tuple[int, int, int, int] | None,
                 background: str, preview: bool | None, demo: str | None,
                 control_port: int | None = None, ident=None, on_settings=None,
                 cache_dir=None, schedule_items=None) -> None:
        self.app = app
        self.ident = ident or {}                    # {"id", "name", "group"} — для Контроллера
        self.on_settings = on_settings or (lambda **kw: None)
        from . import schedule as _sch
        self._sch = _sch
        self.schedule = _sch.clean(schedule_items or [])
        self._sch_done = ""                          # первым тиком применится последнее прошедшее событие
        self._sch_pending = None
        self.mode = mode
        self.monitor = monitor
        self.geometry = geometry
        self.model = ScreenModel()
        self.sv = ScreenView()
        self.client = CollectorClient(url, demo=demo, control_port=control_port, cache_dir=cache_dir,
                                      info=lambda: {"id": self.ident.get("id", ""),
                                                    "name": self.ident.get("name", ""),
                                                    "group": self.ident.get("group", ""),
                                                    "mode": self.mode, "schedule": self.schedule})
        self.screen_id: str | None = None
        self._full_once = False

        if layout == "auto":
            w, h = (geometry[2], geometry[3]) if geometry else (16, 9)
            layout = "compact" if (h <= 240 and w / max(h, 1) < 3) else "standard"
        self.layout = layout

        self.out = make_view(self.sv, layout, background, transparent=(mode == "overlay"), media_dir=cache_dir)
        self.out.setTitle("LIMIT Экран")
        flags = Qt.Window if mode == "window" else Qt.FramelessWindowHint
        if mode in ("led", "overlay"):
            flags |= Qt.WindowStaysOnTopHint | Qt.Tool
        if mode == "overlay":
            flags |= Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus
        self.out.setFlags(flags)

        target = self._target_screen()
        self.screen_id = self._screen_key(target)
        if preview is None:
            preview = target is not QGuiApplication.primaryScreen() and mode not in ("overlay", "window")
        self.pv = None
        if preview:
            self.pv = make_view(self.sv, layout, background, media_dir=cache_dir)
            self.pv.setTitle("LIMIT Экран — предпросмотр")
            base_w, base_h = (336, 168) if layout == "compact" else (1920, 1080)
            k = 640 / base_w if layout == "compact" else 0.4
            self.pv.resize(int(base_w * k), int(base_h * k))
            self.pv.setScreen(QGuiApplication.primaryScreen())
            self.pv.show()

        self._place()
        app.screenAdded.connect(lambda *_: self._place())
        app.screenRemoved.connect(lambda *_: self._place())

        self.pump = QTimer(interval=100, timeout=self._pump)      # сообщения от Сборщика
        self.pump.start()
        self.guard = QTimer(interval=2000, timeout=self._place)   # положение окна
        self.guard.start()
        self.client.start()
        log.info("screen: mode=%s layout=%s monitor=%s geometry=%s keep_awake=%s",
                 mode, layout, monitor, geometry, keep_awake())

    # ---------- мониторы ----------
    @staticmethod
    def _screen_key(s) -> str:
        return f"{s.manufacturer()}|{s.model()}|{s.serialNumber()}|{s.name()}"

    def _target_screen(self):
        screens = QGuiApplication.screens()
        if self.screen_id:                                  # тот же монитор по ID
            for s in screens:
                if self._screen_key(s) == self.screen_id:
                    return s
        if self.monitor:
            if self.monitor.isdigit() and 1 <= int(self.monitor) <= len(screens):
                return screens[int(self.monitor) - 1]
            for s in screens:
                if self.monitor.lower() in self._screen_key(s).lower():
                    return s
        if self.mode == "full" and len(screens) > 1:        # по умолчанию — второй монитор
            prim = QGuiApplication.primaryScreen()
            return next(s for s in screens if s is not prim)
        return QGuiApplication.primaryScreen()

    def _place(self) -> None:
        s = self._target_screen()
        if self.mode == "window":
            if not self.out.isVisible():
                base = (672, 336) if self.layout == "compact" else (960, 540)
                self.out.resize(*base)
                self.out.show()
            return
        if self.mode == "full":
            # пользователь сам свернул в окно (F11 / Esc / двойной щелчок) — не мешаем
            if self._full_once and self.out.visibility() == QWindow.Windowed:
                return
            self._full_once = True
            if self.out.screen() is not s or self.out.geometry() != s.geometry():
                self.out.setScreen(s)
                self.out.setGeometry(s.geometry())
                self.out.showFullScreen()
        else:
            x, y, w, h = self.geometry or (0, 0, 336, 168)
            rect = QRect(x, y, w, h)
            if self.out.geometry() != rect or not self.out.isVisible():
                self.out.setGeometry(rect)
                self.out.show()

    # ---------- данные ----------
    def _pump(self) -> None:
        changed = False
        while True:
            try:
                msg = self.client.inbox.get_nowait()
            except queue.Empty:
                break
            if msg.get("type") == "_connected":
                self.model.connected = msg["value"]
            elif msg.get("type") == "_control":
                self._control(msg)
            else:
                self.model.apply(msg)
            changed = True
        self._tick_schedule()
        view = self.model.view(now=time.time())       # часы «встают» по таймауту и без новых кадров
        # Контроллеру — что показано сейчас (тот же кадр рисуется у него в предпросмотре)
        self.client.status = {"view": view, "connected": self.model.connected, "node": self.model.node,
                              "kind": self.model.kind, "override": (self.model.override or {}).get("widget", "")}
        if view.get("mode") != self.sv.get_data().get("mode"):
            log.info("screen shows: %s", view.get("mode"))
        self.sv.set_data(view)
        if self.pv is not None and changed:
            state = "на связи" if self.model.connected else "нет связи со Сборщиком"
            self.pv.setTitle(f"LIMIT Экран — предпросмотр · {self.model.node or '—'} · {state}")

    # ---------- команды Контроллера ----------
    def _control(self, msg: dict) -> None:
        cmd = msg.get("cmd")
        if cmd == "show":
            w = str(msg.get("widget") or "live")
            log.info("controller: show %s", w)
            self.model.command(w, str(msg.get("text") or ""), now=time.time())
        elif cmd == "name" and msg.get("name"):
            self.ident["name"] = str(msg["name"])[:40]
            self.on_settings(name=self.ident["name"])
        elif cmd == "group":
            self.ident["group"] = str(msg.get("group") or "")[:30]
            self.on_settings(group=self.ident["group"])
        elif cmd == "schedule":
            self.schedule = self._sch.clean(msg.get("items"))
            self._sch_done = f"{time.strftime('%Y-%m-%d')} {time.strftime('%H:%M')}"   # новое — с текущей минуты
            self._sch_pending = None
            self.on_settings(schedule=self.schedule)
            log.info("schedule: %d items", len(self.schedule))
        elif cmd == "collector":
            self.on_settings(collector=msg.get("url"))

    def _tick_schedule(self) -> None:
        import datetime as dt
        item, key = self._sch.due(self.schedule, dt.datetime.now(), self._sch_done)
        if item is not None:
            self._sch_done = key
            self._sch_pending = item
        it = self._sch_pending
        if it is None or self.model.live_busy():          # забег / попытка — ждём (ТЗ п. 6.10)
            return
        self._sch_pending = None
        log.info("schedule %s: %s", it["at"], it["widget"])
        self.model.command(it["widget"], it.get("name") if it["widget"] == "media" else it.get("text", ""),
                           now=time.time())
