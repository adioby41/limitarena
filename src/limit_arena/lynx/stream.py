"""Потоковый разбор вывода табло Lynx (FinishLynx / FieldLynx).

Поток — смесь двух видов данных (ТЗ, п. 5.1):
  * команды ResulTV: строка ``Command=...`` до перевода строки;
  * кадры данных: ``\\x01`` тип ``\\x02`` поля через ``\\x05`` ``\\x03\\x04``.

Скрипты limit_arena_*.lss завершают каждую строку результата своим
``\\x03\\x04`` без нового ``\\x01``, поэтому данные с разделителем ``\\x05``
вне кадра считаются продолжением последнего кадра (continuation).

Разборщик принимает байты любыми кусками (в том числе по 1 байту),
не падает на мусоре и ограничивает размер кадра.
"""
from __future__ import annotations

import codecs
import logging
from dataclasses import dataclass, field

log = logging.getLogger(__name__)

SOH, STX, ETX, EOT, SEP = "\x01", "\x02", "\x03", "\x04", "\x05"
MAX_FRAME_CHARS = 256 * 1024  # кадры больше — в лог и сброс (ТЗ, п. 5.1)
MAX_LINE_CHARS = 8 * 1024
ENCODINGS = ("auto", "utf-16le", "cp1251", "utf-8")
_DETECT_BYTES = 8


@dataclass
class Command:
    raw: str
    params: dict[str, str] = field(default_factory=dict)

    @property
    def name(self) -> str:
        return self.params.get("Command", "")


@dataclass
class Frame:
    kind: str | None          # 'R', 'T', 'M' ... ; None у продолжения
    fields: list[str]
    continuation: bool = False


Event = Command | Frame


def detect_encoding(head: bytes) -> str:
    """UTF-16LE узнаётся по управляющим байтам протокола (\\x01\\x00..\\x05\\x00)
    или по заголовку 'C\\x00o\\x00m\\x00...' (ТЗ, п. 5.1). Иначе — однобайтовая
    cp1251 (UTF-8 выбирается только вручную)."""
    if b"C\x00o\x00m\x00m\x00" in head:
        return "utf-16le"
    for ctrl in (1, 2, 3, 4, 5, 0x0A, 0x0D):
        if bytes((ctrl, 0)) in head:
            return "utf-16le"
    # Много нулей на нечётных позициях — признак UTF-16LE с ASCII-текстом.
    odd = head[1::2]
    if odd and odd.count(0) * 2 >= len(odd):
        return "utf-16le"
    return "cp1251"


def parse_command(line: str) -> Command:
    params: dict[str, str] = {}
    for part in line.split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            params[k.strip()] = v.strip()
    return Command(raw=line, params=params)


class LynxStreamParser:
    """Конечный автомат: байты -> события Command / Frame."""

    def __init__(self, encoding: str = "auto") -> None:
        if encoding not in ENCODINGS:
            raise ValueError(f"unknown encoding {encoding!r}")
        self.encoding: str | None = None if encoding == "auto" else encoding
        self._pending = b""
        self._decoder = None if self.encoding is None else self._make_decoder(self.encoding)
        self._state = "idle"            # idle | type | stx | frame | cont
        self._kind: str | None = None
        self._last_kind: str | None = None
        self._buf: list[str] = []       # текущее поле
        self._buf_len = 0
        self._fields: list[str] = []
        self._line: list[str] = []
        self._saw_etx = False
        self.dropped_frames = 0

    @staticmethod
    def _make_decoder(enc: str):
        return codecs.getincrementaldecoder(enc)(errors="replace")

    # ---------- приём байтов ----------
    def feed(self, data: bytes) -> list[Event]:
        if self._decoder is None:
            self._pending += data
            if len(self._pending) < _DETECT_BYTES:
                return []
            self.encoding = detect_encoding(self._pending)
            log.info("lynx stream encoding detected: %s", self.encoding)
            self._decoder = self._make_decoder(self.encoding)
            data, self._pending = self._pending, b""
        text = self._decoder.decode(data)
        out: list[Event] = []
        for ch in text:
            self._step(ch, out)
        return out

    def flush(self) -> list[Event]:
        """Конец соединения: дочитать хвост определения кодировки."""
        out: list[Event] = []
        if self._decoder is None and self._pending:
            self.encoding = detect_encoding(self._pending)
            self._decoder = self._make_decoder(self.encoding)
            data, self._pending = self._pending, b""
            for ch in self._decoder.decode(data, final=True):
                self._step(ch, out)
        self._emit_line(out)
        return out

    # ---------- автомат ----------
    def _reset_frame(self) -> None:
        self._state = "idle"
        self._kind = None
        self._buf, self._buf_len, self._fields = [], 0, []
        self._saw_etx = False

    def _push(self, ch: str) -> bool:
        self._buf.append(ch)
        self._buf_len += 1
        if self._buf_len + sum(len(f) for f in self._fields) > MAX_FRAME_CHARS:
            self.dropped_frames += 1
            log.warning("lynx frame larger than %d chars dropped", MAX_FRAME_CHARS)
            self._reset_frame()
            return False
        return True

    def _end_field(self) -> None:
        self._fields.append("".join(self._buf))
        self._buf, self._buf_len = [], 0

    def _emit_frame(self, out: list[Event], continuation: bool) -> None:
        if self._buf:
            self._end_field()
        kind = self._last_kind if continuation else self._kind
        if not continuation:
            self._last_kind = self._kind
        out.append(Frame(kind=kind, fields=self._fields, continuation=continuation))
        self._reset_frame()

    def _emit_line(self, out: list[Event]) -> None:
        line = "".join(self._line).strip("\r\n\x00 \t")
        self._line = []
        if line.startswith("Command="):
            out.append(parse_command(line))
        elif line:
            log.debug("lynx: ignored text %r", line[:80])

    def _step(self, ch: str, out: list[Event]) -> None:
        st = self._state
        if ch == SOH:
            # Новый кадр всегда начинается с SOH, даже посреди битого.
            if st in ("frame", "cont") and (self._buf or self._fields):
                self.dropped_frames += 1
                log.warning("lynx: unterminated frame dropped")
            self._line = []
            self._reset_frame()
            self._state = "type"
            return
        if st == "type":
            if ch in (STX, ETX, EOT, SEP):
                self._reset_frame()     # битый заголовок
                return
            self._kind = ch
            self._state = "stx"
            return
        if st == "stx":
            if ch == STX:
                self._state = "frame"
            else:
                self._reset_frame()
            return
        if st in ("frame", "cont"):
            if ch == SEP:
                self._end_field()
                self._saw_etx = False
            elif ch == ETX:
                self._saw_etx = True
            elif ch == EOT and self._saw_etx:
                self._emit_frame(out, continuation=(st == "cont"))
            else:
                if self._saw_etx:        # ETX без EOT — считаем данными
                    self._saw_etx = False
                    if not self._push(ETX):
                        return
                if st == "cont" and ch == "\n" and not self._fields:
                    # перевод строки вне данных — вернуться к командам
                    self._line = list("".join(self._buf))
                    self._reset_frame()
                    self._emit_line(out)
                    return
                self._push(ch)
            return
        # idle: команды и продолжения кадров
        if ch == SEP:
            # данные с разделителем вне кадра -> продолжение
            pending = "".join(self._line).lstrip("\r\n")
            self._line = []
            self._reset_frame()
            self._state = "cont"
            self._buf, self._buf_len = list(pending), len(pending)
            self._end_field()
            return
        if ch == ETX:
            pending = "".join(self._line).strip("\r\n")
            self._line = []
            self._reset_frame()
            self._state = "cont"
            self._buf, self._buf_len = list(pending), len(pending)
            self._saw_etx = True
            return
        if ch == "\n":
            self._emit_line(out)
            return
        if len(self._line) < MAX_LINE_CHARS:
            self._line.append(ch)
