"""Сборка страниц результатов и тиков таймера FieldLynx.

Раскладка полей взята из limit_arena_results.lss / limit_arena_field.lss:

Заголовок (группа \\13), 8 полей:
  0 OFFICIAL/UNOFFICIAL, 1 название вида, 2 (пусто), 3 номер вида,
  4 круг, 5 поток, 6 код "EEE-R-FF", 7 (пусто)
Строка результата (группа \\14), 8 полей:
  0 место, 1 попытка, 2 номер (Id), 3 имя, 4 команда, 5 отметка, 6 ветер,
  7 отметка в другой системе мер

Канал результатов (limit_arena_results.lss): первый кадр 'R' = заголовок +
первая строка, каждая следующая строка — отдельное продолжение, а продолжение
короче строки — конец страницы. В реальном потоке FieldLynx перед концом
страницы стоит лишний символ от строк Trigger ("6\x03\x04"), поэтому
«пустым» конец страницы бывает не всегда (сверено с записью 06.12.2026).
Канал таймера (limit_arena_field.lss): страница целиком в одном кадре 'R'
(режим "frame"); кадр 'T' с одним полем — отформатированное время.
Поле 7 заголовка FieldLynx заполняет системой мер ("Metric").
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .stream import Command, Event, Frame

HEADER_FIELDS = 8
LINE_FIELDS = 8


@dataclass
class Header:
    official: str
    event_name: str
    event_no: str
    round: str
    flight: str
    code: str
    units: str = ""

    @property
    def is_official(self) -> bool:
        return self.official.strip().upper().startswith("OFFICIAL")

    @property
    def key(self) -> tuple[str, str, str]:
        return (self.event_no, self.round, self.flight)


@dataclass
class Line:
    place: str
    attempt: str
    bib: str
    name: str
    team: str
    mark: str
    wind: str
    mark_converted: str


@dataclass
class ResultsPage:
    header: Header
    lines: list[Line] = field(default_factory=list)


@dataclass
class TimerTick:
    text: str


def _clean(v: str) -> str:
    return v.replace("\x00", "").strip()


def _header(f: list[str]) -> Header:
    f = [_clean(x) for x in f] + [""] * HEADER_FIELDS
    return Header(official=f[0], event_name=f[1], event_no=f[3], round=f[4],
                  flight=f[5], code=f[6], units=f[7])


def _lines(f: list[str]) -> list[Line]:
    out = []
    for i in range(0, len(f) - LINE_FIELDS + 1, LINE_FIELDS):
        c = [_clean(x) for x in f[i:i + LINE_FIELDS]]
        out.append(Line(*c))
    return out


class FieldLynxAssembler:
    """События разборщика -> ResultsPage / TimerTick / Command."""

    def __init__(self, page_mode: str = "trailer") -> None:
        """page_mode: "trailer" — страница закрывается концом страницы (канал
        результатов); "frame" — страница = один кадр 'R' (канал таймера)."""
        self.page_mode = page_mode
        self._page: ResultsPage | None = None

    def _close(self, out: list) -> None:
        if self._page is not None:
            out.append(self._page)
            self._page = None

    def push(self, events: list[Event]) -> list:
        out: list = []
        for ev in events:
            if isinstance(ev, Command):
                out.append(ev)
                continue
            assert isinstance(ev, Frame)
            if ev.continuation:
                if self._page is None:
                    continue                      # хвост без заголовка
                fields = list(ev.fields)
                if len(fields) < LINE_FIELDS:
                    self._close(out)              # короче строки = конец страницы
                else:
                    self._page.lines.extend(_lines(fields))
                continue
            if ev.kind == "R":
                self._close(out)
                self._page = ResultsPage(_header(ev.fields[:HEADER_FIELDS]),
                                         _lines(ev.fields[HEADER_FIELDS:]))
                if self.page_mode == "frame":
                    self._close(out)
            elif ev.kind == "T":
                out.append(TimerTick(_clean(ev.fields[0]) if ev.fields else ""))
        return out
