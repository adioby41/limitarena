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

from PySide6.QtCore import QEvent, QObject, QRect, Qt, QTimer
from PySide6.QtGui import QWindow, QGuiApplication

from .bridge import ScreenView, make_view
from .client import CollectorClient
from .model import ScreenModel
from .power import keep_awake

# обычное окно Windows с заголовком: перетащить, свернуть, развернуть, закрыть (явно — иначе бывает без рамки)
_DECORATED = (Qt.Window | Qt.WindowTitleHint | Qt.WindowSystemMenuHint | Qt.WindowMinMaxButtonsHint
              | Qt.WindowCloseButtonHint)
log = logging.getLogger("screen")


class _KeyFilter(QObject):
    """Клавиша T в окне предпросмотра — поверх окон / обычное окно."""
    def __init__(self, cb) -> None:
        super().__init__()
        self.cb = cb

    def eventFilter(self, obj, ev) -> bool:
        if ev.type() == QEvent.KeyPress and ev.key() in (Qt.Key_T, 1045):   # T и русская Е на той же клавише
            self.cb()
            return True
        return False


class _CloseFilter(QObject):
    """Закрытие окна табло (Alt+F4, крестик) — не сразу: сначала спросить."""
    def __init__(self, cb) -> None:
        super().__init__()
        self.cb = cb

    def eventFilter(self, obj, ev) -> bool:
        if ev.type() == QEvent.Close:
            ev.ignore()
            QTimer.singleShot(0, self.cb)
            return True
        return False


def _ver() -> str:
    from .. import __version__
    return __version__


class ScreenApp:
    def __init__(self, app: QGuiApplication, *, url: str, mode: str, layout: str,
                 monitor: str | None, geometry: tuple[int, int, int, int] | None,
                 background: str, preview: bool | None, demo: str | None,
                 control_port: int | None = None, ident=None, on_settings=None,
                 cache_dir=None, schedule_items=None, program=None,
                 profile: str = "", profiles: dict | None = None, pv_on_top: bool = True,
                 licence=None, ruler: dict | None = None, flags: bool = True, size: str = "") -> None:
        self.show_flags = flags                    # флаги/плашки команд рядом с фамилией
        self.size = size                           # тип из Контроллера: big — большие шаблоны (таблицы на весь экран)
        self.ruler: dict = dict(ruler or {})       # линейка: records {вид: {mark, who, label}}, from, to, flip
        # ключ (licence.Guard): без действующего экран показывает только «нет ключа»; None — без проверки (тесты)
        self.licence = licence
        self._lic_ok = licence.check() if licence is not None else True
        self._lic_at = time.time()
        # мероприятие: у каждого свои программа и расписание экрана (хранятся в настройках экрана)
        self.profile = profile or ""
        self.profiles: dict = dict(profiles or {})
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
        from .program import Program
        from . import tables as _tables
        self._tables = _tables
        prog = program or {}
        self.program = Program(prog.get("main"), prog.get("queue"), prog.get("loop", False))
        self.sources: dict[str, ScreenModel] = {}         # другие Сборщики (для таблиц в очереди)
        self.sv = ScreenView()
        self.client = CollectorClient(url, demo=demo, control_port=control_port, cache_dir=cache_dir,
                                      info=lambda: {"id": self.ident.get("id", ""),
                                                    "name": self.ident.get("name", ""),
                                                    "group": self.ident.get("group", ""),
                                                    "mode": self.mode, "schedule": self.schedule,
                                                    "layout": self.layout, "profile": self.profile,
                                                    "version": _ver()})
        for it in self.program.queue + [self.program.main]:
            if it.get("src"):
                self._model_for(it["src"])
        self.screen_id: str | None = None
        self._full_once = False

        if layout == "auto":
            w, h = (geometry[2], geometry[3]) if geometry else (16, 9)
            ratio = w / max(h, 1)
            # 4–5 табло сектора в ряд (1344×168, 1680×168) — линейка вдоль ямы
            layout = "ruler" if ratio >= 5 else ("compact" if (h <= 240 and ratio < 3) else "standard")
        self.layout = layout

        self.out = make_view(self.sv, layout, background, transparent=(mode == "overlay"), media_dir=cache_dir)
        self.out.setTitle(f"LIMIT Экран v{_ver()}")
        flags = _DECORATED if mode == "window" else Qt.FramelessWindowHint
        if mode in ("led", "overlay"):
            flags |= Qt.WindowStaysOnTopHint | Qt.Tool
        if mode == "overlay":
            flags |= Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus
        self.out.setFlags(flags)
        self.out.visibilityChanged.connect(self._vis_changed)

        target = self._target_screen()
        self.screen_id = self._screen_key(target)
        if preview is None:
            preview = target is not QGuiApplication.primaryScreen() and mode not in ("overlay", "window")
        self.pv = None
        self.pv_on_top = bool(pv_on_top)
        self._background, self._cache_dir = background, cache_dir
        if preview:
            self._make_pv()
        # Alt+F4 на табло — спросить (табло погаснет); «Свернуть в трей» — окно само не возвращается
        self.out_hidden = False
        self._close_filter = _CloseFilter(self._on_out_close)
        self.out.installEventFilter(self._close_filter)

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

    # ---------- предпросмотр (мини-окно с живой копией табло) ----------
    def _make_pv(self) -> None:
        layout = self.layout
        self.pv = make_view(self.sv, layout, self._background, media_dir=self._cache_dir)
        self.pv.setTitle(f"LIMIT Экран v{_ver()} — предпросмотр")
        base_w, base_h = {"compact": (336, 168), "ruler": (1680, 168)}.get(layout, (1920, 1080))
        k = {"compact": 640 / 336, "ruler": 0.6}.get(layout, 0.4)
        self.pv.resize(int(base_w * k), int(base_h * k))
        self.pv.setScreen(QGuiApplication.primaryScreen())
        # поверх остальных окон (клавиша T в окне — вкл/выкл, выбор запоминается)
        self._apply_pv_flags()
        self._pv_filter = _KeyFilter(self._toggle_pv_on_top)
        self.pv.installEventFilter(self._pv_filter)
        self.pv.show()
        from ..winapp import exe_icon
        exe_icon(self.pv)

    def show_mini(self) -> None:
        if self.pv is None:
            self._make_pv()
        self.pv.show()
        self.pv.raise_()
        self.pv.requestActivate()

    # ---------- табло: свернуть в трей / закрыть ----------
    def out_shown(self) -> bool:
        return not self.out_hidden and self.out.isVisible()

    def toggle_out(self) -> None:
        if self.out_shown():
            self.out_hidden = True
            self.out.hide()
            log.info("табло свёрнуто в трей")
        else:
            self.out_hidden = False
            self._full_once = False
            self._place()
            self.out.show()
            self.out.raise_()
            log.info("табло показано")

    def show_all(self) -> None:
        if self.out_hidden:
            self.toggle_out()
        if self.pv is not None:
            self.show_mini()

    def ask_quit(self) -> None:
        from PySide6.QtWidgets import QMessageBox
        box = QMessageBox()
        box.setWindowTitle("LIMIT Экран")
        box.setText("Закрыть Экран? Табло погаснет.")
        box.setWindowFlags(box.windowFlags() | Qt.WindowStaysOnTopHint)
        box.addButton("Отмена", QMessageBox.RejectRole)
        yes = box.addButton("Закрыть", QMessageBox.DestructiveRole)
        box.exec()
        if box.clickedButton() is yes:
            log.info("Экран закрыт из трея")
            self.app.quit()

    def _on_out_close(self) -> None:
        """Alt+F4 / крестик на табло: Отмена · Свернуть в трей · Закрыть."""
        from PySide6.QtWidgets import QMessageBox
        box = QMessageBox()
        box.setWindowTitle("LIMIT Экран")
        box.setText("Закрыть Экран? Табло погаснет.")
        box.setInformativeText("«Свернуть в трей» — табло спрячется, Экран продолжит работать; вернуть — значок в трее.")
        box.setWindowFlags(box.windowFlags() | Qt.WindowStaysOnTopHint)
        cancel = box.addButton("Отмена", QMessageBox.RejectRole)
        tray = box.addButton("Свернуть в трей", QMessageBox.ActionRole)
        close = box.addButton("Закрыть", QMessageBox.DestructiveRole)
        box.setDefaultButton(cancel)
        box.exec()
        b = box.clickedButton()
        if b is tray:
            self.out_hidden = True
            self.out.hide()
            log.info("табло свёрнуто в трей (Alt+F4)")
        elif b is close:
            log.info("Экран закрыт (Alt+F4)")
            self.app.quit()

    def _apply_pv_flags(self) -> None:
        f = _DECORATED | (Qt.WindowStaysOnTopHint if self.pv_on_top else Qt.Widget)
        self.pv.setFlags(f)
        state = "поверх окон" if self.pv_on_top else "обычное окно"
        self.pv.setTitle(f"LIMIT Экран v{_ver()} — предпросмотр · {state} (T)")

    def _toggle_pv_on_top(self) -> None:
        self.pv_on_top = not self.pv_on_top
        visible = self.pv.isVisible()
        self._apply_pv_flags()
        if visible:
            self.pv.show()
        self.on_settings(preview_on_top=self.pv_on_top)
        log.info("предпросмотр: %s", "поверх окон" if self.pv_on_top else "обычное окно")

    # ---------- полный экран <-> окно ----------
    def _vis_changed(self, v) -> None:
        """Полноэкранный Экран вышел в окно (Esc / F11 / двойной щелчок): обычная рамка с заголовком,
        чтобы окно можно было двигать, и по центру монитора, а не крошечное внизу."""
        if self.mode == "full" and v == QWindow.Windowed and (self.out.flags() & Qt.FramelessWindowHint):
            QTimer.singleShot(0, self._to_window)

    def _to_window(self) -> None:
        s = self.out.screen() or QGuiApplication.primaryScreen()
        g = s.availableGeometry()
        base = {"compact": (672, 336), "ruler": (1344, 134)}.get(self.layout, (960, 540))
        w, h = min(base[0], g.width() - 40), min(base[1], g.height() - 80)
        self.out.setFlags(_DECORATED)
        self.out.setGeometry(QRect(g.x() + (g.width() - w) // 2, g.y() + (g.height() - h) // 2, w, h))
        self.out.showNormal()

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
        if getattr(self, "out_hidden", False):           # свернули в трей — окно само не возвращается
            return
        s = self._target_screen()
        if self.mode == "window":
            if not self.out.isVisible():
                base = {"compact": (672, 336), "ruler": (1344, 134)}.get(self.layout, (960, 540))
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
            src = msg.pop("_src", None) if isinstance(msg, dict) else None
            if src:
                m = self.sources.setdefault(src, ScreenModel())
                if msg.get("type") == "_connected":
                    m.connected = msg["value"]
                else:
                    m.apply(msg)
                continue
            if msg.get("type") == "_connected":
                self.model.connected = msg["value"]
            elif msg.get("type") == "_control":
                self._control(msg)
            else:
                self.model.apply(msg)
            changed = True
        self._tick_schedule()
        now = time.time()
        view = self.model.view(now=now)               # часы «встают» по таймауту и без новых кадров
        origin = "live"
        if not self.model.override:                   # Победитель/Топ-3/Текст… из Контроллера важнее программы
            busy = self.model.attention(now)
            pv, origin = self.program.current(now, busy, self._render)
            if pv is not None:
                view = {**pv, "connected": self.model.connected}
            elif self.layout == "ruler":
                from .tables import ruler_view
                rv = ruler_view(self.model, self.ruler.get("records"), self.ruler)
                view = {**rv, "connected": self.model.connected}
            elif self._is_big() and view.get("mode") in ("start", "results", "clock", "chase", "field"):
                big = self._big_live(view)             # большой экран: забег / сектор целиком таблицей
                if big is not None:
                    view = {**big, "connected": self.model.connected}
        if self.licence is not None:
            if now - self._lic_at > 60:                 # ключ на сегодня: раз в минуту (полночь, конец срока)
                self._lic_at, self._lic_ok = now, self.licence.check()
            self.client.licence_code = self.licence.code if self._lic_ok else ""
            if not self._lic_ok:
                view = {"mode": "text", "text": f"LIMIT Арена — {self.licence.error.lower()}",
                        "connected": self.model.connected}
        if not self.show_flags:                         # «Флаги команд» выключены в Контроллере
            view = _no_flags(view)
        # не добавлен в Контроллер — на заставке крупно свой адрес (ввести в Контроллере вручную)
        view = dict(view, controlled=bool(self.client._controllers), ip=self._my_addr())
        # Контроллеру — что показано сейчас (тот же кадр рисуется у него в предпросмотре)
        self.client.status = {"locked": not self._lic_ok, "flags": self.show_flags, "size": self.size,
                              "ruler": {k: self.ruler.get(k) for k in ("from", "to", "from3", "to3", "flip", "bg")}
                              if self.layout == "ruler" else {},"view": view, "connected": self.model.connected, "node": self.model.node,
                              "kind": self.model.kind,
                              "override": "item" if origin == "pin" else (self.model.override or {}).get("widget", ""),
                              "origin": origin, "program": self.program.state(),
                              # идёт вид (забег, попытка) — Контроллер предупредит, прежде чем перебить
                              "busy": self.model.attention(now),
                              "sources": sorted(self.sources)}
        if view.get("mode") != self.sv.get_data().get("mode"):
            log.info("screen shows: %s", view.get("mode"))
        self.sv.set_data(view)
        if self.pv is not None and changed:
            state = "на связи" if self.model.connected else "нет связи со Сборщиком"
            top = "поверх окон" if self.pv_on_top else "обычное окно"
            self.pv.setTitle(f"LIMIT Экран v{_ver()} — {self.model.node or '—'} · {state} · {top} (T)")

    def _my_addr(self) -> str:
        now = time.time()
        if now - getattr(self, "_addr_at", 0) > 15:
            from ..net.discovery import ip_rank, local_ipv4
            ips = sorted(local_ipv4(), key=ip_rank)
            port = self.client.control_port
            self._addr = (ips[0] if ips else "") + (f":{port}" if ips and port and port != 8094 else "")
            self._addr_at = now
        return self._addr

    # ---------- программа: таблицы, слайдер, очередь ----------
    def _model_for(self, src: str | None) -> ScreenModel | None:
        if not src or src == self.client.url:
            return self.model
        if src not in self.sources:
            self.sources[src] = ScreenModel()
            self.client.add_source(src)
        return self.sources[src]

    def _render(self, it: dict) -> dict | None:
        w = it.get("what")
        if w == "live":
            return None
        if w == "logo":
            return {"mode": "idle", "timeOfDay": ""}
        if w == "blank":
            return {"mode": "blank"}
        if w == "text":
            return {"mode": "text", "text": it.get("text", "")}
        if w == "media":
            name = it.get("name", "")
            kind = "video" if name.lower().rsplit(".", 1)[-1] in ("mp4", "mov", "m4v", "webm", "avi", "mkv", "wmv") else "image"
            return {"mode": "media", "media": name, "mediaKind": kind}
        if w == "intro":
            return self._intro_view(it)
        if w == "slider":
            return {"mode": "slider", "items": it.get("items") or [], "sec": it.get("sec") or 6} if it.get("items") else None
        v = self._tables.build(it, self._model_for(it.get("src")))
        return v if v and v.get("rows") else None

    def _intro_view(self, it: dict) -> dict | None:
        """Представление: шаг −1 — заставка вида, 0…n−1 — спортсмены, n — общий список."""
        lst = self._tables.intro_list(self._model_for(it.get("src")), it.get("event_no"), it.get("round"), it.get("heat"))
        if not lst:
            return None
        ath, extra = lst["athletes"], it.get("extra") or {}
        n = len(ath)
        step = max(-1, min(int(it.get("step", -1)), n))
        base = {"mode": "intro", "title": lst["title"], "subtitle": lst["subtitle"], "count": n,
                "runKind": lst["kind"], "step": step}
        if step < 0:
            return {**base, "stage": "title"}
        if step < n:
            a = ath[step]
            return {**base, "stage": "athlete", "index": step + 1, **a, **(extra.get(a["bib"]) or {})}
        rows = [{**a, "place": "", "lane": a["order"], **{k: (extra.get(a["bib"]) or {}).get(k, "") for k in ("pb", "sb")}}
                for a in ath]
        cols = [{"key": "lane", "label": "ДОР" if lst["kind"] == "finish" else "№", "w": 7, "align": "center"},
                {"key": "name", "label": "", "w": 45, "kind": "name"},
                {"key": "team", "label": "", "w": 14, "kind": "team"},
                {"key": "pb", "label": "PB", "w": 14, "align": "right"},
                {"key": "sb", "label": "SB", "w": 14, "align": "right"}]
        for r in rows:
            r["initial"] = r.get("firstname", "")
            r["team"] = r.get("flagLabel") or r.get("team", "")
        return {"mode": "table", "title": lst["title"], "subtitle": (lst["subtitle"] + " · Участники").strip(" ·"),
                "columns": cols, "rows": rows}

    def _is_big(self) -> bool:
        return self.size == "big" or (self.layout == "big" and self.size != "small")

    def _big_heat(self) -> dict | None:
        cur = (self.model.data or {}).get("current") or {}
        k = cur.get("key")
        if not k:
            return None
        return self._tables.heat_table(self.model, k[0], k[1], k[2])

    def _big_live(self, view: dict) -> dict | None:
        """Большой экран: живой забег — таблица забега (+ бегущее время в шапке), сектор — таблица вида
        (+ кто сейчас в секторе)."""
        mode = view.get("mode")
        if mode == "field":
            card = (self.model.data or {}).get("card") or {}
            k = card.get("key")
            t = self._tables.field_table(self.model, k[0], k[1]) if k else None
            if t is None:
                return None
            now = view.get("surname") or ""
            if now:
                what = f"попытка {view['attempt']}" if view.get("attempt") else ""
                if view.get("height"):
                    what = f"высота {view['height']}"
                res = view.get("result") or ""
                t = dict(t, subtitle=f"Сейчас: {now}" + (f" · {what}" if what else "") + (f" · {res}" if res else ""))
            return t
        if mode == "finish":
            return None                        # победитель с результатом 10 с — тот же шаблон, что на табло
        t = self._big_heat()
        if t is None:
            return None
        # стартовые — по 8 строк, результаты — по 10; бегущее время на большом экране не нужно
        return dict(t, per=8, scroll=True)       # 8 строк; больше — плавно катится вниз

    # ---------- команды Контроллера ----------
    def _control(self, msg: dict) -> None:
        cmd = msg.get("cmd")
        if cmd == "licence":                   # ключ от Контроллера
            if self.licence is not None and self.licence.apply(str(msg.get("code", ""))):
                self._lic_ok, self._lic_at = True, time.time()
                log.info("licence: %s", self.licence.status())
            return
        if cmd == "show" and msg.get("widget") == "item":
            from .program import clean_item
            self.program.pin = clean_item(msg.get("item"))
            if self.program.pin and self.program.pin.get("src"):
                self._model_for(self.program.pin["src"])
            self.model.command("live", "", now=time.time())
            log.info("controller: show item %s", (self.program.pin or {}).get("what"))
        elif cmd == "intro":                   # листание представления с Контроллера / телефона
            p = self.program.pin
            if p and p.get("what") == "intro":
                lst = self._tables.intro_list(self._model_for(p.get("src")), p.get("event_no"), p.get("round"), p.get("heat"))
                n = len(lst["athletes"]) if lst else 0
                st, step = int(p.get("step", -1)), msg.get("step")
                st = {"next": st + 1, "prev": st - 1, "list": n, "first": -1}.get(step, st)
                p["step"] = max(-1, min(st, n))
                log.info("представление: шаг %d из %d", p["step"], n)
        elif cmd == "ruler":                   # линейка: рекорды по видам, шкала ямы
            for k in ("records", "from", "to", "from3", "to3", "flip", "bg"):
                if k in msg:
                    self.ruler[k] = msg[k]
            self.on_settings(ruler=self.ruler)
        elif cmd == "size":                    # тип экрана из Контроллера: big | small
            self.size = str(msg.get("size") or "")
            self.on_settings(size=self.size)
        elif cmd == "flags":                   # флаги команд: показывать или нет
            self.show_flags = bool(msg.get("show", True))
            self.on_settings(flags=self.show_flags)
        elif cmd == "queue":                   # очередь: пауза / пропустить пункт
            op = msg.get("op")
            if op == "pause":
                self.program.paused = True
            elif op == "skip":
                self.program.skip()
            log.info("controller: очередь %s", op)
        elif cmd == "resume":
            self.program.paused = False
            log.info("controller: программа продолжается")
        elif cmd == "show":
            w = str(msg.get("widget") or "live")
            log.info("controller: show %s", w)
            self.program.pin = None
            if w == "live":                   # Live — живые результаты; программа ждёт «Продолжить»
                self.program.paused = bool(self.program.queue) or self.program.main.get("what") != "live"
            self.model.command(w, str(msg.get("text") or ""), now=time.time())
        elif cmd == "profile":
            new = str(msg.get("name") or "")
            if new != self.profile:
                self.profiles[self.profile] = {"program": {"main": self.program.main, "queue": self.program.queue,
                                                           "loop": self.program.loop}, "schedule": self.schedule}
                saved = self.profiles.get(new) or {}
                prog = saved.get("program") or {}
                self.program.set(prog.get("main") or {"what": "live"}, prog.get("queue") or [], prog.get("loop", False))
                self.program.pin = None
                self.schedule = self._sch.clean(saved.get("schedule") or [])
                self._sch_done = f"{time.strftime('%Y-%m-%d')} {time.strftime('%H:%M')}"
                self._sch_pending = None
                self.profile = new
                self.on_settings(profile=new, profiles=self.profiles, schedule=self.schedule,
                                 program={"main": self.program.main, "queue": self.program.queue,
                                          "loop": self.program.loop})
                log.info("мероприятие: %s", new or "по дням")
        elif cmd == "program":
            self.program.set(msg.get("main"), msg.get("queue"), msg.get("loop"))
            for it in self.program.queue + [self.program.main]:
                if it.get("src"):
                    self._model_for(it["src"])
            self.on_settings(program={"main": self.program.main, "queue": self.program.queue,
                                      "loop": self.program.loop})
            log.info("program: main=%s, queue %d, loop=%s", self.program.main.get("what"),
                     len(self.program.queue), self.program.loop)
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
        if it["widget"] == "item":                         # таблица / слайдер по времени — на свои секунды
            self.program.timed.append(it["item"])
            self.model.command("live", "", now=time.time())
            return
        self.model.command(it["widget"], it.get("name") if it["widget"] == "media" else it.get("text", ""),
                           now=time.time())


def _no_flags(v):
    """Убрать флаги и плашки команд из вида (и из строк таблиц) — фамилиям больше места.
    Таблица большого экрана — без колонки команд (регионов), ширина отходит фамилиям."""
    if isinstance(v, dict):
        if v.get("mode") == "table" and isinstance(v.get("columns"), list):
            cols = v["columns"]
            team = [c for c in cols if c.get("kind") == "team" or c.get("key") == "team"]
            if team:
                extra = sum(c.get("w", 0) for c in team)
                cols = [dict(c, w=c.get("w", 0) + extra) if c.get("kind") == "name" else c
                        for c in cols if c not in team]
                v = dict(v, columns=cols)
        return {k: ("" if k in ("flag", "flagLabel") else _no_flags(x)) for k, x in v.items()}
    if isinstance(v, list):
        return [_no_flags(x) for x in v]
    return v

