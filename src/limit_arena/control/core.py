"""Ядро Контроллера (ТЗ п. 2.1, 7): находит Экраны и Сборщики в сети, держит связь с каждым
Экраном и отправляет ему команды. Без Qt — работает в своём потоке asyncio, проверяется тестами.

Экран сам объявляет себя (UDP) и слушает WebSocket; Контроллер подключается к нему,
получает состояние раз в 0,3 с (что показано, к какому Сборщику подключён, кадр для предпросмотра)
и шлёт команды {"cmd": ...}.
"""
from __future__ import annotations

import asyncio
import functools
import json
import logging
import shutil
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import websockets

from ..net.discovery import DISCOVERY_PORT, Listener

log = logging.getLogger("control")
RECONNECT_SEC = 2.0
MEDIA_PORT = 8096          # отсюда экраны скачивают картинки и видео


LEGACY_GROUPS = ("Большой экран", "Маленький экран")   # были группами до v0.9.91, теперь — тип экрана

class _QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, fmt, *args):
        log.debug("media http: " + fmt, *args)


class ControlCore:
    def __init__(self, discovery_port: int = DISCOVERY_PORT, media_dir: Path | None = None,
                 media_port: int = MEDIA_PORT) -> None:
        self.media_root = Path(media_dir) if media_dir else Path.cwd() / "media"
        self.media_dir = self.media_root
        # мероприятия (профили): у каждого своя база в Сборщиках, свои логотипы и программы экранов
        self.profiles_file: Path | None = None
        self.profile = ""
        self.profile_list: list[str] = []
        self.profile_chosen = False
        self._col_ws: dict[str, object] = {}
        self._journals: dict[str, dict] = {}      # url -> журнал Сборщика (для отчёта)
        self.reports_dir = self.media_root.parent / "reports"
        self.media_port = media_port
        self.listener = Listener(discovery_port)
        self.screens: dict[str, dict] = {}        # addr -> состояние экрана
        self.manual: set[str] = set()             # адреса, добавленные вручную (ip:порт)
        self._tasks: dict[str, asyncio.Task] = {}
        self._ws: dict[str, object] = {}
        self.loop: asyncio.AbstractEventLoop | None = None
        self.version = 0                          # растёт при любом изменении — окну пора перерисоваться
        self.clock_offset: dict[str, float] = {}       # часы экрана минус часы Контроллера, с
        self._rtt: dict[str, float] = {}
        self.scanned_screens: dict[str, dict] = {}     # найдены перебором подсети (broadcast не дошёл)
        self.scanned_collectors: dict[str, dict] = {}
        self.sizes: dict[str, str] = {}          # тип экрана (big/small), заданный в Контроллере
        self.show_flags: bool | None = None      # флаги команд — настройка соревнования для всех экранов
        self.portal_key = ""                     # ключ портала БФЛА — один на соревнование, раздаётся Сборщикам
        self.portal_confirmed = False            # «ОК» при открытии (видно соревнование) — только тогда раздаётся
        self.licence_code = ""                   # действующий ключ Контроллера — раздаётся экранам и Сборщикам
        self.locked = False                      # нет ключа: команды экранам не уходят (ставит окно Контроллера)
        self._thread: threading.Thread | None = None
        # Сборщики: Контроллер сам читает их данные — каталог видов и забегов для таблиц и очереди
        self.col_models: dict = {}                # url -> ScreenModel
        self._col_tasks: dict[str, asyncio.Task] = {}
        self.manual_collectors: set[str] = set()
        # рекомендации оператору (recommend.py): новые сверху, не больше 60
        self.recs: list[dict] = []
        self._rec_seen: dict[str, set] = {}

    # ---------- запуск ----------
    def start_media_server(self) -> None:
        """Папка media/ Контроллера по HTTP — экраны скачивают из неё файлы к себе в cache/."""
        self.media_dir.mkdir(parents=True, exist_ok=True)
        core = self
        try:
            srv = ThreadingHTTPServer(("0.0.0.0", self.media_port),
                                      lambda *a, **k: _QuietHandler(*a, directory=str(core.media_dir), **k))
        except OSError as e:
            log.warning("media server: порт %d занят: %s", self.media_port, e)
            return
        self.media_port = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, name="media-http", daemon=True).start()
        log.info("media server on port %d (%s)", self.media_port, self.media_dir)

    def add_media(self, path: str) -> str | None:
        """Положить файл в media/ (копия), вернуть имя. Имя файла — только буквы/цифры/._- ."""
        src = Path(path)
        if not src.is_file():
            return None
        self.media_dir.mkdir(parents=True, exist_ok=True)
        dst = self.media_dir / src.name
        if src.resolve() != dst.resolve():
            shutil.copy2(src, dst)
        for addr in list(self._ws):                   # новый файл — сразу на все экраны
            self.send_media(addr, dst.name, fetch_only=True)
        return dst.name

    MEDIA_EXT = (".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp", ".mp4", ".mov", ".m4v", ".webm", ".avi", ".mkv", ".wmv")

    def media_files(self) -> list[str]:
        """Файлы в media/ — библиотека картинок и видео для экранов."""
        if not self.media_dir.is_dir():
            return []
        return sorted(p.name for p in self.media_dir.iterdir()
                      if p.is_file() and p.suffix.lower() in self.MEDIA_EXT)

    MEDIA_LEAD = 1.5          # с: столько ждут все экраны, чтобы видео пошло одновременно

    def send_media(self, addr: str, name: str, fetch_only: bool = False, at: float | None = None) -> None:
        """at — момент старта по часам Контроллера: каждому экрану он пересчитан на его часы."""
        f = self.media_dir / name
        if not f.is_file():
            return
        msg = {"cmd": "fetch" if fetch_only else "media", "name": name,
               "port": self.media_port, "size": f.stat().st_size}
        if at is not None and not fetch_only:
            msg["at"] = at + self.clock_offset.get(addr, 0.0)
        self.send(addr, msg)

    def countdown(self, addrs: list[str], title: str, at: float) -> None:
        """Обратный отсчёт до начала вида: at — по часам Контроллера, каждому экрану — на его часы."""
        for a in addrs:
            txt = json.dumps({"title": title, "at": at + self.clock_offset.get(a, 0.0)}, ensure_ascii=False)
            self.send(a, {"cmd": "show", "widget": "countdown", "text": txt})

    def media_together(self, addrs: list[str], name: str) -> None:
        """Картинка/видео на несколько экранов — старт в одну и ту же секунду на всех."""
        at = time.time() + self.MEDIA_LEAD
        for a in addrs:
            self.send_media(a, name, at=at)

    def set_group(self, addr: str, group: str) -> None:
        self.send(addr, {"cmd": "group", "group": group})

    def set_schedule(self, addr: str, items: list[dict]) -> None:
        for it in items:                              # файлы из расписания — заранее на экран
            if it.get("widget") == "media" and it.get("name"):
                self.send_media(addr, it["name"], fetch_only=True)
        self.send(addr, {"cmd": "schedule", "items": items})

    def size_of(self, s: dict) -> str:
        """Тип экрана: big | small. Задаётся в Контроллере (⚙), по умолчанию — по макету экрана."""
        k = str(s.get("id") or s.get("addr") or "")
        return self.sizes.get(k) or ("big" if s.get("layout") == "big" else "small")

    def in_group(self, s: dict, group: str) -> bool:
        """group: "" — все; "@big" / "@small" — тип экрана; иначе — созданная группа."""
        if not group:
            return True
        if group in ("@big", "@small"):
            return self.size_of(s) == group[1:]
        return (s.get("group") or "") == group

    def targets(self, group: str, skip_busy: bool = False) -> list[str]:
        """Адреса экранов группы ("" — все). skip_busy — без экранов, где сейчас идёт вид."""
        return [a for a, s in self.screens.items() if self.in_group(s, group)
                and not (skip_busy and s.get("busy"))]

    def busy(self, group: str) -> list[dict]:
        """Экраны группы, где сейчас идёт вид (забег, попытка) — перебивать их только с подтверждением."""
        return [{"addr": a, "name": s.get("name") or a, "now": (s.get("view") or {}).get("eventName", "")}
                for a, s in self.screens.items() if self.in_group(s, group)
                and s.get("online") and s.get("busy")]

    def groups(self) -> list[str]:
        return sorted({s.get("group") for s in self.screens.values()
                       if s.get("group") and s.get("group") not in LEGACY_GROUPS})

    def start_thread(self) -> None:
        self._thread = threading.Thread(target=lambda: asyncio.run(self.run()), name="control-core", daemon=True)
        self._thread.start()

    async def run(self) -> None:
        self.loop = asyncio.get_running_loop()
        try:
            await self.listener.start()
        except OSError as e:
            log.warning("автопоиск недоступен (порт %d занят?): %s", self.listener.port, e)
        asyncio.ensure_future(self._scan_loop())
        while True:
            self._sync_connections()
            self._sync_collectors()
            self._push_uplinks()
            await asyncio.sleep(0.5)

    # ---------- поиск перебором: если сеть не пропускает автопоиск (broadcast) ----------
    SCAN_SCREEN_PORTS = (8094, 8100, 8101, 8102, 8103)
    SCAN_COLLECTOR_PORTS = (8092,) + tuple(range(8101, 8116))

    async def _scan_loop(self) -> None:
        await asyncio.sleep(3)
        while True:
            try:
                await self._scan_once()
            except Exception:
                log.exception("поиск по сети")
            await asyncio.sleep(20)

    async def _scan_once(self) -> None:
        """Перебор своей подсети (x.x.x.1–254): открытый порт экрана или Сборщика — проверить, что это
        LIMIT Арена, и добавить. Wi-Fi роутеры и брандмауэры часто глушат broadcast — так экраны
        всё равно найдутся сами, без ввода IP."""
        from ..net.discovery import ip_rank, local_ipv4
        own = set(local_ipv4())
        nets = {ip.rsplit(".", 1)[0] for ip in own if ip_rank(ip) == 0}
        if not nets:
            return
        known = set(self._wanted()) | set(self.scanned_screens) | {c["url"] for c in self.collectors()}
        ports = sorted(set(self.SCAN_SCREEN_PORTS) | set(self.SCAN_COLLECTOR_PORTS))
        sem = asyncio.Semaphore(200)

        async def probe(ip: str, port: int):
            async with sem:
                try:
                    _, w = await asyncio.wait_for(asyncio.open_connection(ip, port), 0.6)
                    w.close()
                    return ip, port
                except (OSError, asyncio.TimeoutError):
                    return None

        jobs = [probe(f"{n}.{h}", p) for n in nets for h in range(1, 255) for p in ports
                if f"{n}.{h}" not in own and f"{n}.{h}:{p}" not in known and f"ws://{n}.{h}:{p}" not in known]
        found = [r for r in await asyncio.gather(*jobs) if r]
        for ip, port in found:
            try:
                async with websockets.connect(f"ws://{ip}:{port}", open_timeout=2, max_size=8 * 1024 * 1024) as ws:
                    first = json.loads(await asyncio.wait_for(ws.recv(), 2))
            except Exception:
                continue
            if first.get("type") == "screen":
                self.scanned_screens[f"{ip}:{port}"] = {"ip": ip, "port": port, "id": first.get("id"),
                                                        "name": first.get("name") or f"{ip}:{port}"}
                log.info("найден перебором: экран %s:%d (%s)", ip, port, first.get("name"))
            elif first.get("type") in ("snapshot", "locked"):
                self.scanned_collectors[f"ws://{ip}:{port}"] = {"name": first.get("node") or f"{ip}:{port}",
                                                                "kind": first.get("kind", ""), "port": port}
                log.info("найден перебором: Сборщик %s:%d (%s)", ip, port, first.get("node"))

    # ---------- Сборщики: каталог для таблиц ----------
    def _sync_collectors(self) -> None:
        urls = {c["url"] for c in self.collectors()} | self.manual_collectors
        for u in list(self._col_tasks):                  # пропал или слышен уже по другому адресу
            if u not in urls:
                self._col_tasks.pop(u).cancel()
                self.col_models.pop(u, None)
                self._col_ws.pop(u, None)
                self.version += 1
        for u in urls:
            if u not in self._col_tasks or self._col_tasks[u].done():
                self._col_tasks[u] = asyncio.ensure_future(self._collector_loop(u))

    async def _collector_loop(self, url: str) -> None:
        from ..screen.model import ScreenModel
        m = self.col_models.setdefault(url, ScreenModel())
        while True:
            try:
                async with websockets.connect(url, open_timeout=3, max_size=8 * 1024 * 1024) as ws:
                    m.connected = True
                    self._col_ws[url] = ws
                    if self.portal_key and self.portal_confirmed:      # ключ портала — всем Сборщикам
                        await ws.send(json.dumps({"type": "portal_key", "key": self.portal_key, "confirmed": True}))
                    async for raw in ws:
                        try:
                            msg = json.loads(raw)
                        except ValueError:
                            continue
                        if msg.get("type") == "journal":
                            self._journals[url] = msg
                            continue
                        if msg.get("type") == "locked":        # Сборщик без ключа — отдать свой
                            if self.licence_code:
                                await ws.send(json.dumps({"type": "licence", "code": self.licence_code}))
                                log.info("licence -> collector %s", url)
                            continue
                        m.apply(msg)
                        if msg.get("type") == "snapshot":
                            self._sync_profile_collector(url, ws, msg.get("profile", ""))
                        self._recommend(url, m, silent=msg.get("type") == "snapshot")
                        self.version += 1
            except (OSError, asyncio.TimeoutError, websockets.exceptions.WebSocketException) as e:
                log.debug("collector %s: %s", url, e)
            m.connected = False
            self._col_ws.pop(url, None)
            await asyncio.sleep(RECONNECT_SEC)
            if url not in {c["url"] for c in self.collectors()} | self.manual_collectors:
                self.col_models.pop(url, None)
                self.version += 1
                return

    def _recommend(self, url: str, m, silent: bool = False) -> None:
        """Снимок при подключении — это прошлое: запоминаем, но не предлагаем."""
        from .recommend import scan
        name = next((c["name"] for c in self.collectors() if c["url"] == url), "") or m.node or url
        if silent:                                    # новый снимок (подключение, другое мероприятие)
            self._rec_seen[url] = set()
        new = scan(url, name, m, self._rec_seen.setdefault(url, set()))
        if silent or not new:
            return
        now = time.time()
        known = {r["id"] for r in self.recs}
        new = [r for r in new if r["id"] not in known]          # тот же Сборщик по двум адресам — одна
        if not new:
            return
        groups = {r["group"] for r in new}
        old = [r for r in self.recs if r.get("group") not in groups]   # новая по тому же виду заменяет прежнюю
        for r in new:
            r["at"] = now
            log.info("рекомендация: %s", r["text"])
        latest = {}
        for r in new:                                            # из одной пачки — только самая свежая по виду
            latest[r["group"]] = r
        self.recs = (list(reversed(list(latest.values()))) + old)[:60]

    # ---------- мероприятия ----------
    def load_profiles(self, path: Path) -> None:
        self.profiles_file = path
        try:
            d = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            d = {}
        self.profile_list = [str(x) for x in d.get("list") or []]
        self.profile = str(d.get("current") or "")
        self.profile_chosen = bool(d.get("chosen"))
        self._apply_media_dir()

    def _save_profiles(self) -> None:
        if self.profiles_file:
            try:
                self.profiles_file.write_text(json.dumps({"current": self.profile, "list": self.profile_list,
                                                          "chosen": self.profile_chosen}, ensure_ascii=False, indent=1),
                                              encoding="utf-8")
            except OSError:
                log.warning("не удалось сохранить %s", self.profiles_file)

    def _apply_media_dir(self) -> None:
        from ..collector.app import Collector
        slug = Collector.profile_slug(self.profile)
        self.media_dir = self.media_root / slug if slug else self.media_root
        self.media_dir.mkdir(parents=True, exist_ok=True)

    def set_profile(self, name: str) -> None:
        """Выбрать мероприятие: все Сборщики и экраны в сети переключаются на него."""
        name = (name or "").strip()
        self.profile, self.profile_chosen = name, True
        if name and name not in self.profile_list:
            self.profile_list.append(name)
        self._save_profiles()
        self._apply_media_dir()
        self.recs = []
        log.info("мероприятие: %s", name or "по дням")
        for url, ws in list(self._col_ws.items()):
            self._send_ws(ws, {"type": "profile", "name": name})
        for addr in list(self._ws):
            self.send(addr, {"cmd": "profile", "name": name})
            self.prefetch(addr)
        self.version += 1

    def rename_collector(self, url: str, name: str) -> bool:
        ws = self._col_ws.get(url)
        if ws is None or not name.strip():
            return False
        self._send_ws(ws, {"type": "rename", "name": name.strip()})
        return True

    def clear_heat(self, url: str, key: list) -> bool:
        ws = self._col_ws.get(url)
        if ws is None:
            return False
        self._send_ws(ws, {"type": "clear_heat", "key": [str(k) for k in key]})
        return True

    def finish_heats(self, url: str) -> list[dict]:
        """Забеги с результатами у Сборщика фотофиниша — для «Очистить забег»."""
        m = self.col_models.get(url)
        if m is None:
            return []
        out = [{"event_no": h["event_no"], "round": h["round"], "heat": h["heat"], "name": h.get("name", ""),
                "rows": len(h.get("lines") or h.get("rows") or [])}
               for h in m.data.get("heats", []) if h.get("kind") == "results"]
        return sorted(out, key=lambda x: (str(x["event_no"]), str(x["round"]), str(x["heat"])))

    def _send_ws(self, ws, msg: dict) -> None:
        if self.loop is None:
            return
        async def go():
            try:
                await ws.send(json.dumps(msg, ensure_ascii=False))
            except websockets.exceptions.WebSocketException:
                pass
        self.loop.call_soon_threadsafe(lambda: asyncio.ensure_future(go()))

    def _sync_profile_collector(self, url: str, ws, profile: str) -> None:
        """Сборщик на другом мероприятии: Контроллер ведущий, если мероприятие выбрано;
        если ещё не выбирали — Контроллер сам берёт мероприятие первого Сборщика."""
        if profile and profile not in self.profile_list:
            self.profile_list.append(profile)
            self._save_profiles()
        if profile == self.profile:
            return
        if self.profile_chosen:
            asyncio.ensure_future(ws.send(json.dumps({"type": "profile", "name": self.profile}, ensure_ascii=False)))
        elif profile:
            self.profile = profile
            self._apply_media_dir()
            self._save_profiles()
            self.version += 1

    # ---------- отчёт о соревновании ----------
    def fetch_journals(self, timeout: float = 5.0) -> list[dict]:
        """Забрать журналы у всех Сборщиков на связи (из любого потока, кроме потока ядра)."""
        urls = list(self._col_ws)
        for u in urls:
            self._journals.pop(u, None)
            self._send_ws(self._col_ws[u], {"type": "journal"})
        end = time.time() + timeout
        while time.time() < end and any(u not in self._journals for u in urls):
            time.sleep(0.05)
        return [self._journals[u] for u in urls if u in self._journals]

    def make_report(self) -> Path | None:
        from .report import build_pdf, summarize
        js = self.fetch_journals()
        if not js:
            return None
        from ..collector.app import Collector
        name = Collector.profile_slug(self.profile) or "по дням"
        path = self.reports_dir / f"Отчёт {name} {time.strftime('%Y-%m-%d %H-%M')}.pdf"
        build_pdf(summarize(js, self.profile), path)
        log.info("отчёт: %s", path)
        return path

    def dismiss(self, rec_id: str) -> None:
        self.recs = [r for r in self.recs if r["id"] != rec_id]
        self.version += 1

    def queue_add(self, addr: str, item: dict) -> None:
        """Добавить пункт в конец очереди экрана, не трогая остальное в его программе."""
        prog = (self.screens.get(addr) or {}).get("program") or {}
        q = [dict(x) for x in prog.get("queue") or []] + [item]
        self.set_program(addr, prog.get("main") or {"what": "live"}, q, bool(prog.get("loop")))

    def catalog(self) -> list[dict]:
        """[{url, name, kind, events: [{event_no, round, name, heats, results}]}] — что можно вывести."""
        from ..screen.tables import catalog
        names = {c["url"]: c["name"] for c in self.collectors()}
        out = []
        for url, m in sorted(self.col_models.items()):
            if not m.kind:
                continue
            out.append({"url": url, "name": names.get(url) or m.node or url, "kind": m.kind,
                        "events": catalog(m)})
        return out

    # ---------- программа экрана ----------
    def show_item(self, addr: str, item: dict) -> None:
        if item.get("what") == "media" and item.get("name"):
            self.send_media(addr, item["name"], fetch_only=True)
        for n in item.get("items") or []:
            self.send_media(addr, n, fetch_only=True)
        self.send(addr, {"cmd": "show", "widget": "item", "item": item})

    # ---------- представление участников ----------
    def start_intro(self, addr: str, item: dict) -> bool:
        """Представление: PB, SB и фото из athletes/ — с собой в пункте; фото заранее на экран."""
        from ..screen.tables import intro_list
        m = self.col_models.get(item.get("src"))
        lst = intro_list(m, item.get("event_no"), item.get("round"), item.get("heat")) if m else None
        if not lst:
            return False
        extra = {}
        ath = getattr(self, "athletes", None)
        if ath:
            ath.refresh()
        for a in lst["athletes"]:
            info = ath.find(a["bib"], a["surname"], a["firstname"], item.get("event_no")) if ath else {}
            e = {k: info.get(k, "") for k in ("pb", "sb") if info.get(k)}
            ph = ath.photo(info, a["bib"]) if ath else None
            if ph is not None:
                dst = self.media_dir / "photos" / ph.name
                dst.parent.mkdir(parents=True, exist_ok=True)
                if not dst.exists() or dst.stat().st_size != ph.stat().st_size:
                    shutil.copy2(ph, dst)
                e["photo"] = f"photos/{ph.name}"
                self.send(addr, {"cmd": "fetch", "name": e["photo"], "port": self.media_port, "size": dst.stat().st_size})
            if e:
                extra[a["bib"]] = e
        self.send(addr, {"cmd": "show", "widget": "item", "item": {**item, "what": "intro", "step": -1, "extra": extra}})
        return True

    def ruler_records(self) -> dict:
        ath = getattr(self, "athletes", None)
        if ath is None:
            return {}
        ath.refresh()
        return dict(ath.records)

    def push_records(self) -> None:
        recs = self.ruler_records()
        for addr in list(self._ws):
            self.send(addr, {"cmd": "ruler", "records": recs})

    def set_ruler(self, addr: str, cfg: dict) -> None:
        """Шкала линейки: метры у левого и правого края, направление, картинка фона."""
        if cfg.get("bg"):
            self.send_media(addr, cfg["bg"], fetch_only=True)
        self.send(addr, {"cmd": "ruler", **{k: cfg[k] for k in ("from", "to", "from3", "to3", "flip", "bg") if k in cfg}})

    def intro_step(self, addr: str, step: str) -> None:
        self.send(addr, {"cmd": "intro", "step": step})

    def set_program(self, addr: str, main: dict, queue: list, loop: bool) -> None:
        for it in [main] + list(queue):
            if it.get("what") == "media" and it.get("name"):
                self.send_media(addr, it["name"], fetch_only=True)
            for n in it.get("items") or []:
                self.send_media(addr, n, fetch_only=True)
        self.send(addr, {"cmd": "program", "main": main, "queue": queue, "loop": loop})

    def prefetch(self, addr: str) -> None:
        """Все картинки и видео библиотеки — заранее на экран, чтобы показ шёл без задержки."""
        for n in self.media_files():
            self.send_media(addr, n, fetch_only=True)

    # ---------- кто в сети ----------
    def _wanted(self) -> dict[str, dict]:
        out = {}
        for m in self.listener.alive("screen"):
            out[f"{m['ip']}:{m['port']}"] = m
        for addr in self.manual:
            out.setdefault(addr, {"ip": addr.rsplit(":", 1)[0], "port": int(addr.rsplit(":", 1)[1])})
        for addr, m in getattr(self, "scanned_screens", {}).items():
            out.setdefault(addr, m)
        return out

    def _repair_collectors(self) -> None:
        """Экран не достучался до Сборщика по виртуальному адресу (WSL/Hyper-V 172.x), а этот же
        Сборщик слышен и по настоящей сети — переключить экран на рабочий адрес (раз в 30 с)."""
        now = time.time()
        nodes = self.listener.alive("collector") if self.listener else []
        for addr, st in list(self.screens.items()):
            if not st.get("online") or st.get("connected") or now - st.get("_col_fix", 0) < 30:
                continue
            url = str(st.get("collector") or "")
            try:
                host, port = url.split("//", 1)[1].rsplit(":", 1)
                port = int(port)
            except (IndexError, ValueError):
                continue
            if host in ("127.0.0.1", "localhost"):
                continue
            for m in nodes:
                if m.get("port") == port and host in m.get("ips", []) and m["ip"] != host:
                    st["_col_fix"] = now
                    good = f"ws://{m['ip']}:{port}"
                    log.info("screen %s: collector %s -> %s", addr, url, good)
                    self.send(addr, {"cmd": "collector", "url": good})
                    break

    def _sync_connections(self) -> None:
        self._repair_collectors()
        for addr, info in self._wanted().items():
            st = self.screens.setdefault(addr, {"addr": addr, "online": False, "name": info.get("name") or addr})
            for k in ("id", "name", "mode"):
                if info.get(k) and not st.get("online"):
                    st[k] = info[k]
            if addr not in self._tasks or self._tasks[addr].done():
                self._tasks[addr] = asyncio.ensure_future(self._screen_loop(addr))

    def _push_uplinks(self) -> None:
        """«LIMIT Портал» (мини-Сборщики без экранов) — тоже получают ключ портала от Контроллера."""
        if not self.portal_key or not self.portal_confirmed or not self.listener:
            return
        from ..collector.portal import fingerprint
        fp = fingerprint(self.portal_key)
        busy = getattr(self, "_uplink_busy", set())
        self._uplink_busy = busy
        for m in self.listener.alive("uplink"):
            url = f"ws://{m['ip']}:{m['port']}"
            if (m.get("pk") == fp and m.get("pkc")) or url in busy:
                continue
            busy.add(url)

            async def push(url=url):
                try:
                    async with websockets.connect(url, open_timeout=3) as ws:
                        await ws.send(json.dumps({"type": "portal_key", "key": self.portal_key, "confirmed": True}))
                        await asyncio.sleep(0.3)
                    log.info("ключ портала -> %s", url)
                except Exception as e:
                    log.debug("uplink %s: %s", url, e)
                finally:
                    await asyncio.sleep(10)
                    busy.discard(url)
            asyncio.ensure_future(push())

    def set_portal_key(self, key: str, confirmed: bool = True) -> None:
        """Новый ключ портала (введён — значит подтверждён): сразу всем подключённым Сборщикам
        (и каждому новому при подключении)."""
        self.portal_key = key.strip()
        self.portal_confirmed = bool(confirmed and self.portal_key)
        if self.loop is None or not self.portal_key or not self.portal_confirmed:
            return
        msg = json.dumps({"type": "portal_key", "key": self.portal_key, "confirmed": True})
        for ws in list(self._col_ws.values()):
            asyncio.run_coroutine_threadsafe(ws.send(msg), self.loop)

    def collectors(self) -> list[dict]:
        """Сборщики в сети. Один и тот же (имя + порт), услышанный по двум адресам или со старым
        номером после обновления, — один раз: берётся тот, что объявлялся последним."""
        best: dict = {}
        for m in self.listener.alive("collector"):
            k = (m.get("name", ""), m.get("port"))
            if k not in best or m.get("seen", 0) > best[k].get("seen", 0) + 3:
                best[k] = m
        out = [{"name": m.get("name", ""), "kind": m.get("kind", ""), "url": f"ws://{m['ip']}:{m['port']}",
                "screens": m.get("screens", 0), "portal": m.get("portal") or {}} for m in sorted(best.values(), key=lambda m: str(m.get("name", "")))]
        for url, m in getattr(self, "scanned_collectors", {}).items():      # найденные перебором
            if (m["name"], m["port"]) not in best and url not in {c["url"] for c in out}:
                out.append({"name": m["name"], "kind": m["kind"], "url": url, "screens": 0})
        return out

    async def _screen_loop(self, addr: str) -> None:
        url = f"ws://{addr}"
        while addr in self._wanted():
            try:
                async with websockets.connect(url, open_timeout=3, max_size=4 * 1024 * 1024) as ws:
                    self._ws[addr] = ws
                    sent_lic = 0.0

                    async def ping(ws=ws):              # часы экрана: раз в 10 с
                        while True:
                            try:
                                await ws.send(json.dumps({"cmd": "time", "sent": time.time()}))
                            except Exception:
                                return
                            await asyncio.sleep(10)
                    pinger = asyncio.ensure_future(ping())
                    log.info("screen %s connected", addr)
                    if self.profile_chosen:
                        await ws.send(json.dumps({"cmd": "profile", "name": self.profile}, ensure_ascii=False))
                    recs = self.ruler_records()
                    if recs:                               # рекорды РБ — для линейки в секторе
                        await ws.send(json.dumps({"cmd": "ruler", "records": recs}, ensure_ascii=False))
                    self.prefetch(addr)
                    async for raw in ws:
                        try:
                            msg = json.loads(raw)
                        except ValueError:
                            continue
                        if msg.get("type") == "time":             # сверка часов экрана
                            t0 = float(msg.get("sent") or 0)
                            rtt = time.time() - t0
                            if 0 <= rtt < 1.0 and rtt <= self._rtt.get(addr, 9) * 1.5:
                                self._rtt[addr] = rtt
                                self.clock_offset[addr] = float(msg.get("t", 0)) - (t0 + rtt / 2)
                            continue
                        if msg.get("type") == "screen":
                            if msg.get("locked") and self.licence_code and time.time() - sent_lic > 10:
                                sent_lic = time.time()            # экран без ключа — отдать свой
                                await ws.send(json.dumps({"cmd": "licence", "code": self.licence_code}))
                                log.info("licence -> screen %s", addr)
                            st = self.screens.setdefault(addr, {"addr": addr})
                            if self.show_flags is not None and msg.get("flags", True) != self.show_flags:
                                await ws.send(json.dumps({"cmd": "flags", "show": self.show_flags}))
                            want = self.sizes.get(str(msg.get("id") or st.get("id") or addr))
                            if want and msg.get("size", want) != want:   # тип из Контроллера — экрану (после перезапуска тоже)
                                await ws.send(json.dumps({"cmd": "size", "size": want}))
                            if msg.get("group") in LEGACY_GROUPS:  # тип экрана теперь отдельно — старую группу снять
                                msg["group"] = ""
                                await ws.send(json.dumps({"cmd": "group", "group": ""}))
                            st.update(msg, online=True, seen=time.time())
                            self.version += 1
            except (OSError, asyncio.TimeoutError, websockets.exceptions.WebSocketException) as e:
                log.debug("screen %s: %s", addr, e)
            self._ws.pop(addr, None)
            if self.screens.get(addr, {}).get("online"):
                self.screens[addr]["online"] = False
                self.version += 1
            await asyncio.sleep(RECONNECT_SEC)
        self.screens.pop(addr, None)
        self.version += 1

    # ---------- команды (из любого потока) ----------
    def send(self, addr: str, msg: dict) -> None:
        if self.loop is None or (self.locked and msg.get("cmd") != "licence"):
            return                                # без ключа Контроллер экранами не управляет
        self.loop.call_soon_threadsafe(lambda: asyncio.ensure_future(self._send(addr, msg)))

    async def _send(self, addr: str, msg: dict) -> None:
        ws = self._ws.get(addr)
        if ws is None:
            log.warning("screen %s offline, command dropped: %s", addr, msg)
            return
        try:
            await ws.send(json.dumps(msg, ensure_ascii=False))
        except websockets.exceptions.WebSocketException:
            pass

    def show(self, addr: str, widget: str, text: str = "") -> None:
        self.send(addr, {"cmd": "show", "widget": widget, "text": text})

    def show_all(self, widget: str, text: str = "") -> None:
        for addr in list(self.screens):
            self.show(addr, widget, text)

    def set_collector(self, addr: str, url: str) -> None:
        self.send(addr, {"cmd": "collector", "url": url})

    def rename(self, addr: str, name: str) -> None:
        self.send(addr, {"cmd": "name", "name": name})

    def add_manual(self, text: str) -> str | None:
        """«192.168.1.20» или «192.168.1.20:8094» -> адрес; ошибка ввода — None."""
        t = text.strip().replace("ws://", "")
        if not t:
            return None
        host, _, port = t.partition(":")
        try:
            port_n = int(port) if port else 8094
        except ValueError:
            return None
        addr = f"{host}:{port_n}"
        self.manual.add(addr)
        return addr

    def snapshot(self) -> list[dict]:
        for st in self.screens.values():
            st["queue_info"] = queue_status(st)
        return sorted(self.screens.values(), key=lambda s: (not s.get("online"), str(s.get("name", ""))))


WHAT_NAMES = {"heat": "забег", "summary": "общая таблица", "final": "финал", "field": "сектор", "slider": "логотипы",
              "media": "картинка / видео", "text": "текст", "logo": "логотип", "live": "live", "intro": "представление",
              "blank": "пусто"}


def item_title(it: dict | None) -> str:
    it = it or {}
    return it.get("title") or (f"«{it['text']}»" if it.get("text") else "") or it.get("name") \
        or WHAT_NAMES.get(it.get("what", ""), it.get("what", ""))


def queue_status(st: dict) -> dict:
    """Очередь экрана одной строкой: что идёт, что дальше и почему стоит.
    state: none | run | wait (идёт вид) | pin (показано сейчас) | pause | done."""
    pg = st.get("program") or {}
    q = pg.get("queue") or []
    if not q:
        return {"state": "none", "text": ""}
    pos, n = pg.get("pos", -1), len(q)
    if pos is None or pos < 0 or pos >= n:
        return {"state": "done", "text": f"Очередь прошла ({n})"}
    cur = item_title(q[pos])
    nxt = f"{pos + 1}/{n} · {cur}"
    if pg.get("paused"):
        return {"state": "pause", "text": f"Очередь на паузе · дальше {nxt}"}
    if st.get("origin") == "queue":
        return {"state": "run", "text": f"Очередь {nxt}"}
    if pg.get("wait") == "pin" or st.get("origin") == "pin":
        return {"state": "pin", "text": f"Очередь ждёт: показано сейчас · дальше {nxt}"}
    if pg.get("wait") == "busy" or st.get("busy"):
        return {"state": "wait", "text": f"Очередь ждёт конца вида · дальше {nxt}"}
    return {"state": "run", "text": f"Очередь {nxt}"}

