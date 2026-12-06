"""Применение данных FieldLynx к базе и выдача изменений (дельт) экранам.

Правила (ТЗ, п. 5.2):
  * страница из одной строки с отметкой — попытка: результат и ветер пишутся
    атомарно из одного кадра, исправление перезаписывает попытку по ключу;
  * страница из одной строки без отметки — вызов спортсмена: меняется только
    текущая карточка;
  * страница из нескольких строк — таблица (standings): места и лучшие отметки.

ПРОВЕРИТЬ НА ЗАПИСЯХ .bin: что именно FieldLynx шлёт в поле «Mark» для
вертикальных видов и в многострочной таблице. До сверки вертикальные отметки
хранятся как есть (сырой текст) в общей таблице попыток.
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

    def apply(self, item) -> list[dict]:
        if isinstance(item, TimerTick):
            changed = item.text != self.timer
            self.timer, self.timer_at = item.text, time.time()
            return [{"type": "timer", "text": item.text}] if changed else []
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
                self.store.upsert_athlete(h.event_no, h.round, ln.bib, h.flight,
                                          ln.name, ln.team, place=ln.place or None)
                att = _int(ln.attempt)
                self.current = {"key": list(key), "bib": ln.bib, "name": ln.name,
                                "team": ln.team, "place": ln.place, "attempt": att,
                                "mark": ln.mark, "wind": ln.wind}
                if ln.mark and att is not None:
                    self.store.upsert_attempt(h.event_no, h.round, ln.bib, att,
                                              ln.mark, ln.wind, h.is_official)
                    deltas.append({"type": "attempt", "key": list(key), "bib": ln.bib,
                                   "attempt": att, "mark": ln.mark, "wind": ln.wind,
                                   "official": h.is_official})
                deltas.append({"type": "current", **self.current})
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

    def snapshot(self) -> dict:
        snap = self.store.snapshot()
        snap["current"] = self.current
        snap["timer"] = self.timer
        return snap
