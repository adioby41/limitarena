"""Окно Контроллера: экраны в сети, живой предпросмотр каждого и кнопки команд."""
from __future__ import annotations

import json
import logging
import time
import os
from pathlib import Path

from PySide6.QtCore import Property, QObject, QSettings, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QColor
from PySide6.QtQuick import QQuickView

from .core import ControlCore

log = logging.getLogger("control")
HERE = Path(__file__).resolve().parent
SCREEN_ASSETS = HERE.parent / "screen" / "assets"


BIG_GROUP = "Большой экран"      # группа есть всегда: большие экраны входят сами, туда идут рекомендации
SMALL_GROUP = "Маленький экран"  # LED-табло секторов, финиша, линейка — входят сами


class ControlBridge(QObject):
    changed = Signal()

    def __init__(self, core: ControlCore) -> None:
        super().__init__()
        self.core = core
        self.core.show_flags = self.get_flags()
        self.core.portal_key = str(QSettings("LIMIT", "Controller").value("portal_key", "") or "")
        # при открытии — спросить, тот ли ключ (Дима 15.12.2026): до «ОК» ключ Сборщикам не раздаётся
        self.core.portal_confirmed = False
        self._portal_check = {"state": "none", "competition": "", "text": ""}
        if self.core.portal_key:
            self._probe_portal(self.core.portal_key)
        try:
            self.core.sizes = dict(json.loads(QSettings("LIMIT", "Controller").value("screen_sizes", "{}") or "{}"))
        except (ValueError, TypeError):
            self.core.sizes = {}
        self._screens: list = []
        self._collectors: list = []
        self._media: list = []
        self._catalog: list = []
        self._recs: list = []
        self.remote_url = ""                  # пульт для телефона (web.py)
        self.remote_code = ""
        self.web = None
        self.qr_url = ""
        self.window = None
        self._grabs: list = []
        self.shot_timer = QTimer(interval=1000, timeout=self._shoot)
        self.shot_timer.start()
        self.guard = None                     # licence.Guard; None — без проверки (тесты)
        self.on_unlock = None                 # запуск сети Контроллера после ввода ключа
        self.lic_timer = QTimer(interval=2000, timeout=self._check_licence)   # ключ мог прийти с телефона
        self.lic_timer.start()
        self._seen = (-1, None)
        self.timer = QTimer(interval=250, timeout=self._poll)
        self.timer.start()

    def _poll(self) -> None:
        cols = self.core.collectors()
        media = self.core.media_files()
        key = (self.core.version, tuple(c["url"] for c in cols), len(self.core.screens), tuple(media),
               tuple((c.get("portal") or {}).get("text", "") for c in cols))
        if key == self._seen:
            return
        self._seen = key
        self._screens = self._sorted([self._export(s) for s in self.core.snapshot()])
        self._collectors = cols
        self._media = media
        self._catalog = self.core.catalog()
        self._recs = [{**r, "time": time.strftime("%H:%M", time.localtime(r["at"]))} for r in self.core.recs]
        self.changed.emit()

    # ---------- порядок карточек (стрелки ◀ ▶ на карточке; запоминается) ----------
    @staticmethod
    def _okey(s: dict) -> str:
        return str(s.get("id") or s.get("addr") or "")

    def _order(self) -> list:
        from PySide6.QtCore import QSettings
        v = QSettings("LIMIT", "Controller").value("screen_order", [])
        return [str(x) for x in (v if isinstance(v, list) else [v] if v else [])]

    def _sorted(self, screens: list) -> list:
        order = self._order()
        pos = {k: i for i, k in enumerate(order)}
        return sorted(screens, key=lambda x: (pos.get(x["okey"], len(order)), ))

    @Slot(str, int)
    def moveScreen(self, addr: str, delta: int) -> None:
        """Сдвинуть карточку экрана влево (-1) или вправо (+1) среди показанных."""
        from PySide6.QtCore import QSettings
        keys = [x["okey"] for x in self._screens]
        me = next((x["okey"] for x in self._screens if x["addr"] == addr), None)
        if me is None:
            return
        i = keys.index(me)
        j = max(0, min(len(keys) - 1, i + delta))
        keys.insert(j, keys.pop(i))
        rest = [k for k in self._order() if k not in keys]          # экраны, что сейчас не в сети, — не терять
        QSettings("LIMIT", "Controller").setValue("screen_order", keys + rest)
        self._screens = self._sorted(self._screens)
        self.changed.emit()

    def _export(self, s: dict) -> dict:
        return {"addr": s.get("addr", ""), "okey": str(s.get("id") or s.get("addr") or ""),
                "name": s.get("name") or s.get("addr", ""),
                "online": bool(s.get("online")), "collector": s.get("collector", ""),
                "connected": bool(s.get("connected")), "node": s.get("node", ""),
                "kind": s.get("kind", ""), "mode": s.get("mode", ""),
                "override": s.get("override", ""), "view": s.get("view") or {"mode": "idle"},
                "group": s.get("group", ""), "schedule": s.get("schedule") or [],
                "program": s.get("program") or {"main": {"what": "live"}, "queue": [], "loop": False, "pos": -1},
                "origin": s.get("origin", ""), "layout": s.get("layout", ""), "busy": bool(s.get("busy")), "qinfo": s.get("queue_info") or {"state": "none", "text": ""},
                "ruler": s.get("ruler") or {}, "flags": s.get("flags", True), "size": self.core.size_of(s),
                "version": s.get("version", "")}

    def get_screens(self):
        return self._screens

    def get_collectors(self):
        return self._collectors

    def get_groups(self):
        """Группы: созданные кнопкой «+ Группа» и те, что уже стоят у экранов (без повторов по регистру)."""
        out, low = [], set()
        for g in self._saved_groups() + self.core.groups():
            if g and g.lower() not in low:
                low.add(g.lower())
                out.append(g)
        return out

    def _saved_groups(self) -> list:
        from PySide6.QtCore import QSettings
        v = QSettings("LIMIT", "Controller").value("groups", [])
        return [str(x) for x in (v if isinstance(v, list) else [v] if v else [])]

    @Slot(str, result=str)
    def addGroup(self, name: str) -> str:
        """Новая группа (только сверху, у «ГРУППА»). "" — создана, иначе почему нет."""
        from PySide6.QtCore import QSettings
        name = " ".join(name.split())
        if not name:
            return "Введите название"
        if name.lower() in {g.lower() for g in self.get_groups()} | {"большой экран", "маленький экран"}:
            return "Такая группа уже есть"
        QSettings("LIMIT", "Controller").setValue("groups", self._saved_groups() + [name])
        self.changed.emit()
        return ""

    @Slot(str)
    def removeGroup(self, name: str) -> None:
        """Убрать группу: из списка и с экранов, где она стоит («Большой экран» — постоянная)."""
        from PySide6.QtCore import QSettings
        if name in (BIG_GROUP, SMALL_GROUP):
            return
        QSettings("LIMIT", "Controller").setValue("groups", [g for g in self._saved_groups() if g != name])
        for a, st in list(self.core.screens.items()):
            if st.get("group") == name:
                self.setGroup(a, "")
        self.changed.emit()

    def get_media(self):
        return self._media

    media = Property("QVariant", get_media, notify=changed)

    def get_catalog(self):
        return self._catalog

    catalog = Property("QVariant", get_catalog, notify=changed)

    def get_recs(self):
        return self._recs

    recs = Property("QVariant", get_recs, notify=changed)

    def get_remote(self):
        return {"url": self.remote_url, "code": self.remote_code, "qr": self.qr_url}

    def _shoot(self) -> None:
        """Снимки предпросмотров экранов для пульта на телефоне — только пока телефон смотрит."""
        r, w = self.web, self.window
        if r is None or w is None or time.time() - r.last_seen > 5 or not self._grabs == []:
            return
        from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QSize
        root = w.rootObject()
        if root is None:
            return
        def walk(it):                       # делегаты Repeater — только визуальные дети, findChildren их не видит
            for ch in it.childItems():
                yield ch
                yield from walk(ch)
        for item in walk(root):
            name = item.objectName()
            if not name.startswith("preview:") or item.width() < 10:
                continue
            addr = name[8:]
            res = item.grabToImage(QSize(480, 240))
            if res is None:
                continue
            self._grabs.append(res)

            def done(res=res, addr=addr):
                buf = QByteArray()
                b = QBuffer(buf)
                b.open(QIODevice.WriteOnly)
                res.image().save(b, "JPG", 75)
                r.shots[addr] = bytes(buf)
                if res in self._grabs:
                    self._grabs.remove(res)
            res.ready.connect(done)
        QTimer.singleShot(3000, self._grabs.clear)      # не дождались — не зависнуть

    remote = Property("QVariant", get_remote, notify=changed)

    def get_profile(self):
        return self.core.profile

    def get_profiles(self):
        return list(self.core.profile_list)

    profile = Property(str, get_profile, notify=changed)
    profiles = Property("QVariant", get_profiles, notify=changed)

    @Slot(result=str)
    def makeReport(self) -> str:
        """PDF-отчёт о соревновании; путь к файлу или "" (нет Сборщиков на связи)."""
        try:
            p = self.core.make_report()
        except Exception:
            log.exception("отчёт")
            return ""
        return QUrl.fromLocalFile(str(p)).toString() if p else ""

    # ---------- размер карточек (запоминается) ----------
    zoomChanged = Signal()

    def get_zoom(self) -> float:
        from PySide6.QtCore import QSettings
        try:
            return float(QSettings("LIMIT", "Controller").value("ui_zoom", 1.0))
        except (TypeError, ValueError):
            return 1.0

    def set_zoom(self, z: float) -> None:
        from PySide6.QtCore import QSettings
        QSettings("LIMIT", "Controller").setValue("ui_zoom", float(z))
        self.zoomChanged.emit()

    uiZoom = Property(float, get_zoom, set_zoom, notify=zoomChanged)

    # ---------- ключ ----------
    def set_guard(self, guard, on_unlock=None) -> None:
        self.guard, self.on_unlock = guard, on_unlock
        self._check_licence()

    def _check_licence(self) -> None:
        if self.guard is None:
            return
        ok = self.guard.check()
        code = self.guard.code if ok else ""
        if code != self.core.licence_code or self.core.locked == ok:
            self.core.locked = not ok
            self.core.licence_code = code
            self.changed.emit()
        if ok and self.on_unlock is not None:
            cb, self.on_unlock = self.on_unlock, None
            cb()

    def get_locked(self) -> bool:
        return self.guard is not None and self.core.locked

    def get_licence(self) -> str:
        return self.guard.status() if self.guard is not None else ""

    locked = Property(bool, get_locked, notify=changed)
    licence = Property(str, get_licence, notify=changed)

    @Slot(str, result=str)
    def applyKey(self, text: str) -> str:
        """Ключ вставлен или выбран файлом (file:///…): "" — принят, иначе почему нет."""
        if self.guard is None:
            return ""
        if text.startswith("file:"):
            try:
                text = Path(QUrl(text).toLocalFile()).read_text(encoding="utf-8-sig", errors="replace")
            except OSError:
                return "Не удалось прочитать файл"
        ok = self.guard.apply(text)
        self._check_licence()
        self.changed.emit()
        return "" if ok else self.guard.error

    @Slot(result=str)
    def athletesInfo(self) -> str:
        a = getattr(self.core, "athletes", None)
        if a is None:
            return "Папки athletes нет."
        a.refresh()
        return a.summary()

    @Slot(str, result=str)
    def importAthletes(self, url: str) -> str:
        """athletes.zip с портала или athletes.csv — в папку athletes, сразу в работу."""
        a = getattr(self.core, "athletes", None)
        if a is None:
            return "Папки athletes нет."
        try:
            msg = a.import_file(Path(QUrl(url).toLocalFile()))
            self.core.push_records()
            return msg
        except Exception:
            log.exception("спортсмены")
            return "Не удалось загрузить файл."

    @Slot(str)
    def setProfile(self, name: str) -> None:
        self.core.set_profile(name)

    @Slot(str, str, str)
    def recAction(self, rec_id: str, action: str, target: str) -> None:
        """action: show | queue | dismiss; target — экран или group:<имя>."""
        r = next((x for x in self.core.recs if x["id"] == rec_id), None)
        if r is None:
            return
        if action in ("show", "queue"):
            for a in self._targets(target):
                if action == "show":
                    self.core.show_item(a, r["item"])
                else:
                    self.core.queue_add(a, r["item"])
        self.core.dismiss(rec_id)

    def _targets(self, target: str) -> list[str]:
        """адрес экрана или "group:<имя>" ("group:" — все экраны)"""
        return self.core.targets(target[6:]) if target.startswith("group:") else [target]

    # ---- таблицы, слайдер, программа ----
    @Slot(str, str)
    def showItem(self, target: str, item_json: str) -> None:
        from ..screen.program import clean_item
        it = clean_item(json.loads(item_json or "{}"))
        if it:
            for a in self._targets(target):
                self.core.show_item(a, it)

    @Slot(str)
    def showLogos(self, target: str) -> None:
        imgs = [n for n in self.core.media_files() if not n.lower().endswith(
            (".mp4", ".mov", ".m4v", ".webm", ".avi", ".mkv", ".wmv"))]
        if imgs:
            for a in self._targets(target):
                self.core.show_item(a, {"what": "slider", "items": imgs, "sec": 6})

    @Slot(str, str, float)
    def showSlider(self, target: str, names_json: str, sec: float) -> None:
        """Слайдер из выбранных логотипов."""
        names = [n for n in json.loads(names_json or "[]") if n in self.core.media_files()]
        if names:
            for a in self._targets(target):
                self.core.show_item(a, {"what": "slider", "items": names, "sec": max(2.0, float(sec or 6))})

    @Slot(str, str, str, result=str)
    def countdown(self, target: str, title: str, when: str) -> str:
        """Отсчёт до начала вида: when — минуты («5») или время старта («14:30»). "" — запущен."""
        from .web import countdown_at
        try:
            at_ts = countdown_at(when)
        except ValueError:
            return "Минуты (5) или время старта (14:30)"
        self.core.countdown(self._targets(target), title.strip(), at_ts)
        return ""

    @Slot(str, str)
    def startIntro(self, target: str, item_json: str) -> None:
        it = json.loads(item_json or "{}")
        for a in self._targets(target):
            self.core.start_intro(a, it)

    @Slot(str, str)
    def introStep(self, target: str, step: str) -> None:
        for a in self._targets(target):
            self.core.intro_step(a, step)

    @Slot(str)
    def resume(self, target: str) -> None:
        for a in self._targets(target):
            self.core.send(a, {"cmd": "resume"})

    @Slot(str, str, str, str, str, bool, str)
    def setRuler(self, addr: str, lo: str, hi: str, lo3: str, hi3: str, flip: bool, bg: str) -> None:
        def num(x):
            try:
                return float(str(x).replace(",", "."))
            except ValueError:
                return None
        self.core.set_ruler(addr, {"from": num(lo), "to": num(hi), "from3": num(lo3), "to3": num(hi3),
                                   "flip": bool(flip), "bg": bg})

    @Slot(str, bool)
    def setFlags(self, target: str, show: bool) -> None:
        """Флаги команд рядом с фамилией: экран, группа или все."""
        for a in self._targets(target):
            self.core.send(a, {"cmd": "flags", "show": bool(show)})

    def get_flags(self) -> bool:
        v = QSettings("LIMIT", "Controller").value("flags", True)
        return v not in (False, "false", "0", 0)

    @Slot(bool)
    def setFlagsAll(self, show: bool) -> None:
        """Флаги команд — одна настройка на всё соревнование: все экраны, и новые тоже."""
        QSettings("LIMIT", "Controller").setValue("flags", bool(show))
        self.core.show_flags = bool(show)
        self.setFlags("all", show)
        self.changed.emit()

    flagsAll = Property(bool, get_flags, notify=changed)

    def get_portal_key(self) -> str:
        from ..collector.portal import mask
        return mask(self.core.portal_key)

    @Slot(str, result=str)
    def setPortalKey(self, key: str) -> str:
        """Ключ портала БФЛА — один на соревнование; Контроллер отдаёт его всем Сборщикам."""
        key = key.strip()
        if not key:
            return "Вставьте ключ (Ctrl+V) и нажмите «Сохранить и раздать»"
        if not key.upper().startswith("BFLA-") or len(key) > 200:
            return "Ключ портала начинается с BFLA-"
        QSettings("LIMIT", "Controller").setValue("portal_key", key)
        self.core.set_portal_key(key, confirmed=True)        # ввели сами — значит, тот
        self._probe_portal(key)
        self.changed.emit()
        return ""

    @Slot(result=str)
    def portalKeyNote(self) -> str:
        """Что стало с ключом после «Сохранить и раздать» — чтобы было видно, что нажатие сработало."""
        from ..collector.portal import mask
        n = len(self.core.collectors()) + len(self.core.listener.alive("uplink")) if self.core.listener else 0
        where = (f"отправлен Сборщикам: {n}" if n else
                 "Сборщиков в сети пока нет — получат ключ сами, когда включатся")
        return f"Ключ {mask(self.core.portal_key)} сохранён · {where}"

    portalKey = Property(str, get_portal_key, notify=changed)

    # ---------- «Сейчас введён ключ соревнования …» при открытии ----------
    def _probe_portal(self, key: str) -> None:
        import threading
        self._portal_check = {"state": "checking", "competition": "", "text": "узнаю у портала, чей ключ…"}

        def work():
            import asyncio
            from ..collector.portal import probe
            try:
                r = asyncio.run(probe(key))
            except Exception as e:                                   # не повод падать Контроллеру
                r = {"ok": False, "competition": "", "text": f"не удалось проверить: {e}"}
            if key == self.core.portal_key:
                self._portal_check = {"state": "done", **r}
            QTimer.singleShot(0, self.changed.emit)
        threading.Thread(target=work, daemon=True).start()

    def get_portal_ask(self) -> bool:
        return bool(self.core.portal_key) and not self.core.portal_confirmed

    def get_portal_ask_text(self) -> str:
        c = self._portal_check
        if c.get("competition"):
            return f"«{c['competition']}»"
        if c.get("state") == "checking":
            return "проверяю у портала…"
        return c.get("text") or ""

    def get_portal_ask_note(self) -> str:
        c = self._portal_check
        return "" if c.get("competition") or c.get("state") == "checking" else (c.get("text") or "")

    @Slot()
    def confirmPortal(self) -> None:
        """«ОК — работаем с ним»: ключ раздаётся всем Сборщикам, они отправляют данные и берут стартовые."""
        self.core.set_portal_key(self.core.portal_key, confirmed=True)
        from ..collector.portal import mask
        log.info("портал: ключ %s подтверждён (%s)", mask(self.core.portal_key), self._portal_check.get("competition", ""))
        self.changed.emit()

    portalAsk = Property(bool, get_portal_ask, notify=changed)
    portalAskText = Property(str, get_portal_ask_text, notify=changed)
    portalAskNote = Property(str, get_portal_ask_note, notify=changed)

    @Slot(str, str)
    def setSize(self, addr: str, size: str) -> None:
        """Тип экрана в Контроллере: big — «Большой экран», small — «Маленький экран»."""
        st = self.core.screens.get(addr)
        if not st or size not in ("big", "small"):
            return
        self.core.sizes[self._okey(st)] = size
        QSettings("LIMIT", "Controller").setValue("screen_sizes", json.dumps(self.core.sizes))
        self.core.send(addr, {"cmd": "size", "size": size})        # экран сразу переходит на свои шаблоны
        self._seen = None
        self._poll()
        self.changed.emit()

    @Slot(str, str)
    def queueOp(self, target: str, op: str) -> None:
        """Очередь: pause | skip (следующий пункт сразу)."""
        if op in ("pause", "skip"):
            for a in self._targets(target):
                self.core.send(a, {"cmd": "queue", "op": op})

    @Slot(str)
    def stopQueue(self, target: str) -> None:
        """Остановить очередь: пункты убрать, основной экран оставить."""
        for a in self._targets(target):
            prog = (self.core.screens.get(a) or {}).get("program") or {}
            self.core.set_program(a, prog.get("main") or {"what": "live"}, [], bool(prog.get("loop")))

    @Slot(str, str, str, bool)
    def setProgram(self, target: str, main_json: str, queue_json: str, loop: bool) -> None:
        from ..screen.program import clean_item
        main = clean_item(json.loads(main_json or "{}")) or {"what": "live"}
        queue = [x for x in (clean_item(i) for i in json.loads(queue_json or "[]")) if x]
        for a in self._targets(target):
            self.core.set_program(a, main, queue, loop)
    screens = Property("QVariant", get_screens, notify=changed)
    collectors = Property("QVariant", get_collectors, notify=changed)
    groups = Property("QVariant", get_groups, notify=changed)

    # ---- группы: "" — все экраны ----
    @Slot(str, str, str)
    def showGroup(self, group: str, widget: str, text: str) -> None:
        self.showGroupEx(group, widget, text, False)

    @Slot(str, str, str, bool)
    def showGroupEx(self, group: str, widget: str, text: str, skip_busy: bool) -> None:
        for a in self.core.targets(group, skip_busy):
            self.core.show(a, widget, text)

    @Slot(str, bool)
    def showLogosEx(self, target: str, skip_busy: bool) -> None:
        if target.startswith("group:") and skip_busy:
            for a in self.core.targets(target[6:], True):
                self.showLogos(a)
        else:
            self.showLogos(target)

    @Slot(str, result="QVariant")
    def busyIn(self, group: str):
        return self.core.busy(group)

    @Slot(str, str)
    def setGroup(self, addr: str, group: str) -> None:
        self.core.set_group(addr, group.strip())

    # ---- картинки и видео ----
    @Slot(str, result=str)
    def addMedia(self, file_url: str) -> str:
        path = QUrl(file_url).toLocalFile() if file_url.startswith("file:") else file_url
        return self.core.add_media(path) or ""

    @Slot(str, str)
    def sendMedia(self, addr: str, name: str) -> None:
        self.core.send_media(addr, name)

    @Slot(str, str)
    def mediaGroup(self, group: str, name: str) -> None:
        self.core.media_together(self.core.targets(group), name)

    # ---- расписание ----
    @Slot(str, str)
    def setSchedule(self, addr: str, items_json: str) -> None:
        from ..screen.schedule import clean
        self.core.set_schedule(addr, clean(json.loads(items_json or "[]")))

    @Slot(str, str)
    def scheduleGroup(self, group: str, items_json: str) -> None:
        from ..screen.schedule import clean
        items = clean(json.loads(items_json or "[]"))
        for a in self.core.targets(group):
            self.core.set_schedule(a, items)

    @Slot(str, str, str)
    def show(self, addr: str, widget: str, text: str) -> None:
        self.core.show(addr, widget, text)

    @Slot(str, str)
    def showAll(self, widget: str, text: str) -> None:
        self.core.show_all(widget, text)

    @Slot(str, str)
    def setCollector(self, addr: str, url: str) -> None:
        self.core.set_collector(addr, url)

    @Slot(str, str)
    def renameCollector(self, url: str, name: str) -> None:
        self.core.rename_collector(url, name)

    @Slot(str, result="QVariant")
    def finishHeats(self, url: str):
        return self.core.finish_heats(url)

    @Slot(str, str, str, str, result=bool)
    def clearHeat(self, url: str, ev: str, rnd: str, heat: str) -> bool:
        return self.core.clear_heat(url, [ev, rnd, heat])

    @Slot(str, str)
    def rename(self, addr: str, name: str) -> None:
        self.core.rename(addr, name)

    @Slot(str, result=bool)
    def addScreen(self, text: str) -> bool:
        return self.core.add_manual(text) is not None


def make_window(bridge: ControlBridge) -> QQuickView:
    v = QQuickView()
    v.setResizeMode(QQuickView.SizeRootObjectToView)
    ctx = v.rootContext()
    ctx.setContextProperty("control", bridge)
    # предпросмотр рисуется тем же QML, что и сам экран
    ctx.setContextProperty("assetsUrl", QUrl.fromLocalFile(str(SCREEN_ASSETS)).toString())
    flags_dir = SCREEN_ASSETS / "flags"
    ctx.setContextProperty("availableFlags", sorted(p.stem for p in flags_dir.glob("*.png")) if flags_dir.exists() else [])
    logo = SCREEN_ASSETS / "logo.png"
    ctx.setContextProperty("logoUrl", QUrl.fromLocalFile(str(logo)).toString() if logo.exists() else "")
    # предпросмотр картинок и видео — из своей папки media/ (имена те же, что у экранов в cache/)
    ctx.setContextProperty("mediaUrl", QUrl.fromLocalFile(str(bridge.core.media_dir)).toString() + "/")
    v.setColor(QColor("#0E0F10"))
    from .. import __version__
    v.setTitle(f"LIMIT Арена — Контроллер v{__version__}")
    ctx.setContextProperty("appVersion", __version__)
    v.setSource(QUrl.fromLocalFile(str(HERE / "qml" / "Control.qml")))
    for e in v.errors():
        raise RuntimeError(f"QML: {e.toString()}")
    v.resize(1440, 900)
    return v
