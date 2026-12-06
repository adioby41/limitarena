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
            return [{"type": "timer", "text": item.text, "stopped": False}] if changed else []
        if isinstance(item, Command):
            if item.name == "Trigger" and item.params.get("Name") == "F1":
                self.timer_stopped = True
                return [{"type": "timer", "text": self.timer, "stopped": True}]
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
        lines = [asdict(l) for l in page.lines]
        with self.store.transaction():
            self.store.upsert_event(h.key, h.event_name, "run", h.is_official)
            self.store.upsert_heat(h.key, page.kind, h.event_name, h.wind_value, h.is_official,
                                   h.start_type, json.dumps(lines, ensure_ascii=False))
        self.current = {"key": list(h.key), "kind": page.kind}
        return [{"type": "heat", "kind": page.kind, "key": list(h.key), "name": h.event_name,
                 "wind": h.wind_value, "wind_raw": h.wind, "official": h.is_official, "start_type": h.start_type,
                 "participants": h.participants, "lines": lines}]

    def snapshot(self) -> dict:
        snap = self.store.snapshot()
        snap.update(current=self.current, timer=self.timer,
                    timer_stopped=self.timer_stopped, message=self.message,
                    time_of_day=self.time_of_day)
        return snap
