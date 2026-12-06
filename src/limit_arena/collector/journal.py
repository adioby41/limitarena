"""Журнал соревнования: что и когда произошло (для отчёта в конце соревнований).

Пишется Сборщиком в базу мероприятия (таблица journal), поэтому не теряется при перезапусках
и не зависит от того, включён ли Контроллер. Записи:
  startlist   — пришёл стартовый забега
  race_start  — пошло время забега
  race_stop   — время встало (длительность забега по секундомеру Lynx и по часам)
  results     — первые результаты забега;  official — результаты официальные
  field_open  — вызван технический вид;    attempt — попытка (новая или исправленная)
Отчёт (report.py) считает из журнала начало, конец и продолжительность каждого вида и забега.
"""
from __future__ import annotations

import time

STOP_GAP_SEC = 2.0          # кадров времени нет дольше — часы встали
MAX_RACE_SEC = 3 * 3600     # «10:23:31» — часы Lynx без нового старта, не забег


class Journal:
    def __init__(self, store, kind: str = "finish") -> None:
        self.store = store
        self.kind = kind
        self.heat_key = None            # текущий забег (по последнему стартовому/результатам)
        self.heat_name = ""
        self.running = False
        self.run_started = 0.0
        self.last_frame = 0.0
        self.last_secs = None
        self.seen: set = set()          # (что, ключ) — один раз
        self.marks: dict = {}           # попытки, чтобы повторы страниц не дублировались
        self._load()

    def _load(self) -> None:
        """После перезапуска не писать заново то, что уже записано."""
        for r in self.store.journal():
            if r["kind"] in ("startlist", "results", "official", "field_open"):
                self.seen.add((r["kind"], r["key"]))
            elif r["kind"] == "attempt":
                self.marks[r["key"]] = r["text"]

    def _add(self, now: float, kind: str, key: str, text: str, **data) -> None:
        self.store.add_journal(now, kind, key, text, data)

    @staticmethod
    def _k(key) -> str:
        return "-".join(str(x) for x in key)

    def observe(self, deltas: list[dict], now: float | None = None) -> None:
        now = time.time() if now is None else now
        for d in deltas:
            t = d.get("type")
            if t == "heat":
                k = self._k(d["key"])
                if not any(str(x) not in ("0", "00", "000", "") for x in d["key"]):
                    continue
                if d["kind"] == "start" or not self.running:
                    self.heat_key, self.heat_name = k, d.get("name", "")
                label = f"{d.get('name', '')}, забег {d['key'][2]}"
                if d["kind"] == "start" and ("startlist", k) not in self.seen:
                    self.seen.add(("startlist", k))
                    self._add(now, "startlist", k, f"Стартовый: {label}", name=d.get("name", ""),
                              participants=len(d.get("lines") or []))
                if d["kind"] == "results":
                    done = [l for l in d.get("lines") or [] if l.get("place") or l.get("time")]
                    if done and self.running and k == self.heat_key:
                        self._stop(now)                 # пришли результаты — забег окончен, даже если часы ещё идут
                    if done and ("results", k) not in self.seen:
                        self.seen.add(("results", k))
                        self._add(now, "results", k, f"Результаты: {label}", name=d.get("name", ""),
                                  participants=len(d.get("lines") or []))
                    if d.get("official") and ("official", k) not in self.seen:
                        self.seen.add(("official", k))
                        self._add(now, "official", k, f"Официальные: {label}", name=d.get("name", ""))
            elif t == "timer" and self.kind == "finish" and "seconds" in d:
                secs = d.get("seconds")
                if d.get("stopped") or d.get("pre_start") or secs is None or secs >= MAX_RACE_SEC:
                    if self.running and d.get("stopped"):
                        self._stop(now)
                    continue
                if not self.running:
                    self.running, self.run_started = True, now
                    self._add(now, "race_start", self.heat_key or "", f"Старт: {self.heat_name or 'забег'}",
                              name=self.heat_name)
                self.last_frame, self.last_secs = now, secs
            elif t == "event":
                k = self._k(d["key"][:2])
                if ("field_open", k) not in self.seen:
                    self.seen.add(("field_open", k))
                    self._add(now, "field_open", k, f"Вид: {d.get('name', '')}", name=d.get("name", ""),
                              subtype=d.get("subtype", ""))
            elif t in ("attempt", "vertical"):
                n = d.get("attempt") if t == "attempt" else d.get("height")
                k = f"{self._k(d['key'][:2])}|{d['bib']}|{n}"
                val = d.get("mark") if t == "attempt" else d.get("marks")
                if self.marks.get(k) == val:
                    continue
                self.marks[k] = val
                self._add(now, "attempt", k, val or "", event=self._k(d["key"][:2]), bib=d["bib"],
                          n=str(n), vertical=t == "vertical")

    def tick(self, now: float | None = None) -> None:
        """Кадры времени перестали приходить — забег закончен (FinishLynx после «Стоп» просто молчит)."""
        now = time.time() if now is None else now
        if self.running and now - self.last_frame > STOP_GAP_SEC:
            self._stop(self.last_frame)

    def _stop(self, at: float) -> None:
        self.running = False
        self._add(at, "race_stop", self.heat_key or "", f"Финиш: {self.heat_name or 'забег'}",
                  name=self.heat_name, race_seconds=self.last_secs, wall_seconds=round(at - self.run_started, 1))
