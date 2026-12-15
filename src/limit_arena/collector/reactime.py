"""Реакция ReacTime сама: Сборщик стоит на месте FinishLynx в «FinishLynx RIF Port» ReacTime и спрашивает реакцию.

Записано 15.12.2026 (ReacTime Championship 2.04 ↔ FinishLynx), подробно — docs/reactime_rif_protocol.md:
  * ReacTime: File → Options → Database → FinishLynx RIF Port = Network (connect), 127.0.0.1, порт 1998;
    ReacTime подключается и ждёт, сам ничего не шлёт;
  * запрос FinishLynx — 41 байт: служебная шапка Lynx (постоянная) + SOH «RRQ» STX «0,0,0» EOT
    (0,0,0 — текущий забег ReacTime; в ReacTime стоит «Ignore event,round,heat numbers»);
  * ответ: SOH «RRP» STX, строка забега «29,3,1,название», строки «,номер,дорожка,фамилия,имя,команда,реакция» EOT.
Сборщик спрашивает раз в секунду; изменилась реакция — экраны и портал получают её сразу после выстрела.
"""
from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

log = logging.getLogger("collector.reactime")

PORT = 1998
EVERY = 1.0
TIMEOUT = 3.0
FALSE_START_BELOW = Decimal("0.100")

# запрос FinishLynx «реакция текущего забега», побайтно из записи 15.12.2026 (4 запроса подряд — одинаковые)
REQUEST = bytes.fromhex(
    "f101001e02810101" "6b72694b" "01000000" "03000200" "01000000" "01000000" "d15f"
    "01" "525251" "02" "302c302c30" "04")
assert len(REQUEST) == 41


@dataclass
class RtRow:
    bib: str
    lane: str
    last: str
    first: str
    team: str
    reaction: str

    @property
    def value(self) -> Decimal | None:
        try:
            return Decimal(self.reaction.strip().replace(",", "."))
        except (InvalidOperation, ValueError):
            return None

    @property
    def false_start(self) -> bool:
        v = self.value
        return (v is not None and v < FALSE_START_BELOW) or self.reaction.strip().upper() in ("FS", "ФС")


@dataclass
class RtHeat:
    key: tuple[int, int, int]
    name: str
    rows: list[RtRow] = field(default_factory=list)
    text: str = ""

    def rif(self) -> str:
        """Блок RIF для портала: строка забега и строки спортсменов, CRLF."""
        return self.text


def decode_reply(data: bytes) -> str:
    if len(data) >= 2 and data[1:2] == b"\x00":
        return data.decode("utf-16-le", errors="replace")
    for enc in ("utf-8", "cp1251"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")


def parse_reply(text: str) -> RtHeat | None:
    """«\\x01RRP\\x02тело\\x04» → забег с реакциями. Пустое тело — у ReacTime нет забега."""
    s = text.find("\x01")
    if s >= 0:
        text = text[s + 1:]
    head, _, rest = text.partition("\x02")
    if head and not head.startswith("RRP"):
        return None
    body = rest.split("\x04", 1)[0].split("\x03", 1)[0]
    lines = [l for l in body.replace("\r\n", "\n").replace("\r", "\n").split("\n") if l.strip()]
    if not lines:
        return None
    p = [x.strip() for x in lines[0].split(",")]
    try:
        key = (int(p[0]), int(p[1]), int(p[2]))
    except (ValueError, IndexError):
        return None
    heat = RtHeat(key, p[3] if len(p) > 3 else "", text="\r\n".join(lines) + "\r\n")
    for l in lines[1:]:
        c = [x.strip() for x in l.split(",")] + [""] * 7
        heat.rows.append(RtRow(bib=c[1], lane=c[2], last=c[3], first=c[4], team=c[5], reaction=c[6]))
    return heat


def fingerprint(h: RtHeat | None) -> tuple:
    if h is None:
        return ()
    return (h.key, tuple((r.lane, r.bib, r.reaction) for r in h.rows))


class ReacTimeLink:
    """Сервер на порту 1998: ReacTime подключается, Сборщик раз в секунду спрашивает реакцию."""

    def __init__(self, host: str = "0.0.0.0", port: int = PORT, every: float = EVERY) -> None:
        self.host, self.port, self.every = host, port, every
        self.connected = False
        self.peer = ""
        self.heat: RtHeat | None = None
        self.changed_at = 0.0
        self.answered_at = 0.0
        self.on_heat = None                  # колбэк(RtHeat): реакция изменилась
        self.busy = False
        self._fp: tuple = ()
        self._server = None

    def accept(self, heat: RtHeat | None) -> bool:
        """Новый ответ ReacTime: True, если реакция изменилась (и колбэк вызван)."""
        self.answered_at = time.time()
        fp = fingerprint(heat)
        if fp == self._fp or heat is None:
            return False
        self._fp, self.heat, self.changed_at = fp, heat, time.time()
        got = [r for r in heat.rows if r.reaction]
        if got:
            fs = [r.lane for r in got if r.false_start]
            log.info("ReacTime: забег %d-%d-%d «%s» — реакция у %d%s", *heat.key, heat.name, len(got),
                     f", ФАЛЬСТАРТ дорожка {', '.join(fs)}" if fs else "")
        if self.on_heat is not None:
            try:
                self.on_heat(heat)
            except Exception:
                log.exception("ReacTime: on_heat")
        return True

    async def _read_reply(self, reader: asyncio.StreamReader) -> bytes:
        buf = b""
        while True:
            chunk = await reader.read(65536)
            if not chunk:
                raise ConnectionError("ReacTime закрыл соединение")
            buf += chunk
            if buf.endswith(b"\x04") or buf.endswith(b"\x04\x00"):
                return buf

    async def handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        if self.connected:                   # второй ReacTime — не нужен
            writer.close()
            return
        self.connected = True
        self.peer = str(writer.get_extra_info("peername") or "")
        log.info("ReacTime подключился (%s)", self.peer)
        try:
            while True:
                writer.write(REQUEST)
                await writer.drain()
                try:
                    data = await asyncio.wait_for(self._read_reply(reader), TIMEOUT)
                except asyncio.TimeoutError:
                    log.warning("ReacTime не ответил за %d с", TIMEOUT)
                    await asyncio.sleep(self.every)
                    continue
                self.accept(parse_reply(decode_reply(data)))
                await asyncio.sleep(self.every)
        except (ConnectionError, OSError) as e:
            log.info("ReacTime отключился: %s", e)
        finally:
            self.connected = False
            try:
                writer.close()
            except Exception:
                pass

    async def start(self) -> bool:
        try:
            self._server = await asyncio.start_server(self.handle, self.host, self.port)
        except OSError:
            self.busy = True
            log.warning("ReacTime: порт %d занят — реакцию Сборщик не получит", self.port)
            return False
        log.info("ReacTime: жду подключения на порт %d (Database → FinishLynx RIF Port)", self.port)
        return True

    def close(self) -> None:
        if self._server is not None:
            self._server.close()

    def status(self) -> dict:
        h = self.heat
        return {"port": self.port, "connected": self.connected, "busy": self.busy, "answered_at": self.answered_at,
                "heat": ("%d-%d-%d" % h.key) if h else "", "name": h.name if h else ""}
