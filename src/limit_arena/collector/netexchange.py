"""Сборщик вместо NetExchange: FieldLynx берёт стартовые технических видов прямо у Сборщика.

Протокол записан 15.12.2026 (FieldLynx 1.92 ↔ NetExchange 3.25), подробно — docs/netexchange_protocol.md:
  * TCP, FieldLynx подключается (Options → База данных → network (connect) 127.0.0.1:1950) и на каждое действие
    открывает новое соединение;
  * сообщение: SOH заголовок STX тело ETX [хвост] EOT, в режиме «Юникод» всё в UTF-16LE;
  * HFL «FieldLynx Version: …» → HMM; SRQ «e,r,h,+» → следующий вид (только строка вида), пустой SRP — видов больше нет;
    SRQ «e,r,h» → стартовый вида: строка вида и строки спортсменов как в lynx.evt; RFF (результаты, хвост CHK=…) → ROK;
  * в ответах заголовок «КОД,PSZ=n», n = 2·длина тела + 3.
Стартовые — файл kind=field с портала (StartLists): строки вида и спортсменов отдаются как есть.
"""
from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field

log = logging.getLogger("collector.netexchange")

PORT = 1950
SOH, STX, ETX, EOT = "\x01", "\x02", "\x03", "\x04"


@dataclass
class Heat:
    key: tuple[int, int, int]
    line: str
    athletes: list[str] = field(default_factory=list)


def _key(line: str) -> tuple[int, int, int] | None:
    p = [x.strip().lstrip("#").strip() for x in line.split(",")[:3]]
    if len(p) < 3 or not all(x.isdigit() for x in p):
        return None
    return int(p[0]), int(p[1]), int(p[2])


def parse_evt(text: str) -> list[Heat]:
    """Виды и стартовые из lynx.evt (kind=field), по порядку номера вида, круга, потока."""
    heats: dict[tuple, Heat] = {}
    cur: Heat | None = None
    for raw in text.splitlines():
        line = raw.rstrip("\r\n")
        if not line.strip() or line.lstrip().startswith(";"):
            continue
        if line.startswith(","):
            if cur is not None:
                cur.athletes.append(line)
            continue
        k = _key(line)
        if k is None:
            cur = None
            continue
        cur = heats.get(k)
        if cur is None:
            cur = heats[k] = Heat(k, line)
    return [heats[k] for k in sorted(heats)]


def checksum(header: str, body: str) -> str:
    """CHK у RFF: сумма байтов UTF-16LE от SOH до «CHK=» включительно, 8 hex-цифр (сверено с записью)."""
    s = SOH + header + STX + body + ETX + "CHK="
    return "%08X" % (sum(s.encode("utf-16-le")) & 0xFFFFFFFF)


@dataclass
class Msg:
    header: str
    body: str
    trailer: str = ""

    @property
    def code(self) -> str:
        return self.header.split(",", 1)[0].strip()


class Decoder:
    """Поток байтов → сообщения. Кодировку видно по первому сообщению: SOH 00 — UTF-16LE."""

    def __init__(self) -> None:
        self.buf = b""
        self.wide: bool | None = None

    def feed(self, data: bytes) -> list[Msg]:
        self.buf += data
        if self.wide is None and len(self.buf) >= 2:
            i = self.buf.find(b"\x01")
            if i >= 0 and len(self.buf) > i + 1:
                self.wide = self.buf[i + 1] == 0
        if self.wide is None:
            return []
        out = []
        if self.wide:
            n = len(self.buf) - len(self.buf) % 2
            text = self.buf[:n].decode("utf-16-le", errors="replace")
        else:
            text = self.buf.decode("cp1251", errors="replace")
        used = 0
        while True:
            s = text.find(SOH, used)
            if s < 0:
                break
            e = text.find(EOT, s)
            if e < 0:
                break
            chunk = text[s + 1:e]
            head, _, rest = chunk.partition(STX)
            body, _, trailer = rest.partition(ETX)
            out.append(Msg(head, body, trailer))
            used = e + 1
        if used:
            consumed = len(text[:used].encode("utf-16-le" if self.wide else "cp1251", errors="replace"))
            self.buf = self.buf[consumed:]
        return out

    def encode(self, code: str, body: str = "") -> bytes:
        psz = 2 * len(body) + 3
        text = f"{SOH}{code},PSZ={psz}{STX}{body}{ETX}{EOT}"
        return text.encode("utf-16-le" if self.wide is not False else "cp1251", errors="replace")


@dataclass
class FieldResult:
    """Результаты вида из RFF (запасной канал: основной — табло-выход FieldLynx)."""
    key: tuple[int, int, int]
    name: str
    rows: list[list[str]]
    at: float


def parse_rff(body: str) -> FieldResult | None:
    lines = [l for l in body.replace("\n", "\r").split("\r") if l.strip()]
    if not lines:
        return None
    head = lines[0].split(",")
    k = _key(lines[0])
    if k is None:
        return None
    name = head[3].strip().strip('"') if len(head) > 3 else ""
    return FieldResult(k, name, [l.split(",") for l in lines[1:]], time.time())


class NetExchange:
    """Сервер на 127.0.0.1:1950 (или 0.0.0.0 — FieldLynx на другом ноутбуке). Стартовые — из set_text()."""

    def __init__(self, host: str = "0.0.0.0", port: int = PORT) -> None:
        self.host, self.port = host, port
        self.heats: list[Heat] = []
        self.loaded_at = 0.0
        self.clients = 0
        self.last_seen = 0.0                # когда FieldLynx последний раз обращался
        self.version = ""                   # «FieldLynx Version: 1.92»
        self.requests = 0
        self.results: dict[tuple, FieldResult] = {}
        self.on_results = None              # колбэк FieldResult (журнал / портал)
        self.busy = False                   # порт занят (запущен настоящий NetExchange)
        self._server = None

    # ---------- стартовые ----------
    def set_text(self, text: str) -> None:
        self.heats = parse_evt(text or "")
        self.loaded_at = time.time()
        if self.heats:
            log.info("NetExchange: стартовые техники готовы — видов %d", len(self.heats))

    def _next_after(self, key: tuple[int, int, int]) -> Heat | None:
        for h in self.heats:
            if h.key > key:
                return h
        return None

    def _find(self, key: tuple[int, int, int]) -> Heat | None:
        return next((h for h in self.heats if h.key == key), None)

    # ---------- ответы ----------
    def reply(self, msg: Msg) -> tuple[str, str] | None:
        code = msg.code
        if code == "HFL":
            self.version = msg.body.strip()
            return "HMM", ""
        if code == "SRQ":
            parts = [p.strip() for p in msg.body.split(",")]
            nxt = len(parts) > 3 and parts[3] == "+"
            try:
                key = (int(parts[0]), int(parts[1]), int(parts[2]))
            except (ValueError, IndexError):
                return "SRP", ""
            if nxt:
                h = self._next_after(key)
                return "SRP", (h.line + "\r\n") if h else ""
            h = self._find(key)
            if h is None:
                log.warning("NetExchange: FieldLynx просит вид %d-%d-%d — его нет в стартовых", *key)
                return "SRP", ""
            log.info("NetExchange: отдал стартовый %s (%d спортсменов)", h.line.split(",")[3] if h.line.count(",") >= 3 else
                     "-".join(map(str, key)), len(h.athletes))
            return "SRP", "".join(l + "\r\n" for l in [h.line] + h.athletes)
        if code == "RFF":
            ok = msg.trailer.startswith("CHK=") and msg.trailer[4:].upper() == checksum(msg.header, msg.body)
            res = parse_rff(msg.body)
            if res is not None:
                self.results[res.key] = res
                log.info("NetExchange: результаты %s от FieldLynx%s", res.name or "-".join(map(str, res.key)),
                         "" if ok else " (контрольная сумма не сошлась)")
                if self.on_results is not None:
                    try:
                        self.on_results(res)
                    except Exception:
                        log.exception("NetExchange: on_results")
            return "ROK", ""
        log.info("NetExchange: неизвестная команда %r", code)
        return None

    async def handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        dec = Decoder()
        self.clients += 1
        self.last_seen = time.time()
        try:
            while data := await reader.read(65536):
                for msg in dec.feed(data):
                    self.requests += 1
                    self.last_seen = time.time()
                    r = self.reply(msg)
                    if r is not None:
                        writer.write(dec.encode(*r))
                        await writer.drain()
        except (ConnectionError, OSError):
            pass
        finally:
            self.clients -= 1
            try:
                writer.close()
            except Exception:
                pass

    async def start(self) -> bool:
        try:
            self._server = await asyncio.start_server(self.handle, self.host, self.port)
        except OSError:
            self.busy = True
            log.warning("NetExchange: порт %d занят — на этом компьютере запущен NetExchange? Выключите его, "
                        "стартовые FieldLynx отдаёт Сборщик.", self.port)
            return False
        self.busy = False
        log.info("NetExchange: FieldLynx может брать стартовые у Сборщика (порт %d)", self.port)
        return True

    def close(self) -> None:
        if self._server is not None:
            self._server.close()

    def status(self) -> dict:
        return {"port": self.port, "busy": self.busy, "kinds": len(self.heats), "last_seen": self.last_seen,
                "version": self.version, "loaded_at": self.loaded_at}
