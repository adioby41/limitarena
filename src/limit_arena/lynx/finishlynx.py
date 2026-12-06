"""Сборка кадров FinishLynx по ResulTV.lss.

Заголовок (группа \\13), 9 полей:
  0 OFFICIAL/UNOFFICIAL, 1 название вида, 2 ветер, 3 номер вида, 4 круг,
  5 забег, 6 код "EEE-R-HH", 7 AUTO/MANUAL, 8 число участников
Строка (группа \\14), 15 полей:
  0 место, 1 дорожка, 2 номер, 3 имя, 4 команда, 5 время, 6 отставание,
  7 сумм. отрезок, 8 посл. отрезок, 9 кругов до финиша, 10 лицензия,
  11 реакция, 12 скорость, 13 темп, 14 лучший отрезок

Перед заголовком ResulTV.lss шлёт Command=LayoutDraw;Name=Starts (стартовый
протокол) или Name=Results (результаты). Весь забег приходит одним кадром 'R'.
Кадр 'T' — время забега (бегущее, остановленное), 'M' — сообщение.
Время суток: в limit_arena_finish.lss — отдельный кадр 'D'; в исходном
ResulTV.lss оно идёт тем же 'T' и узнаётся по формату "ч:мм:сс" без долей
(сверено с записью FinishLynx 06.12.2026: "1:05:44", раз в секунду).
"""

from __future__ import annotations

import re

from dataclasses import dataclass, field

from .stream import Command, Event, Frame

HEADER_FIELDS = 9
LINE_FIELDS = 15
CLEAR_CODE = "000-0-00"


@dataclass
class HeatHeader:
    official: str
    event_name: str
    wind: str
    event_no: str
    round: str
    heat: str
    code: str
    start_type: str
    participants: str

    @property
    def is_official(self) -> bool:
        """Английская версия: OFFICIAL / UNOFFICIAL; русская (запись ЧРБ 2026):
        ОФИЦИАЛЬНЫЕ / ПРЕДВАРИТЕЛЬНЫЕ."""
        o = self.official.strip().upper()
        return o.startswith("OFFICIAL") or o.startswith("ОФИЦИАЛЬН")

    @property
    def wind_value(self) -> str:
        """'+0.6 м/с' -> '+0.6'; 'ВЕТЕР НЕ ИЗМЕРЯЛСЯ', 'NWI', пусто -> ''."""
        m = re.search(r"[+\-−]?\d+[.,]\d+", self.wind or "")
        return m.group(0).replace(",", ".").replace("−", "-") if m else ""

    @property
    def key(self) -> tuple[str, str, str]:
        return (self.event_no, self.round, self.heat)


@dataclass
class RunLine:
    place: str
    lane: str
    bib: str
    name: str
    team: str
    time: str
    delta: str
    cum_split: str
    last_split: str
    laps_to_go: str
    license: str
    reaction: str
    speed: str
    pace: str
    best_split: str


@dataclass
class HeatPage:
    kind: str                     # "start" | "results"
    header: HeatHeader
    lines: list[RunLine] = field(default_factory=list)

    @property
    def is_clear(self) -> bool:
        """Код 000-0-00 без названия и без спортсменов — команда «очистить табло».
        Забег, открытый из файла камеры без номера (вид/круг/забег = 0), приходит с тем же
        кодом, но с названием и строками — это обычный забег, его показываем."""
        if self.header.code != CLEAR_CODE:
            return False
        return not self.header.event_name.strip() and not any(l.name.strip() or l.bib.strip() for l in self.lines)


@dataclass
class RunTime:
    text: str


@dataclass
class TimeOfDay:
    text: str


_TOD = re.compile(r"^\d{1,2}:\d{2}:\d{2}$")


@dataclass
class Message:
    lines: list[str]


def _clean(v: str) -> str:
    return v.replace("\x00", "").strip()


class FinishLynxAssembler:
    def __init__(self) -> None:
        self._layout = "results"

    def push(self, events: list[Event]) -> list:
        out: list = []
        for ev in events:
            if isinstance(ev, Command):
                if ev.name == "LayoutDraw":
                    name = ev.params.get("Name", "").lower()
                    if name == "starts":
                        self._layout = "start"
                    elif name == "results":
                        self._layout = "results"
                out.append(ev)
                continue
            assert isinstance(ev, Frame)
            if ev.continuation:
                continue
            if ev.kind == "R":
                f = [_clean(x) for x in ev.fields]
                head = (f[:HEADER_FIELDS] + [""] * HEADER_FIELDS)[:HEADER_FIELDS]
                rest = f[HEADER_FIELDS:]
                lines = [RunLine(*rest[i:i + LINE_FIELDS])
                         for i in range(0, len(rest) - LINE_FIELDS + 1, LINE_FIELDS)]
                out.append(HeatPage(self._layout, HeatHeader(*head), lines))
            elif ev.kind == "D":
                out.append(TimeOfDay(_clean(ev.fields[0]) if ev.fields else ""))
            elif ev.kind == "T":
                text = _clean(ev.fields[0]) if ev.fields else ""
                out.append(TimeOfDay(text) if _TOD.match(text) else RunTime(text))
            elif ev.kind == "M":
                out.append(Message([_clean(x) for x in ev.fields if _clean(x)]))
        return out
