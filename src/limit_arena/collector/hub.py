"""Один Сборщик на компьютер: сам находит всё, что здесь работает (решение 15.12.2026).

  * FinishLynx — подключилось табло 2000 / 2030 / 2031;
  * FieldLynx сектора N — подключилось табло 2000+N / 2020+N (10–15: 2040+N);
  * FieldLynx за стартовыми — обратился на 1950 (Сборщик вместо NetExchange);
  * ReacTime — подключился на 1998 (FinishLynx RIF Port);
  * VeriLynx — отвечает на порт управления 7101.
Каждой найденной программе — своя работа (Collector со своим портом экранов), все в одном процессе.
Пропала программа дольше IDLE_SEC — её работа останавливается, порт снова ждёт (ноутбук пересадили на другой сектор).
Стартовые с портала (StartLists) общие: бег — FinishLynx и ReacTime, техника — FieldLynx через NetExchange,
VeriLynx — свой файл.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from dataclasses import dataclass
from pathlib import Path

from .netexchange import NetExchange
from .reactime import ReacTimeLink
from .startlists import StartLists

log = logging.getLogger("collector")

IDLE_SEC = 90
VERILYNX_PORT = 7101
FINISH_RC_PORT = 7100
LYNX_DIR = Path("C:/Lynx")
FOLDERS_FILE = "startlists.json"


def lynx_ports() -> dict[int, tuple[str, int, str]]:
    """Порт -> (вид, сектор, канал): фотофиниш 2000/2030/2031, секторы 1–15 — как в Docs\\SETUP.txt."""
    out = {2000: ("finish", 0, "results"), 2030: ("finish", 0, "timer"), 2031: ("finish", 0, "stop")}
    for n in range(1, 16):
        out[2000 + n] = ("field", n, "results")
        out[(2040 + n) if n >= 10 else (2020 + n)] = ("field", n, "timer")
    return out


def role_ports(kind: str, n: int) -> list[int]:
    return [p for p, (k, s, _) in lynx_ports().items() if k == kind and (kind == "finish" or s == n)]


def role_id(kind: str, n: int) -> str:
    return "finish" if kind == "finish" else f"field:{n}"


def role_title(rid: str) -> str:
    if rid == "finish":
        return "FinishLynx"
    if rid == "reaction":
        return "ReacTime"
    return f"FieldLynx · сектор {rid.split(':')[1]}"


def load_folders(home: Path) -> dict:
    try:
        d = json.loads((Path(home) / FOLDERS_FILE).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save_folder(home: Path, kind: str, folder: str) -> None:
    d = load_folders(home)
    d[kind] = folder
    try:
        (Path(home) / FOLDERS_FILE).write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError:
        pass


def lynx_folder(home: Path, kind: str) -> Path | None:
    """Входной каталог Lynx для стартовых: выбранный в окне, иначе C:\\Lynx (если есть)."""
    v = load_folders(home).get(kind)
    if v:
        return Path(v)
    return LYNX_DIR if LYNX_DIR.is_dir() else None


@dataclass
class Role:
    rid: str
    col: object
    task: asyncio.Future
    last: float


class Hub:
    def __init__(self, home: Path, uplink: bool = False, make_collector=None, idle: float = IDLE_SEC,
                 nx_port: int = 1950, rt_port: int = 1998, host: str = "127.0.0.1") -> None:
        from . import portal as P
        self.home = Path(home)
        self.uplink = uplink
        self.idle = idle
        self.host = host
        self.make_collector = make_collector or self._make_collector
        self.roles: dict[str, Role] = {}
        self._detect: dict[int, asyncio.AbstractServer] = {}
        try:
            url = (self.home / "portal.url").read_text(encoding="utf-8").strip() or P.DEFAULT_URL
        except OSError:
            url = P.DEFAULT_URL
        self.startlists = StartLists(self.home, self.portal_key, url, saved_key=self.saved_key)
        self.nx = NetExchange(port=nx_port)
        self.rt = ReacTimeLink(port=rt_port)
        self.rt.on_heat = self._on_reaction
        self.verilynx = False
        self.finish_rc = False               # FinishLynx отвечает на Remote Control 7100 (снимки)
        self.nx_seen = 0.0

    # ---------- общее ----------
    def portal_key(self) -> str:
        from . import portal as P
        for r in self.roles.values():
            p = getattr(r.col, "portal", None)
            if p is not None and p.key:
                return p.key if p.confirmed else ""        # стартовые — только по подтверждённому ключу
        return P.confirmed_key(self.home)

    def saved_key(self) -> str:
        from . import portal as P
        for r in self.roles.values():
            p = getattr(r.col, "portal", None)
            if p is not None and p.key:
                return p.key
        return P.load_key(self.home)

    def found(self) -> list[str]:
        out = [role_title(r) for r in sorted(self.roles) if r != "reaction"]
        if self.nx.last_seen and time.time() - self.nx.last_seen < 6 * 3600 and not any(
                r.startswith("field:") for r in self.roles):
            out.append("FieldLynx (стартовые)")
        if self.verilynx:
            out.append("VeriLynx")
        if self.rt.connected:
            out.append("ReacTime")
        return out

    def found_text(self) -> str:
        f = self.found()
        return "Найдено: " + ", ".join(f) if f else "Жду FinishLynx, FieldLynx, VeriLynx или ReacTime…"

    def _status(self) -> None:
        from .window import set_status
        set_status(self.found_text() + ("\nТолько отправка на портал." if self.uplink else ""))

    # ---------- автопоиск ----------
    async def _open_detect(self, ports) -> None:
        for port in ports:
            if port in self._detect:
                continue

            async def handle(reader, writer, port=port):
                await self._on_connect(port, reader, writer)
            try:
                self._detect[port] = await asyncio.start_server(handle, self.host, port)
            except OSError:
                pass                                    # порт занят (другой Сборщик этого сектора уже работает)

    def _close_detect(self, ports) -> None:
        for port in ports:
            srv = self._detect.pop(port, None)
            if srv is not None:
                srv.close()

    async def _on_connect(self, port, reader, writer) -> None:
        kind, n, channel = lynx_ports()[port]
        rid = role_id(kind, n)
        if rid in self.roles:                           # гонка: роль уже запущена — соединение ей
            asyncio.ensure_future(self.roles[rid].col.adopt(channel, reader, writer))
            return
        self._close_detect(role_ports(kind, n))
        col = await self.start_role(rid, kind, n)
        asyncio.ensure_future(col.adopt(channel, reader, writer))

    def _make_collector(self, rid: str, kind: str, n: int):
        from .__main__ import attach_portal, sector_args, _parser
        from .app import Collector, Config, saved_name
        if kind == "reaction":
            args = ["--type", "reaction", "--node", "ReacTime", "--ws-port", "8099"]
        elif kind == "finish":
            args = ["--type", "finish", "--node", "Фотофиниш"]
        else:
            args = sector_args(n)
        a = _parser().parse_args(args)
        node = saved_name(self.home, a.ws_port) or a.node
        cfg = Config(home=self.home, node=node, kind=a.kind, results_port=a.results_port, timer_port=a.timer_port,
                     listen=a.listen, ws_port=(0 if self.uplink else a.ws_port),
                     sector=(n or None) if kind == "field" else None, uplink=self.uplink,
                     reaction_port=0)
        col = Collector(cfg)
        attach_portal(col, self.home)
        return col

    async def start_role(self, rid: str, kind: str, n: int = 0):
        if self.make_collector == self._make_collector and not self.uplink:
            from .__main__ import ask_quit, probe_collector
            port = 8092 if kind == "finish" else 8099 if kind == "reaction" else 8100 + n
            loop = asyncio.get_running_loop()
            if await loop.run_in_executor(None, probe_collector, port) is not None:
                await loop.run_in_executor(None, ask_quit, port)      # старый Сборщик этого порта — закрыть
                await asyncio.sleep(2.5)
        col = self.make_collector(rid, kind, n)
        task = asyncio.ensure_future(col.run())
        self.roles[rid] = Role(rid, col, task, time.time())
        log.info("автопоиск: подключился %s", role_title(rid))
        if kind == "finish":
            self._want_track()
        elif kind == "field" and not self._field_wanted():
            self.startlists.want("field", on_text=self.nx.set_text)
        await asyncio.sleep(0.3)
        self._main_portal()
        self._status()
        return col

    def _field_wanted(self) -> bool:
        f = self.startlists.feeds.get("field")
        return f is not None and self.nx.set_text in f.listeners

    def _want_track(self) -> None:
        folder = lynx_folder(self.home, "track")
        self.startlists.want("track", folder)
        if folder is None:
            log.info("стартовые (бег): нет папки C:\\Lynx — выберите входной каталог FinishLynx в окне Сборщика")

    def _main_portal(self) -> None:
        from .window import set_images, set_portal
        for rid in ("finish", *sorted(r for r in self.roles if r.startswith("field:")), "reaction"):
            r = self.roles.get(rid)
            if r is not None and getattr(r.col, "portal", None) is not None:
                set_portal(r.col.portal)
                set_images(getattr(r.col, "images", None))
                return

    async def stop_role(self, rid: str, why: str = "") -> None:
        r = self.roles.pop(rid, None)
        if r is None:
            return
        r.task.cancel()
        try:
            await r.task
        except (asyncio.CancelledError, Exception):
            pass
        try:
            r.col.store.close()
        except Exception:
            pass
        if rid != "reaction":
            kind, n = ("finish", 0) if rid == "finish" else ("field", int(rid.split(":")[1]))
            await self._open_detect(role_ports(kind, n))
        log.info("автопоиск: %s — %s", role_title(rid), why or f"нет {int(self.idle)} с, жду снова")
        self._main_portal()
        self._status()

    # ---------- ReacTime ----------
    def _on_reaction(self, heat) -> None:
        r = self.roles.get("finish") or self.roles.get("reaction")
        if r is None:
            asyncio.ensure_future(self._reaction_without_finish(heat))
            return
        if r.col.portal is not None:
            r.col.portal.add_channel("reaction")
        r.col.apply_reaction(heat)

    async def _reaction_without_finish(self, heat) -> None:
        """ReacTime на отдельном компьютере: своя работа «ReacTime» — только портал."""
        if "reaction" not in self.roles:
            await self.start_role("reaction", "reaction")
        r = self.roles["reaction"]
        r.col.apply_reaction(heat)

    # ---------- VeriLynx ----------
    async def _probe_verilynx(self, port: int | None = None) -> bool:
        try:
            _, w = await asyncio.wait_for(asyncio.open_connection("127.0.0.1", port or VERILYNX_PORT), 1.5)
        except (OSError, asyncio.TimeoutError):
            return False
        w.close()
        return True

    async def _watch_verilynx(self, every: float = 30.0) -> None:
        while True:
            ok = await self._probe_verilynx()
            if ok and not self.verilynx:
                log.info("автопоиск: найден VeriLynx (порт %d)", VERILYNX_PORT)
                folder = lynx_folder(self.home, "verilynx")
                self.startlists.want("verilynx", folder)
                if folder is not None and folder == lynx_folder(self.home, "track") and "finish" in self.roles:
                    log.warning("стартовые: у FinishLynx и VeriLynx один входной каталог %s — VeriLynx получит "
                                "файл бега. Выберите VeriLynx свою папку.", folder)
            if ok != self.verilynx:
                self.verilynx = ok
                self._status()
            self.finish_rc = await self._probe_verilynx(FINISH_RC_PORT)
            await asyncio.sleep(every)

    # ---------- работа ----------
    async def supervise(self, every: float = 3.0) -> None:
        last_found = ""
        while True:
            await asyncio.sleep(every)
            now = time.time()
            if self.rt.connected and "track" not in self.startlists.feeds:
                self._want_track()
            if self.nx.last_seen > self.nx_seen:
                self.nx_seen = self.nx.last_seen
                if not self._field_wanted():
                    self.startlists.want("field", on_text=self.nx.set_text)
                    self.startlists.feeds["field"].checked = 0      # сразу спросить портал
            for rid, r in list(self.roles.items()):
                if r.task.done():
                    exc = r.task.exception() if not r.task.cancelled() else None
                    if exc is not None:
                        log.error("%s: работа остановилась: %r", role_title(rid), exc)
                    await self.stop_role(rid)
                    continue
                chans = getattr(r.col, "channels", {})
                if rid == "reaction":
                    if self.rt.connected or "finish" in self.roles:
                        r.last = now
                elif any(c.connected for c in chans.values()):
                    r.last = now
                if now - r.last > self.idle and not (rid == "reaction" and self.rt.connected):
                    await self.stop_role(rid)
            txt = self.found_text()
            if txt != last_found:
                last_found = txt
                self._status()

    async def run(self) -> None:
        from .window import set_hub
        self.loop = asyncio.get_running_loop()
        set_hub(self)
        await self._open_detect(lynx_ports())
        log.info("автопоиск: жду FinishLynx / FieldLynx (портов %d), стартовые FieldLynx — порт %d, ReacTime — порт %d",
                 len(self._detect), self.nx.port, self.rt.port)
        await self.nx.start()
        await self.rt.start()
        self._status()
        try:
            await asyncio.gather(self.supervise(), self.startlists.run(), self._watch_verilynx())
        finally:
            for rid in list(self.roles):
                await self.stop_role(rid, "Сборщик закрывается")
            self._close_detect(list(self._detect))
            self.nx.close()
            self.rt.close()
