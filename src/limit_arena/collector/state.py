"""Применение данных FieldLynx к базе и выдача изменений (дельт) экранам.

Правила (ТЗ, п. 5.2):
  * страница из одной строки с отметкой — попытка: результат и ветер пишутся
    атомарно из одного кадра, исправление перезаписывает попытку по ключу;
  * страница из одной строки без отметки — вызов спортсмена: меняется только
    текущая карточка;
  * страница из нескольких строк — таблица (standings): места и лучшие отметки.

Сверено с записями FieldLynx 06.12.2026 (ядро, высота, длина):
  * высота/шест: в «Mark» приходит "1.00" (вызов на высоту) и "1.00 XXO"
    (серия на высоте), пропуск — "1.05 ---"; «Attempt» — попытка на высоте;
    хранится по строке на высоту (таблица vertical);
  * длина: результат приходит сначала с ветром "NW" (ветер не введён), затем
    тем же кадром с ветром "+3.3" — запись по ключу просто обновляется;
  * многострочных таблиц (standings) в записях не было — проверить отдельно.
"""
from __future__ import annotations

import time
from pathlib import Path

from ..lynx.fieldlynx import ResultsPage, TimerTick
from ..lynx.stream import Command
from . import event_types
from .store import Store


def _int(v: str) -> int | None:
    try:
        return int(v.strip())
    except (ValueError, AttributeError):
        return None


class FieldState:
    def __init__(self, store: Store, words_path: Path | None = None) -> None:
        self.store = store
        self.words = event_types.load_words(words_path)
        self.current: dict | None = None     # текущий спортсмен на секторе
        self.timer: str = ""
        self.timer_at: float = 0.0
        self.timer_seconds: int | None = None
        self.timer_total: int | None = None

    def apply(self, item) -> list[dict]:
        if isinstance(item, TimerTick):
            changed = item.text != self.timer
            secs = timer_seconds(item.text)
            if secs is not None and self.timer_seconds is None:
                self.timer_total = attempt_total(secs)          # начало отсчёта
            if secs is None:
                self.timer_total = None
            self.timer, self.timer_at, self.timer_seconds = item.text, time.time(), secs
            return [self.timer_delta(), self.card()] if changed else []
        if isinstance(item, Command):
            # Trigger T0/M0 — внутренние переключатели раскладок ResulTV, экранам не нужны.
            if item.name == "Trigger":
                return []
            return [{"type": "command", "name": item.name, "params": item.params}]
        if isinstance(item, ResultsPage):
            return self._page(item)
        return []

    def _page(self, page: ResultsPage) -> list[dict]:
        h = page.header
        key = h.key
        if not any(key):
            return []
        deltas: list[dict] = []
        subtype = event_types.by_name(h.event_name, self.words)
        with self.store.transaction():
            self.store.upsert_event(key, h.event_name, subtype, h.is_official)
            ev = self.store.get_event(key)
            if ev["subtype"] is None:
                st = event_types.by_marks([l.mark for l in page.lines], [l.wind for l in page.lines])
                self.store.set_subtype(key, st, manual=False)
            deltas.append({"type": "event", "key": list(key), "name": h.event_name,
                           "official": h.is_official,
                           "subtype": self.store.get_event(key)["subtype"]})

            if len(page.lines) == 1:
                ln = page.lines[0]
                if not ln.bib:
                    return deltas
                subtype = self.store.get_event(key)["subtype"]
                self.store.upsert_athlete(h.event_no, h.round, ln.bib, h.flight,
                                          ln.name, ln.team, place=ln.place or None)
                att = _int(ln.attempt)
                wind = event_types.clean_wind(ln.wind)
                self.current = {"key": list(key), "bib": ln.bib, "name": ln.name,
                                "team": ln.team, "place": ln.place, "attempt": att,
                                "mark": ln.mark, "wind": wind}
                height, marks = event_types.parse_vertical(ln.mark) if subtype == "jump_v" else (None, "")
                if height is not None:
                    # Высота/шест: "1.00" — вызов на высоту, "1.00 XXO" — серия на ней.
                    self.current.update(height=height, marks=marks, mark="")
                    if marks:
                        seq = self.store.upsert_vertical(h.event_no, h.round, ln.bib, height,
                                                         marks, h.is_official)
                        deltas.append({"type": "vertical", "key": list(key), "bib": ln.bib,
                                       "seq": seq, "height": height, "marks": marks,
                                       "official": h.is_official})
                elif ln.mark and att is not None:
                    self.store.upsert_attempt(h.event_no, h.round, ln.bib, att,
                                              ln.mark, wind, h.is_official)
                    deltas.append({"type": "attempt", "key": list(key), "bib": ln.bib,
                                   "attempt": att, "mark": ln.mark, "wind": wind,
                                   "official": h.is_official})
                self.current["subtype"] = subtype
                deltas.append({"type": "current", **self.current})
                deltas.append(self.card())
            else:
                rows = []
                for ln in page.lines:
                    if not ln.bib:
                        continue
                    self.store.upsert_athlete(h.event_no, h.round, ln.bib, h.flight,
                                              ln.name, ln.team, place=ln.place or None,
                                              best=ln.mark or None)
                    rows.append({"bib": ln.bib, "name": ln.name, "team": ln.team,
                                 "place": ln.place, "best": ln.mark, "wind": ln.wind})
                deltas.append({"type": "standings", "key": list(key), "rows": rows})
        return deltas

    def timer_delta(self) -> dict:
        return {"type": "timer", "text": self.timer, "active": self.timer_seconds is not None,
                "seconds": self.timer_seconds, "total": self.timer_total}

    def card(self) -> dict:
        """Карточка сектора — что показывать в месте результата прямо сейчас.

        Длина, тройной, метания: пока результата нет — таймер попытки (slot
        "timer"; "idle", если таймер не запущен); пришёл результат — он встаёт
        на место таймера (slot "result") до вызова следующего спортсмена.
        Высота, шест: высота планки видна всегда (height); рядом таймер, а после
        прыжка — отметка попытки (O / X / -), slot "result".
        """
        cur = self.current or {}
        timer = self.timer_delta()
        card = {"type": "card", "bib": cur.get("bib"), "name": cur.get("name"),
                "team": cur.get("team"), "place": cur.get("place"),
                "attempt": cur.get("attempt"), "subtype": cur.get("subtype"),
                "key": cur.get("key"), "timer": timer,
                "result": None, "wind": None, "height": None, "marks": None, "last_mark": None}
        if not cur:
            card["slot"] = "timer" if timer["active"] else "idle"
            return card
        if cur.get("height") is not None:                       # высота / шест
            marks, att = cur.get("marks") or "", cur.get("attempt") or 0
            card.update(height=cur["height"], marks=marks)
            done = bool(marks) and len(marks) >= att             # отметка этой попытки уже есть
            if done:
                card.update(slot="result", last_mark=marks[-1])
            else:
                card["slot"] = "timer" if timer["active"] else "idle"
            return card
        if cur.get("mark"):                                      # результат пришёл
            card.update(slot="result", result=cur["mark"], wind=cur.get("wind") or "")
        else:
            card["slot"] = "timer" if timer["active"] else "idle"
        return card

    def snapshot(self) -> dict:
        snap = self.store.snapshot()
        snap["current"] = self.current
        snap["timer"] = self.timer_delta()
        snap["card"] = self.card()
        return snap


def timer_seconds(text: str) -> int | None:
    """Таймер попытки FieldLynx (сверено с записью 06.12.2026): "1:30" … "1:00",
    меньше минуты — "59" … "1"; "0" — таймер остановлен или сброшен (скрыть).
    Возвращает оставшиеся секунды или None, если таймер не идёт."""
    t = (text or "").strip()
    try:
        if ":" in t:
            m, s = t.split(":", 1)
            secs = int(m) * 60 + int(s)
        else:
            secs = int(t)
    except ValueError:
        return None
    return secs if secs > 0 else None


def attempt_total(first: int) -> int:
    """Полное время попытки для кольца прогресса. FieldLynx шлёт кадр раз в
    секунду, поэтому первый может прийти уже как 1:29 — округляем до 30 сек."""
    return first + 1 if first % 30 == 29 else first
