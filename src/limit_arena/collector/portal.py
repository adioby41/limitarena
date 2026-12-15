"""Отправка сырого потока Lynx на портал БФЛА (ТЗ «Сборщик LIMIT → портал БФЛА», 08.12.2026).

Сборщик сам открывает исходящее wss-соединение, портал проверяет ключ соревнования.
Всё, что пришло от Lynx, сначала ложится в очередь на диске (outbox) и удаляется только после ack.
Каналы: finish, finish_board, field (nb), field_board (nb), reaction. В каждом — строгий порядок seq.
"""
from __future__ import annotations

import asyncio
import base64
import datetime as dt
import json
import logging
import secrets
import sqlite3
import ssl
import threading
import time
from pathlib import Path

log = logging.getLogger("portal")

DEFAULT_URL = "wss://portal.bfla.eu/ws/lynx-ingest/"
CHUNK = 64 * 1024                 # не больше 64 КБ байтов Lynx в одном сообщении
BOARD = ("finish_board", "field_board")
BOARD_STALE = 10.0                # табло: при восстановлении связи старше 10 с не нужно
MAX_QUEUE = 200 * 1024 * 1024     # 200 МБ — дальше старое табло выбрасывается
WINDOW = 256                      # сколько кусков канала в пути без подтверждения
BACKOFF = (1, 2, 4, 8, 15)
ERRORS = {
    "bad_key": "Ключ портала не подходит",
    "not_today": "Соревнование по ключу не сегодня",
    "not_live": "Секретарь не включил приём Lynx",
    "too_fast": "Портал просит помедленнее",
    "channel_busy": "Этот канал уже передаёт другой ноутбук",
}
RETRY = {"not_today": 300.0, "not_live": 30.0, "too_fast": 10.0, "channel_busy": 30.0}
CH_NAMES = {"finish": "Фотофиниш", "finish_board": "Фотофиниш (время)", "field": "Сектор {nb}",
            "field_board": "Сектор {nb} (таймер)", "reaction": "ReacTime"}


def mask(key: str) -> str:
    """Ключ в логах и окне — начало и 4 последних символа: видно, что ключ сменился."""
    key = (key or "").strip()
    if not key:
        return ""
    return key[:8] + "…" + key[-4:] if len(key) > 16 else key[:8] + "…"


def load_key(home: Path) -> str:
    try:
        return (home / "portal.key").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def save_key(home: Path, key: str) -> None:
    (home / "portal.key").write_text(key.strip() + "\n", encoding="utf-8")


# ---------- подтверждение ключа (Дима, 15.12.2026) ----------
# Старый ключ в Контроллере не должен разослать чужие стартовые и результаты: ключ работает, только когда его
# подтвердили сегодня — «ОК» в Контроллере (видно название соревнования), ввод ключа в окне Сборщика или
# --portal-key. До подтверждения данные копятся в очереди на диске и уходят после него.
CONFIRM_FILE = "portal_confirm.json"


def today() -> str:
    return dt.date.today().isoformat()


def load_confirm(home: Path) -> dict:
    try:
        d = json.loads((Path(home) / CONFIRM_FILE).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save_confirm(home: Path, key: str) -> None:
    try:
        (Path(home) / CONFIRM_FILE).write_text(json.dumps({"fp": fingerprint(key), "day": today()}), encoding="utf-8")
    except OSError:
        log.warning("портал: не сохранить подтверждение ключа")


def is_confirmed(home: Path, key: str) -> bool:
    d = load_confirm(home)
    return bool(key) and d.get("fp") == fingerprint(key) and d.get("day") == today()


def confirmed_key(home: Path) -> str:
    k = load_key(home)
    return k if is_confirmed(home, k) else ""


async def probe(key: str, url: str = DEFAULT_URL, app: str = "LimitControl", timeout: float = 10.0) -> dict:
    """Чей ключ: отдельное подключение без каналов, hello — {"ok", "competition", "text"}. Данные не шлются."""
    from websockets.asyncio.client import connect
    kw = {"additional_headers": {"Authorization": f"Bearer {key.strip()}"}, "open_timeout": timeout}
    if url.startswith("wss://"):
        kw["ssl"] = ssl.create_default_context()
    try:
        async with connect(url, **kw) as ws:
            await ws.send(json.dumps({"t": "hello", "v": 1, "node": "Контроллер", "app": app, "session": "probe",
                                      "channels": []}, ensure_ascii=False))
            msg = json.loads(await asyncio.wait_for(ws.recv(), timeout))
    except Exception as e:
        return {"ok": False, "competition": "", "text": f"нет связи с порталом ({e.__class__.__name__})"}
    if msg.get("t") == "welcome":
        return {"ok": True, "competition": str(msg.get("competition") or ""), "text": "портал на связи"}
    if msg.get("t") == "error":
        return {"ok": False, "competition": str(msg.get("competition") or ""),
                "text": ERRORS.get(msg.get("code"), msg.get("code") or "ошибка")}
    return {"ok": False, "competition": "", "text": f"ответ портала: {msg.get('t')}"}


def fingerprint(key: str) -> str:
    """Отпечаток ключа для объявлений в сети (сам ключ не объявляется)."""
    import hashlib
    return hashlib.sha256(key.strip().encode()).hexdigest()[:12] if key.strip() else ""


def key_time(home: Path) -> float:
    try:
        return (home / "portal.key").stat().st_mtime
    except OSError:
        return 0.0


def session_id(home: Path) -> str:
    f = home / "portal.session"
    try:
        s = f.read_text(encoding="utf-8").strip()
        if s:
            return s
    except OSError:
        pass
    s = secrets.token_hex(16)
    try:
        f.write_text(s + "\n", encoding="utf-8")
    except OSError:
        pass
    return s


def _iso(ts: float) -> str:
    return dt.datetime.fromtimestamp(ts).astimezone().isoformat(timespec="milliseconds")


def _key(ch: str, nb: int | None) -> str:
    return f"{ch}:{nb}" if nb else ch


class _Res:
    def __init__(self, rows, rowcount):
        self._rows, self.rowcount = rows, rowcount

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return self._rows

    def __iter__(self):
        return iter(self._rows)


class _LockedDB:
    """Одно соединение sqlite читают два потока (окно и цикл Сборщика): каждый запрос целиком под замком,
    иначе курсоры перемешиваются и COUNT(*) возвращает None (падение 15.12.2026)."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn, self.lock = conn, threading.RLock()

    def execute(self, sql: str, args=()):
        with self.lock:
            cur = self.conn.execute(sql, args)
            return _Res(cur.fetchall(), cur.rowcount)

    def close(self) -> None:
        with self.lock:
            self.conn.close()


class Outbox:
    """Очередь на диске: кусок пишется до отправки, удаляется после ack. seq не сбрасывается."""

    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = _LockedDB(sqlite3.connect(str(path), isolation_level=None, check_same_thread=False))
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.execute("CREATE TABLE IF NOT EXISTS outbox (ch TEXT, nb INTEGER, seq INTEGER, at REAL, data BLOB,"
                        " sent_at REAL, PRIMARY KEY (ch, nb, seq))")
        self.db.execute("CREATE TABLE IF NOT EXISTS seqs (ch TEXT, nb INTEGER, last INTEGER, PRIMARY KEY (ch, nb))")

    def add(self, ch: str, nb: int | None, data: bytes, at: float) -> list[int]:
        nb = nb or 0
        row = self.db.execute("SELECT last FROM seqs WHERE ch=? AND nb=?", (ch, nb)).fetchone()
        last = row[0] if row else 0
        out = []
        self.db.execute("BEGIN")
        try:
            for i in range(0, len(data), CHUNK):
                last += 1
                self.db.execute("INSERT INTO outbox VALUES (?,?,?,?,?,NULL)", (ch, nb, last, at, data[i:i + CHUNK]))
                out.append(last)
            self.db.execute("INSERT OR REPLACE INTO seqs VALUES (?,?,?)", (ch, nb, last))
            self.db.execute("COMMIT")
        except Exception:
            self.db.execute("ROLLBACK")
            raise
        return out

    def last_seq(self, ch: str, nb: int | None) -> int:
        row = self.db.execute("SELECT last FROM seqs WHERE ch=? AND nb=?", (ch, nb or 0)).fetchone()
        return row[0] if row else 0

    def bump(self, ch: str, nb: int | None, last: int) -> None:
        """Портал уже принял больше (другой ноутбук/переустановка): дальше — после его last."""
        if last > self.last_seq(ch, nb):
            self.db.execute("INSERT OR REPLACE INTO seqs VALUES (?,?,?)", (ch, nb or 0, int(last)))

    def ack(self, ch: str, nb: int | None, seq: int) -> int:
        return self.db.execute("DELETE FROM outbox WHERE ch=? AND nb=? AND seq<=?", (ch, nb or 0, int(seq))).rowcount

    def pending(self, ch: str, nb: int | None, after: int, limit: int) -> list[tuple[int, float, bytes]]:
        return self.db.execute("SELECT seq, at, data FROM outbox WHERE ch=? AND nb=? AND seq>? ORDER BY seq LIMIT ?",
                               (ch, nb or 0, after, limit)).fetchall()

    def first(self, ch: str, nb: int | None) -> int | None:
        row = self.db.execute("SELECT MIN(seq) FROM outbox WHERE ch=? AND nb=?", (ch, nb or 0)).fetchone()
        return row[0]

    def drop_stale_board(self, now: float, ttl: float = BOARD_STALE) -> int:
        n = 0
        for ch in BOARD:
            n += self.db.execute("DELETE FROM outbox WHERE ch=? AND at<?", (ch, now - ttl)).rowcount
        return n

    def count(self, older_than: float | None = None, channels=None) -> int:
        """Сколько ждёт. channels — только каналы этого запуска: тот же Сборщик мог раньше работать
        с FieldLynx, его данные сектора ждут своего режима и в очередь фотофиниша не считаются."""
        where, args = [], []
        if older_than is not None:
            where.append("at<?")
            args.append(older_than)
        if channels is not None:
            where.append("(" + " OR ".join(["(ch=? AND nb=?)"] * len(channels) or ["0"]) + ")")
            for c, n in channels:
                args += [c, n or 0]
        sql = "SELECT COUNT(*) FROM outbox" + (" WHERE " + " AND ".join(where) if where else "")
        row = self.db.execute(sql, args).fetchone()
        return int(row[0]) if row else 0

    def size(self) -> int:
        row = self.db.execute("SELECT COALESCE(SUM(LENGTH(data)),0) FROM outbox").fetchone()
        return int(row[0]) if row else 0

    def trim(self, limit: int = MAX_QUEUE) -> bool:
        """Очередь больше лимита: выбросить старое табло (результаты не трогать). True — было переполнение."""
        if self.size() <= limit:
            return False
        for ch in BOARD:
            while self.size() > limit:
                row = self.db.execute("SELECT nb, seq FROM outbox WHERE ch=? ORDER BY at LIMIT 1", (ch,)).fetchone()
                if not row:
                    break
                self.db.execute("DELETE FROM outbox WHERE ch=? AND nb=? AND seq<=?", (ch, row[0], row[1] + 500))
        return True

    def close(self) -> None:
        self.db.close()


class PortalLink:
    """Одно соединение на Сборщик; все его каналы идут по нему."""

    def __init__(self, home: Path, key: str, node: str, channels: list[tuple[str, int | None]],
                 url: str = DEFAULT_URL, app: str = "LimitCollector", insecure_for_tests: bool = False) -> None:
        if not url.startswith("wss://") and not insecure_for_tests:
            raise ValueError("Портал: только wss:// (защищённое соединение)")
        self.home, self.key, self.node, self.url, self.app = home, key.strip(), node, url, app
        self.channels = list(channels)
        self.session = session_id(home)
        self.key_at = key_time(home) if self.key else 0.0   # когда ключ задан — новее побеждает в сети
        self.outbox = Outbox(home / "data" / "portal_outbox.db")
        self.insecure_for_tests = insecure_for_tests
        self.state = "connecting" if self.key else "off"   # off | connecting | live | down | error
        self.message = "" if self.key else "выключено: нет ключа портала"
        self.since = 0.0                                    # нет связи с этого момента
        self.competition = ""
        self.overflow = False
        self.stats = {_key(c, n): {"sent": 0, "acked": 0, "last_ack": 0.0} for c, n in self.channels}
        self._acked: dict[str, int] = {}
        self._sent: dict[str, int] = {}
        self._wake = asyncio.Event()
        self._probe: asyncio.Future | None = None
        self._ws = None

    def add_channel(self, ch: str, nb: int | None = None) -> None:
        """Новый канал на ходу (ReacTime подключился к Сборщику фотофиниша): переподключиться с новым hello."""
        if (ch, nb) in self.channels:
            return
        self.channels.append((ch, nb))
        self.stats[_key(ch, nb)] = {"sent": 0, "acked": 0, "last_ack": 0.0}
        log.info("портал: добавлен канал %s", ch)
        if self.key:
            self._reconnect()                            # портал читает каналы при подключении — заново

    # ---------- приём от Lynx ----------
    def enqueue(self, ch: str, nb: int | None, data: bytes, at: float | None = None) -> None:
        if not self.key or (ch, nb) not in self.channels or not data:
            return
        try:
            self.outbox.add(ch, nb, data, at or time.time())
            if self.outbox.trim():
                if not self.overflow:
                    log.warning("очередь портала больше 200 МБ — старое табло выброшено")
                self.overflow = True
        except Exception:
            log.exception("outbox")
        self._wake.set()

    # ---------- состояние для окна ----------
    def status(self) -> dict:
        # в пути всегда есть свежие куски (табло 10 раз в секунду) — очередь это то, что ждёт дольше 3 с
        q_all = self.outbox.count(channels=self.channels)
        q = q_all if self.state != "live" else self.outbox.count(older_than=time.time() - 3.0, channels=self.channels)
        if self.state == "live":
            text = "на связи" + (f", в очереди {q}" if q else "")
        elif self.state == "wait":
            text = "ждёт подтверждения ключа (Контроллер или «Подтвердить» здесь)" + (f", в очереди {q}" if q else "")
        elif self.state == "off":
            text = self.message or "выключено"
        elif self.state == "error":
            text = self.message
        else:
            since = dt.datetime.fromtimestamp(self.since).strftime("%H:%M") if self.since else ""
            text = (f"нет связи с {since}" if since else "подключаюсь") + (f", в очереди {q}" if q else "") \
                + (f" — {self.message}" if self.message else "")
        level = "green"
        if self.state in ("error",) or (self.state != "live" and self.since and time.time() - self.since > 60):
            level = "red"
        elif q or self.state != "live":
            level = "yellow"
        if self.state == "off":
            level = "grey"
        elif self.state == "wait":
            level = "yellow"
        return {"state": self.state, "text": text, "level": level, "queue": q_all, "overflow": self.overflow,
                "competition": self.competition, "key": mask(self.key), "channels": self.stats}

    @property
    def confirmed(self) -> bool:
        return is_confirmed(self.home, self.key)

    def confirm(self) -> None:
        """Ключ подтверждён сегодня (Контроллер «ОК», ввод в окне Сборщика): можно отправлять и брать стартовые."""
        if not self.key:
            return
        was = self.confirmed
        save_confirm(self.home, self.key)
        if not was:
            log.info("портал: ключ %s подтверждён — работаю", mask(self.key))
        self._reconnect()

    def set_key(self, key: str, at: float | None = None, confirmed: bool = False) -> None:
        self.key = key.strip()
        save_key(self.home, self.key)
        if confirmed and self.key:
            save_confirm(self.home, self.key)
        self.key_at = at or time.time()
        self.state, self.message = ("connecting", "") if self.key else ("off", "выключено: нет ключа портала")
        log.info("портал: новый ключ %s", mask(self.key))
        # портал читает ключ только при подключении: открытое (или открывающееся) соединение
        # со старым ключом закрываем — run() подключится заново с новым
        self._reconnect()

    def _reconnect(self) -> None:
        loop = getattr(self, "loop", None)
        if loop is not None:
            def kick():
                self._wake.set()
                if self._ws is not None:
                    asyncio.ensure_future(self._ws.close())
            try:
                if asyncio.get_running_loop() is loop:
                    kick()
                    return
            except RuntimeError:
                pass
            loop.call_soon_threadsafe(kick)
        else:
            self._wake.set()

    async def check(self, timeout: float = 10.0) -> str:
        """«Проверить связь»: отдельное подключение, hello — и что ответил портал."""
        try:
            async with self._connect() as ws:
                await ws.send(json.dumps(self._hello(), ensure_ascii=False))
                msg = json.loads(await asyncio.wait_for(ws.recv(), timeout))
        except Exception as e:
            return f"нет ответа: {e.__class__.__name__}: {e}"
        if msg.get("t") == "welcome":
            return f"портал на связи: {msg.get('competition', '')}"
        if msg.get("t") == "error":
            return ERRORS.get(msg.get("code"), msg.get("code") or "ошибка")
        return f"ответ портала: {msg.get('t')}"

    # ---------- соединение ----------
    def _hello(self) -> dict:
        return {"t": "hello", "v": 1, "node": self.node, "app": self.app, "session": self.session,
                "channels": [{"ch": c, "nb": n} if n else {"ch": c} for c, n in self.channels]}

    def _connect(self):
        from websockets.asyncio.client import connect
        kw = {"additional_headers": {"Authorization": f"Bearer {self.key}"},
              "ping_interval": 20, "ping_timeout": 25, "open_timeout": 15, "max_size": 2 ** 22}
        if self.url.startswith("wss://"):
            kw["ssl"] = ssl.create_default_context()          # сертификат проверяется всегда
        return connect(self.url, **kw)

    def call(self, coro_fn, done=None) -> None:
        """Из окна (другой поток): выполнить в цикле Сборщика; done(result) — в потоке цикла."""
        loop = getattr(self, "loop", None)
        if loop is None:
            return
        def go():
            fut = asyncio.ensure_future(coro_fn())
            if done:
                fut.add_done_callback(lambda f: done(f.result() if not f.exception() else str(f.exception())))
        loop.call_soon_threadsafe(go)

    async def run(self) -> None:
        self.loop = asyncio.get_running_loop()
        attempt = 0
        while True:
            if not self.key:
                self.state = "off"
                self._wake.clear()
                await self._wake.wait()
                continue
            if not self.confirmed:                          # старый ключ не должен сам уйти на портал
                if self.state != "wait":
                    log.info("портал: ключ %s ждёт подтверждения (Контроллер «ОК» или «Подтвердить» в окне Сборщика)",
                             mask(self.key))
                self.state, self.message = "wait", ""
                self._wake.clear()
                try:
                    await asyncio.wait_for(self._wake.wait(), 30)
                except asyncio.TimeoutError:
                    pass
                continue
            wait = None
            conn_key = self.key
            try:
                async with self._connect() as ws:
                    self._ws = ws
                    attempt = 0
                    if self.key != conn_key:              # ключ сменился, пока подключались
                        log.info("портал: ключ сменился при подключении — переподключаюсь с новым")
                        continue
                    wait = await self._session(ws, conn_key)
            except asyncio.CancelledError:
                raise
            except Exception as e:
                if self.state == "live" or not self.since:
                    self.since = time.time()
                why = e.__class__.__name__
                rc = getattr(e, "rcvd", None)              # код закрытия от портала: 1011 — сбой на портале
                if rc is not None:
                    why += f" {rc.code}" + (f" {rc.reason}" if rc.reason else "")
                elif hasattr(e, "rcvd"):
                    why += " (портал оборвал соединение без кода)"
                if self.state != "down" or self.message != why:
                    log.info("портал: нет связи (%s)", why)
                self.state = "down"
                self.message = why
            finally:
                self._ws = None
            if self.state == "live":
                self.state, self.since = "down", time.time()
            if self.key != conn_key:                             # закрыли из-за нового ключа — сразу заново
                attempt = 0
                continue
            if wait == "stop":                                   # bad_key — ждать новый ключ
                self._wake.clear()
                key = self.key
                while self.key == key:
                    self._wake.clear()
                    await self._wake.wait()
                continue
            delay = wait if isinstance(wait, float) else BACKOFF[min(attempt, len(BACKOFF) - 1)]
            attempt += 1
            await asyncio.sleep(delay)

    async def _session(self, ws, conn_key: str | None = None):
        await ws.send(json.dumps(self._hello(), ensure_ascii=False))
        first = json.loads(await asyncio.wait_for(ws.recv(), 15))
        if conn_key is not None and self.key != conn_key:   # новый ключ пришёл во время hello
            log.info("портал: ключ сменился — переподключаюсь с новым")
            return None
        if first.get("t") == "error":
            return self._error(first)
        if first.get("t") != "welcome":
            raise ConnectionError(f"ожидался welcome, пришло {first.get('t')}")
        self.competition = str(first.get("competition") or "")
        last = first.get("last") or {}
        self._sent.clear()
        self._acked.clear()
        dropped = self.outbox.drop_stale_board(time.time())
        if dropped:
            log.info("портал: старое табло не отправляется (%d кусков)", dropped)
        for c, n in self.channels:
            k = _key(c, n)
            got = int(last.get(k, 0) or 0)
            self.outbox.ack(c, n, got)               # портал уже принял — из очереди
            self.outbox.bump(c, n, got)
            self._acked[k] = self._sent[k] = got
        self.state, self.message, self.since = "live", "", 0.0
        log.info("портал: на связи, %s · ключ %s", self.competition, mask(self.key))
        sender = asyncio.ensure_future(self._sender(ws))
        try:
            async for raw in ws:
                msg = json.loads(raw)
                t = msg.get("t")
                if t == "ack":
                    c, n, seq = msg.get("ch"), msg.get("nb") or None, int(msg.get("seq") or 0)
                    k = _key(c, n)
                    self.outbox.ack(c, n, seq)
                    self._acked[k] = max(self._acked.get(k, 0), seq)
                    st = self.stats.setdefault(k, {"sent": 0, "acked": 0, "last_ack": 0.0})
                    st["acked"], st["last_ack"] = self._acked[k], time.time()
                    self._wake.set()
                elif t == "error":
                    return self._error(msg)
        finally:
            sender.cancel()
        return None

    def _error(self, msg: dict):
        code = str(msg.get("code") or "")
        self.message = ERRORS.get(code, code or "ошибка портала")
        if code == "channel_busy":          # тот же канал уже шлёт другой ноутбук (два «сектора 1», два фотофиниша)
            ch = CH_NAMES.get(str(msg.get("ch") or ""), str(msg.get("ch") or "канал")).format(nb=msg.get("nb") or "")
            by = str(msg.get("by") or "").strip()
            self.message = f"{ch} уже передаёт другой ноутбук" + (f" («{by}»)" if by else "") \
                + " — проверьте номер сектора в Lynx; данные копятся"
        log.warning("портал: %s", self.message)
        if code == "bad_key":
            self.state = "error"
            return "stop"
        self.state = "error" if code in ("not_today", "channel_busy") else "down"
        if not self.since:
            self.since = time.time()
        return RETRY.get(code, 15.0)

    async def _sender(self, ws) -> None:
        """По каждому каналу — строго по порядку seq; каналы друг друга не держат (окно на канал)."""
        while True:
            self._wake.clear()
            busy = False
            now = time.time()
            for c, n in self.channels:
                k = _key(c, n)
                room = WINDOW - (self._sent.get(k, 0) - self._acked.get(k, 0))
                if room <= 0:
                    continue
                rows = self.outbox.pending(c, n, self._sent.get(k, 0), room)
                for seq, at, data in rows:
                    if c in BOARD and now - at > BOARD_STALE:   # табло устарело — не нужно
                        self.outbox.ack(c, n, seq)
                        self._sent[k] = seq
                        continue
                    msg = {"t": "data", "ch": c, "seq": seq, "at": _iso(at), "b64": base64.b64encode(data).decode()}
                    if n:
                        msg["nb"] = n
                    await ws.send(json.dumps(msg))
                    self._sent[k] = seq
                    self.stats.setdefault(k, {"sent": 0, "acked": 0, "last_ack": 0.0})["sent"] = seq
                    busy = True
            if not busy:
                try:
                    await asyncio.wait_for(self._wake.wait(), 1.0)
                except asyncio.TimeoutError:
                    pass
            else:
                await asyncio.sleep(0)
