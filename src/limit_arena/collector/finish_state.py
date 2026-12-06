"""Состояние Сборщика фотофиниша (FinishLynx).

  * стартовый протокол и результаты хранятся как последний кадр забега целиком;
  * код 000-0-00 очищает текущий забег на экранах (ТЗ, п. 6.1);
  * время: бегущее ~10 кадров/с; после Command=Trigger;Name=F1 — остановлено;
  * сообщения судьи — отдельная дельта.
"""
from __future__ import annotations

import json
import time
from dataclasses import asdict

from ..lynx.finishlynx import HeatPage, Message, RunTime, TimeOfDay
from ..lynx.stream import Command
from .store import Store


class FinishState:
    def __init__(self, store: Store, words_path=None) -> None:
        self.store = store
        self.current: dict | None = None      # текущий забег: ключ и тип кадра
        self.timer: str = ""
        self.timer_stopped = False
        self.timer_at = 0.0
        self.message: list[str] = []
        self.time_of_day: str = ""

    def apply(self, item) -> list[dict]:
        if isinstance(item, TimeOfDay):
            changed = item.text != self.time_of_day
            self.time_of_day = item.text
            return [{"type": "time_of_day", "text": item.text}] if changed else []
        if isinstance(item, RunTime):
            changed = item.text != self.timer or self.timer_stopped
            self.timer, self.timer_at, self.timer_stopped = item.text, time.time(), False
            return [self.timer_delta()] if changed else []
        if isinstance(item, Command):
            if item.name == "Trigger" and item.params.get("Name") == "F1":
                self.timer_stopped = True
                return [self.timer_delta()]
            if item.name == "Trigger":
                return []
            return [{"type": "command", "name": item.name, "params": item.params}]
        if isinstance(item, Message):
            self.message = item.lines
            return [{"type": "message", "lines": item.lines}]
        if isinstance(item, HeatPage):
            return self._heat(item)
        return []

    def _heat(self, page: HeatPage) -> list[dict]:
        h = page.header
        if page.is_clear:
            self.current = None
            return [{"type": "clear"}]
        if not any(h.key):
            return []
        lines = [with_status(asdict(l)) for l in page.lines]
        with self.store.transaction():
            self.store.upsert_event(h.key, h.event_name, "run", h.is_official)
            self.store.upsert_heat(h.key, page.kind, h.event_name, h.wind_value, h.is_official,
                                   h.start_type, json.dumps(lines, ensure_ascii=False))
        self.current = {"key": list(h.key), "kind": page.kind}
        return [{"type": "heat", "kind": page.kind, "key": list(h.key), "name": h.event_name,
                 "wind": h.wind_value, "wind_raw": h.wind, "official": h.is_official, "start_type": h.start_type,
                 "participants": h.participants, "lines": lines}]

    def timer_delta(self) -> dict:
        """Время забега. Сверено с FinishLynx 06.12.2026: ~10 кадров/с; до старта
        время отрицательное ("-7:47.6") — на табло не показывается как время бега;
        после «Стоп» кадры просто прекращаются, поэтому экран по полю at сам
        считает часы остановленными, если нового кадра нет больше 1 с."""
        secs = run_seconds(self.timer)
        return {"type": "timer", "text": self.timer, "stopped": self.timer_stopped,
                "seconds": secs, "pre_start": secs is not None and secs < 0,
                "at": round(self.timer_at, 3)}

    def snapshot(self) -> dict:
        snap = self.store.snapshot()
        snap.update(current=self.current, timer=self.timer_delta(),
                    timer_stopped=self.timer_stopped, message=self.message,
                    time_of_day=self.time_of_day)
        return snap


# Статусы в поле «место». Русская версия FinishLynx (запись 06.12.2026): ФС, ДК;
# по справочнику портала также НС, НФ. Экраны выводят их в конце таблицы.
STATUS_CODES = {
    "НС": "DNS", "DNS": "DNS",
    "НФ": "DNF", "DNF": "DNF",
    "ДК": "DQ", "DQ": "DQ",
    "ФС": "FS", "FS": "FS",
}


def with_status(line: dict) -> dict:
    place = (line.get("place") or "").strip()
    if place and not place.isdigit():
        line["status"] = STATUS_CODES.get(place.upper(), place)
        line["status_text"] = place
        line["place"] = ""
    else:
        line["status"] = ""
        line["status_text"] = ""
    return line


def run_seconds(text: str) -> float | None:
    """"10.21" -> 10.21; "1:02.3" -> 62.3; "1:05:44.2" -> 3944.2; "-7:47.6" -> -467.6."""
    t = (text or "").strip().replace(",", ".")
    if not t:
        return None
    sign = -1.0 if t.startswith("-") else 1.0
    try:
        parts = [float(p) for p in t.lstrip("-").split(":")]
    except ValueError:
        return None
    secs = 0.0
    for p in parts:
        secs = secs * 60 + p
    return round(sign * secs, 3)
