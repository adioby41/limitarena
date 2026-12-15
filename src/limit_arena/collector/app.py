"""LimitCollector: приём с Lynx по 127.0.0.1, база, раздача экранам по WebSocket.

Типы узла: field (FieldLynx: результаты 1956 + таймер 1955, Сборщик подключается)
и finish (FinishLynx по limit_arena_finish.lss: FinishLynx сам подключается двумя
табло — результаты и стартовые на 127.0.0.1:2000, бегущее время на 127.0.0.1:2030;
у одного табло с включённым «Время работы» стартовые и результаты не уходят —
проверено на FinishLynx 06.12.2026, так же устроен портал: 2011 и 2031).
Ключ комплекта и выбор сетевого интерфейса (ТЗ, п. 2.1, 2.5) — этап «Сеть».
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from dataclasses import dataclass, field
from pathlib import Path

import websockets

from ..lynx.fieldlynx import FieldLynxAssembler, ResultsPage
from ..lynx.finishlynx import FinishLynxAssembler
from ..lynx.stream import LynxStreamParser
from . import demo as demo_mod
from .rawlog import RawWriter, channel_of, read_records
from .finish_state import FinishState
from .state import FieldState
from .store import Store, cleanup_old, day_file

log = logging.getLogger("collector")


def _ver() -> str:
    from .. import __version__
    return __version__


@dataclass
class Config:
    home: Path
    node: str = "Сектор"
    kind: str = "field"
    encoding: str = "auto"
    host: str = "127.0.0.1"
    results_port: int = 1956
    timer_port: int = 1955
    finish_port: int = 2000
    finish_timer_port: int = 2030
    finish_stop_port: int = 2031       # limit_stop_time: время замирает на первом луче (время победителя)
    listen: bool = False               # обратный режим: Сборщик слушает
    ws_host: str = "0.0.0.0"
    ws_port: int = 8092
    keep_days: int | None = 14
    reconnect: float = 3.0
    raw: bool = True
    announce: bool = True              # объявлять себя в сети для Контроллера (UDP)
    sector: int | None = None          # номер сектора (nb) для портала: 1–6 (FieldLynx)
    reaction_port: int = 1957          # ReacTime (--type reaction): текст RIF на 127.0.0.1:1957
    uplink: bool = False               # «LIMIT Портал»: только портал — экранам и Контроллеру ничего не отдаёт


@dataclass
class Channel:
    name: str
    parser: LynxStreamParser
    asm: object = None
    frames: int = 0
    bytes: int = 0
    connected: bool = False
    connected_at: float = 0.0


class Collector:
    def __init__(self, cfg: Config) -> None:
        self.cfg = cfg
        self._servers: list = []                 # слушающие порты Lynx — закрыть при выходе
        self.data_dir = cfg.home / "data"
        self.raw_dir = cfg.home / "logs" / "raw"
        removed = cleanup_old([self.data_dir, self.raw_dir], cfg.keep_days)
        for f in removed:
            log.info("cleanup: removed %s", f)
        self.profile = self._load_profile()
        self.store = Store(self._db_path(self.profile))
        state_cls = FinishState if cfg.kind == "finish" else FieldState
        self.state = state_cls(self.store, cfg.home / "event_types.json")
        from .journal import Journal
        self.journal = Journal(self.store, self.cfg.kind)
        if self.profile:
            log.info("мероприятие: %s (%s)", self.profile, self.store.path.name)
        names = (("reaction",) if cfg.kind == "reaction" else
                 ("results", "timer", "stop") if cfg.kind == "finish" else ("results", "timer"))
        self.portal = None                       # PortalLink — отправка на портал БФЛА (ставит __main__)
        self.images = None                       # ImageSender — снимки Lynx на портал (ставит __main__)
        self.lynx_rc = None                      # LynxExporter — просит Lynx выгрузить снимок
        self.channels = {n: Channel(n, LynxStreamParser(cfg.encoding), self._new_asm(n)) for n in names}
        self._timer_hint = False
        self.clients: set = set()
        self.seq = 0
        self.started = time.time()
        self._raw: dict[str, RawWriter] = {}

    # ---------- мероприятия (профили) ----------
    @staticmethod
    def profile_slug(name: str) -> str:
        """Имя файла базы мероприятия: буквы, цифры, пробел, . _ - (остальное — _)."""
        keep = "".join(c if (c.isalnum() or c in " ._-") else "_" for c in (name or "").strip())
        return keep.strip(" .")[:80]

    def _install_id(self) -> str:
        """Постоянный номер этой установки Сборщика (файл node_id в папке): после перезапуска —
        тот же Сборщик, а не новый в списке Контроллера."""
        f = self.cfg.home / "node_id"
        try:
            return f.read_text(encoding="utf-8").strip()
        except OSError:
            import uuid
            nid = uuid.uuid4().hex[:12]
            try:
                f.write_text(nid, encoding="utf-8")
            except OSError:
                pass
            return nid

    def _db_path(self, profile: str) -> Path:
        """Мероприятие — одна база на все его дни: data/profiles/<имя>.sqlite.
        Без мероприятия — как раньше, база на день: data/ГГГГ-ММ-ДД.sqlite."""
        slug = self.profile_slug(profile)
        if not slug:
            return day_file(self.data_dir)
        d = self.data_dir / "profiles"
        d.mkdir(parents=True, exist_ok=True)
        return d / f"{slug}.sqlite"

    def _load_profile(self) -> str:
        try:
            return json.loads((self.cfg.home / "profile.json").read_text(encoding="utf-8")).get("name", "")
        except (OSError, ValueError):
            return ""

    def set_profile(self, name: str) -> bool:
        """Переключить Сборщик на другое мероприятие: своя база, экраны получают её снимок."""
        name = (name or "").strip()
        if name == self.profile and self.store.path == self._db_path(name):
            return False
        self.store.close()
        self.profile = name
        self.store = Store(self._db_path(name))
        state_cls = FinishState if self.cfg.kind == "finish" else FieldState
        self.state = state_cls(self.store, self.cfg.home / "event_types.json")
        from .journal import Journal
        self.journal = Journal(self.store, self.cfg.kind)
        try:
            (self.cfg.home / "profile.json").write_text(json.dumps({"name": name}, ensure_ascii=False), encoding="utf-8")
        except OSError:
            log.warning("не удалось сохранить profile.json")
        log.info("мероприятие: %s (%s)", name or "по дням", self.store.path.name)
        msg = self.snapshot_msg()
        for ws in list(self.clients):
            asyncio.ensure_future(self._send(ws, msg))
        return True

    def clear_heat(self, key) -> bool:
        """Результаты забега убраны (судья тестово запустил забег и закрыл его в FinishLynx): экранам — новый снимок."""
        if self.cfg.kind != "finish" or len(key) != 3:
            return False
        n = self.store.clear_heat(key)
        self.store.add_journal(time.time(), "clear", "-".join(map(str, key)), "результаты забега очищены из Контроллера")
        log.info("забег %s: результаты очищены из Контроллера (%d)", "-".join(map(str, key)), n)
        cur = getattr(self.state, "current", None) or {}
        if cur.get("key") == [str(k) for k in key] and cur.get("kind") == "results":
            self.state.current = {"key": cur["key"], "kind": "start"}
        msg = self.snapshot_msg()
        for ws in list(self.clients):
            asyncio.ensure_future(self._send(ws, msg))
        return True

    # ---------- приём ----------
    def portal_channels(self) -> list[tuple[str, int | None]]:
        """Каналы портала этого Сборщика: finish/finish_board, field/field_board (нужен сектор), reaction."""
        if self.cfg.kind == "finish":
            return [("finish", None), ("finish_board", None)]
        if self.cfg.kind == "reaction":
            return [("reaction", None)]
        if self.cfg.sector:
            return [("field", self.cfg.sector), ("field_board", self.cfg.sector)]
        return []

    def _portal_ch(self, channel: str) -> tuple[str, int | None] | None:
        if channel == "stop":                               # limit_stop_time порталу не нужен
            return None
        if self.cfg.kind == "reaction":
            return "reaction", None
        base = "finish" if self.cfg.kind == "finish" else "field"
        name = base if channel == "results" else base + "_board"
        return name, (None if base == "finish" else self.cfg.sector)

    def feed(self, channel: str, data: bytes, record: bool = True, now: float | None = None) -> list[dict]:
        ch = self.channels[channel]
        ch.bytes += len(data)
        pc = self._portal_ch(channel) if self.portal is not None else None
        if pc is not None:                                  # сначала — в очередь на портал (на диск)
            self.portal.enqueue(pc[0], pc[1], data)
        if record and self.cfg.raw:
            w = self._raw.get(channel) or self._raw.setdefault(
                channel, RawWriter(self.raw_dir, self.cfg.node, channel))
            w.write(data)
        if self.cfg.kind == "reaction":                      # ReacTime: не разбираем — сырой лог и портал
            ch.frames += 1
            return []
        deltas: list[dict] = []
        try:
            for item in ch.asm.push(ch.parser.feed(data)):
                ch.frames += 1
                if channel == "timer" and isinstance(item, ResultsPage) and not self._timer_hint:
                    self._timer_hint = True
                    log.warning("timer: по каналу таймера приходят результаты, а не время. "
                                "В FieldLynx у табло таймера включите Settings... -> Output Athlete Timer.")
                if channel == "stop":
                    deltas.extend(self.state.apply_stop(item))
                else:
                    deltas.extend(self.state.apply(item))
        except Exception:                                   # никогда не падаем
            log.exception("failed to process %d bytes on %s", len(data), channel)
        if deltas and self.lynx_rc is not None:
            try:
                self.lynx_rc.observe(deltas, now)
            except Exception:
                log.exception("lynx_rc")
        if deltas:
            try:
                self.journal.observe(deltas, now)
            except Exception:
                log.exception("journal")
            self._broadcast(deltas)
        return deltas

    def apply_reaction(self, heat) -> list[dict]:
        """Реакция от ReacTime (reactime.RtHeat): экранам фотофиниша и на портал (канал reaction, блок RIF)."""
        rows = [{"lane": r.lane, "bib": r.bib, "name": f"{r.last} {r.first}".strip(), "reaction": r.reaction,
                 "false_start": r.false_start} for r in heat.rows]
        deltas: list[dict] = []
        if self.cfg.kind == "finish":
            try:
                deltas = self.state.apply_reaction(heat.key, rows)
            except Exception:
                log.exception("реакция")
        if self.portal is not None and getattr(self, "send_reaction_to_portal", True):
            self.portal.enqueue("reaction", None, heat.rif().encode("utf-8"))
        if deltas:
            self._broadcast(deltas)
        return deltas

    def _new_asm(self, channel: str = "results"):
        if self.cfg.kind == "reaction":
            return None
        if self.cfg.kind == "finish":
            return FinishLynxAssembler()
        return FieldLynxAssembler("frame" if channel == "timer" else "trailer")

    def reset_channel(self, channel: str) -> None:
        """Новое соединение — новый разборщик (кодировка определяется заново)."""
        self.channels[channel].parser = LynxStreamParser(self.cfg.encoding)
        self.channels[channel].asm = self._new_asm(channel)

    # ---------- раздача ----------
    def rename(self, name: str) -> bool:
        """Название Сборщика: видно в Контроллере, на экранах и в отчёте; помнится для этого порта."""
        name = " ".join(name.split())[:40]
        if not name or name == self.cfg.node:
            return False
        log.info("переименован: %s -> %s", self.cfg.node, name)
        self.cfg.node = name
        save_name(self.cfg.home, self.cfg.ws_port, name)
        try:
            import ctypes
            ctypes.windll.kernel32.SetConsoleTitleW(f"LIMIT Сборщик · {name}")
        except Exception:
            pass
        msg = self.snapshot_msg()                     # экраны сразу видят новое имя
        for ws in list(self.clients):
            asyncio.ensure_future(self._send(ws, msg))
        return True

    def snapshot_msg(self) -> str:
        return json.dumps({"type": "snapshot", "node": self.cfg.node, "kind": self.cfg.kind, "profile": self.profile,
                           "seq": self.seq, "data": self.state.snapshot()}, ensure_ascii=False)

    def _broadcast(self, deltas: list[dict]) -> None:
        self.seq += 1
        msg = json.dumps({"type": "delta", "seq": self.seq, "items": deltas}, ensure_ascii=False)
        for ws in list(self.clients):
            asyncio.ensure_future(self._send(ws, msg))

    async def _send(self, ws, msg: str) -> None:
        try:
            await ws.send(msg)
        except Exception:
            self.clients.discard(ws)

    async def _ws_handler(self, ws) -> None:
        if self.cfg.uplink:                    # «LIMIT Портал»: только обмен ключом портала с соседями
            return await self._uplink_handler(ws)
        try:
            await ws.send(self.snapshot_msg())   # сразу полный снимок (ТЗ, п. 5.2)
        except websockets.exceptions.ConnectionClosed:
            return
        self.clients.add(ws)
        try:
            async for raw in ws:
                try:
                    msg = json.loads(raw)
                except ValueError:
                    continue
                if msg.get("type") == "snapshot":
                    await ws.send(self.snapshot_msg())
                elif msg.get("type") == "quit":              # новый Сборщик на этом же ПК просит место
                    peer = (ws.remote_address or ("",))[0]
                    if peer in ("127.0.0.1", "::1"):
                        log.warning("закрываюсь: на этом компьютере запущен новый Сборщик")
                        self.store.close()
                        import os
                        asyncio.get_running_loop().call_later(0.2, os._exit, 0)
                elif msg.get("type") == "portal_key_req":   # другой Сборщик без ключа (нет Контроллера)
                    if self.portal is not None and self.portal.key:
                        await ws.send(json.dumps({"type": "portal_key", "key": self.portal.key,
                                                  "at": self.portal.key_at, "confirmed": self.portal.confirmed}))
                elif msg.get("type") == "portal_key":       # Контроллер раздаёт ключ портала соревнования
                    self._portal_key_msg(msg, "Контроллера")
                elif msg.get("type") == "clear_heat":        # Контроллер: очистить результаты забега
                    self.clear_heat(msg.get("key") or [])
                elif msg.get("type") == "rename":            # Контроллер: своё название («Длина», «Ядро»…)
                    self.rename(str(msg.get("name") or ""))
                elif msg.get("type") == "profile":           # команда Контроллера: другое мероприятие
                    if not self.set_profile(str(msg.get("name") or "")):
                        await ws.send(self.snapshot_msg())
                elif msg.get("type") == "journal":           # для отчёта Контроллера
                    await ws.send(json.dumps({"type": "journal", "node": self.cfg.node, "kind": self.cfg.kind,
                                              "profile": self.profile, "entries": self.store.journal(),
                                              "events": self.store.snapshot()["events"]}, ensure_ascii=False))
                elif msg.get("type") == "status":
                    await ws.send(json.dumps({"type": "status", **self.status()}, ensure_ascii=False))
        except websockets.exceptions.ConnectionClosed:
            pass                                  # экран закрыли или пропала сеть — это нормально
        finally:
            self.clients.discard(ws)

    def status(self) -> dict:
        return {"node": self.cfg.node, "kind": self.cfg.kind,
                "channels": {n: {"connected": c.connected, "frames": c.frames,
                                 "encoding": c.parser.encoding} for n, c in self.channels.items()},
                "db": self.store.counts(), "clients": len(self.clients)}

    def _portal_key_msg(self, msg: dict, who: str, at: float | None = None) -> bool:
        """Ключ от Контроллера / соседа. confirmed — в Контроллере нажали «ОК» (видно соревнование) сегодня."""
        p = self.portal
        k = str(msg.get("key") or "").strip()
        if p is None or not k or len(k) > 200:
            return False
        conf = bool(msg.get("confirmed"))
        if k != p.key:
            p.set_key(k, at=at, confirmed=conf)
            log.info("портал: ключ получен от %s%s", who, "" if conf else " (ждёт подтверждения)")
            return True
        if conf and not p.confirmed:
            p.confirm()
            return True
        return False

    async def _uplink_handler(self, ws) -> None:
        try:
            async for raw in ws:
                try:
                    msg = json.loads(raw)
                except ValueError:
                    continue
                if msg.get("type") == "portal_key_req" and self.portal is not None and self.portal.key:
                    await ws.send(json.dumps({"type": "portal_key", "key": self.portal.key, "at": self.portal.key_at,
                                              "confirmed": self.portal.confirmed}))
                elif msg.get("type") == "portal_key":
                    self._portal_key_msg(msg, "Контроллера")
        except websockets.exceptions.WebSocketException:
            pass

    # ---------- ключ портала без Контроллера: от соседних Сборщиков ----------
    async def _portal_peers(self, every: float = 10.0) -> None:
        """Ключ ввели в окне одного Сборщика — остальные в сети берут его сами (новее — побеждает).
        Запасной путь, когда Контроллера нет; с Контроллером ключ приходит от него."""
        from ..net.discovery import Listener
        lst = Listener()
        try:
            await lst.start()
        except OSError:
            log.info("портал: соседние Сборщики не слышны (порт обнаружения занят)")
            return
        me = f"{self._install_id()}:{self.cfg.ws_port}"
        try:
            while True:
                await asyncio.sleep(every)
                p = self.portal
                for m in lst.alive("collector") + lst.alive("uplink"):
                    if m.get("id") == me or not m.get("pk"):
                        continue
                    same = m.get("pk") == portal_fp(p)
                    if same and not (m.get("pkc") and not p.confirmed):
                        continue                         # тот же ключ (и подтверждён у нас или не у соседа)
                    if not same and float(m.get("pkt") or 0) <= p.key_at:
                        continue
                    try:
                        async with websockets.connect(f"ws://{m['ip']}:{m['port']}", open_timeout=3) as ws:
                            await ws.send(json.dumps({"type": "portal_key_req"}))
                            for _ in range(5):
                                r = json.loads(await asyncio.wait_for(ws.recv(), 3))
                                if r.get("type") == "portal_key":
                                    break
                            k = str(r.get("key") or "").strip()
                    except Exception as e:
                        log.debug("портал: ключ от %s не получен: %r", m.get("name"), e)
                        continue
                    from .portal import fingerprint
                    if k and fingerprint(k) == m.get("pk"):
                        self._portal_key_msg({"key": k, "confirmed": bool(r.get("confirmed"))},
                                             f"Сборщика «{m.get('name', '')}»",
                                             at=float(r.get("at") or m.get("pkt") or 0) or None)
                        break
        finally:
            lst.close()

    # ---------- источники ----------
    async def _connect_loop(self, channel: str, port: int) -> None:
        """FieldLynx слушает, Сборщик подключается; переподключение каждые 3 сек."""
        while True:
            try:
                reader, writer = await asyncio.open_connection(self.cfg.host, port)
            except OSError:
                await asyncio.sleep(self.cfg.reconnect)
                continue
            log.info("%s: connected to %s:%d", channel, self.cfg.host, port)
            await self._pump(channel, reader)
            writer.close()
            await asyncio.sleep(self.cfg.reconnect)

    async def _pump(self, channel: str, reader: asyncio.StreamReader) -> None:
        ch = self.channels[channel]
        self.reset_channel(channel)
        ch.connected = True
        ch.connected_at = time.time()
        ch.bytes = 0
        try:
            while data := await reader.read(65536):
                self.feed(channel, data)
        except (ConnectionError, OSError):
            pass
        finally:
            ch.connected = False
            log.info("%s: disconnected", channel)

    async def _listen(self, channel: str, port: int):
        async def handle(reader, writer):
            log.info("%s: Lynx connected from %s", channel, writer.get_extra_info("peername"))
            await self._pump(channel, reader)
            writer.close()
        srv = await asyncio.start_server(handle, self.cfg.host, port)
        self._servers.append(srv)
        return srv

    async def adopt(self, channel: str, reader, writer) -> None:
        """Подключение Lynx, принятое при автопоиске, — сразу в работу (без переподключения)."""
        log.info("%s: Lynx connected (автопоиск)", channel)
        await self._pump(channel, reader)
        writer.close()

    async def replay(self, path: Path, speed: float = 1.0, loop: bool = False) -> None:
        channel = channel_of(path)
        while True:
            self.reset_channel(channel)
            last = 0.0
            for t, chunk in read_records(path):
                await asyncio.sleep(max(0.0, (t - last) / speed))
                last = t
                self.feed(channel, chunk, record=False)
            if not loop:
                return

    async def demo(self, loop: bool = True, fast: bool = False) -> None:
        while True:
            for ch in self.channels:
                self.reset_channel(ch)
            steps = demo_mod.scenario_finish(fast=fast) if self.cfg.kind == "finish" \
                else demo_mod.scenario(fast=fast)
            for step in steps:
                await asyncio.sleep(step.delay)
                self.feed(step.channel, step.data, record=False)
            if not loop:
                return

    def _silent_hint(self, channel: str) -> str:
        if self.cfg.kind == "finish" and channel == "timer":
            return ("Это нормально, пока не запущено время забега: табло limit_time шлёт только "
                    "бегущее время. Проверьте: Табло -> Старт (Alt+R).")
        if self.cfg.kind == "finish":
            return ("Это нормально, пока в FinishLynx ничего не происходит: данные идут только "
                    "при событиях. Откройте забег — уйдёт стартовый протокол. Если пусто — у табло "
                    "limit «Время работы» должно быть «Выкл.» (время идёт через табло limit_time).")
        if self.cfg.listen:
            return ("Это нормально, пока на секторе нет событий. Вызовите спортсмена или "
                    "запустите таймер попытки. Если и тогда пусто — проверьте скрипт табло "
                    "и его Settings... (Auto Display / Output Athlete Timer).")
        return ("Проверьте: 1) не подключена ли к этому порту другая программа (Табло/ResulTV, "
                "портал) — Lynx может отдавать данные только первому; 2) у табло включены "
                "Auto Display и статус «Отображает». Надёжнее режим connect (Collector.vbs).")

    async def watch(self, every: float = 15.0, silent_after: float = 30.0) -> None:
        """Раз в 15 сек — короткий статус в окне; предупреждение, если Lynx
        подключён, но молчит (чаще всего порт уже занят программой «Табло»)."""
        last = None
        warned: set[str] = set()
        while True:
            await asyncio.sleep(every)
            parts = []
            for n, c in self.channels.items():
                state = "подключён" if c.connected else "нет связи"
                parts.append(f"{n}: {state}, {c.bytes} байт, кадров {c.frames}")
                if c.connected and c.bytes == 0 and time.time() - c.connected_at > silent_after:
                    if n not in warned:
                        warned.add(n)
                        log.warning("%s: соединение есть, но данных нет %d сек. %s", n,
                                    int(time.time() - c.connected_at), self._silent_hint(n))
                elif c.bytes:
                    warned.discard(n)
                if (not c.connected and (self.cfg.listen or self.cfg.kind == "finish")
                        and time.time() - self.started > silent_after and f"wait-{n}" not in warned):
                    warned.add(f"wait-{n}")
                    if self.cfg.kind == "finish":
                        port = self.cfg.finish_port if n == "results" else self.cfg.finish_timer_port
                    else:
                        port = self.cfg.results_port if n == "results" else self.cfg.timer_port
                    log.warning("%s: Lynx ещё не подключился. Проверьте в Lynx табло этого канала: "
                                "network (connect), IP 127.0.0.1, порт %d, Юникод; после правки "
                                "настроек FieldLynx нужен перезапуск.", n, port)
            line = " | ".join(parts) + f" | экранов: {len(self.clients)}"
            if line != last:
                log.info("статус: %s", line)
                last = line

    async def _journal_tick(self) -> None:
        while True:
            await asyncio.sleep(0.5)
            try:
                self.journal.tick()
            except Exception:
                log.exception("journal tick")

    async def run(self, replay: Path | None = None, speed: float = 1.0,
                  loop: bool = False, demo: bool = False) -> None:
        server = await websockets.serve(self._ws_handler, self.cfg.ws_host, self.cfg.ws_port)
        if not self.cfg.ws_port:
            self.cfg.ws_port = list(server.sockets)[0].getsockname()[1]
        log.info("WebSocket on %s:%d", self.cfg.ws_host, self.cfg.ws_port)
        tasks = [self.watch(), self._journal_tick()]
        if self.portal is not None:
            tasks.append(self.portal.run())
        if self.images is not None:
            tasks.append(self.images.run())
        if self.lynx_rc is not None:
            tasks.append(self.lynx_rc.run())
            if self.cfg.announce:
                tasks.append(self._portal_peers())
        if self.cfg.announce:
            from ..net.discovery import announce_forever
            tasks.append(announce_forever(lambda: {
                "role": "uplink" if self.cfg.uplink else "collector", "id": f"{self._install_id()}:{self.cfg.ws_port}", "name": self.cfg.node,
                "kind": self.cfg.kind, "port": self.cfg.ws_port, "screens": len(self.clients),
                "profile": self.profile, "version": _ver(),
                "portal": ({k: v for k, v in self.portal.status().items() if k in ("state", "text", "level", "queue")}
                           if self.portal is not None else {}),
                "images": ({k: v for k, v in self.images.cached.items() if k != "folder"}
                           if self.images is not None else {}),
                "pk": portal_fp(self.portal), "pkt": (self.portal.key_at if self.portal is not None else 0),
                "pkc": bool(self.portal is not None and self.portal.confirmed)}))
        if replay:
            tasks.append(self.replay(replay, speed, loop))
        elif demo and self.cfg.kind != "reaction":
            tasks.append(self.demo(loop=True))
        elif self.cfg.kind == "reaction":
            pass                                       # реакцию спрашивает Hub у ReacTime (reactime.py)
        elif self.cfg.kind == "finish":
            await self._listen("results", self.cfg.finish_port)
            await self._listen("timer", self.cfg.finish_timer_port)
            try:
                await self._listen("stop", self.cfg.finish_stop_port)
            except OSError:
                log.warning("limit_stop_time: порт %d занят — время победителя по лучу не будет", self.cfg.finish_stop_port)
            log.info("waiting for FinishLynx on %s:%d (результаты) and %d (время)",
                     self.cfg.host, self.cfg.finish_port, self.cfg.finish_timer_port)
        elif self.cfg.listen:
            await self._listen("results", self.cfg.results_port)
            await self._listen("timer", self.cfg.timer_port)
        else:
            tasks += [self._connect_loop("results", self.cfg.results_port),
                      self._connect_loop("timer", self.cfg.timer_port)]
        try:
            await asyncio.gather(*tasks)
        finally:
            server.close()
            for srv in self._servers:                  # порты Lynx — освободить (автопоиск ищет заново)
                srv.close()


def portal_fp(link) -> str:
    from .portal import fingerprint
    return fingerprint(link.key) if link is not None else ""


NAMES_FILE = "collector_names.json"


def saved_name(home, port: int) -> str:
    """Название, которое дали в Контроллере Сборщику на этом порту ("" — не давали)."""
    try:
        return str(json.loads((Path(home) / NAMES_FILE).read_text(encoding="utf-8")).get(str(port), ""))
    except (OSError, ValueError, AttributeError):
        return ""


def save_name(home, port: int, name: str) -> None:
    f = Path(home) / NAMES_FILE
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d[str(port)] = name
    try:
        f.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError:
        pass

