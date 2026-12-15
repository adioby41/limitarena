"""Состояние Сборщика фотофиниша (FinishLynx).

  * стартовый протокол и результаты хранятся как последний кадр забега целиком;
  * код 000-0-00 очищает текущий забег на экранах (ТЗ, п. 6.1);
  * время: бегущее ~10 кадров/с; после Command=Trigger;Name=F1 — остановлено;
  * сообщения судьи — отдельная дельта;
  * второе табло времени limit_stop_time (порт 2031) останавливается по первому лучу: отстало от бегущего
    времени больше чем на 0,5 с — победитель пересёк финиш, его время предварительное (решение 15.12.2026);
  * реакция от ReacTime (Сборщик спрашивает сам) кладётся в строки забега.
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
        self.stop_text: str = ""              # limit_stop_time: время, замершее на первом луче
        self.stop_at = 0.0
        self.provisional: str = ""            # предварительное время победителя ("" — ещё не финишировал)
        self.reaction: dict | None = None     # последняя реакция ReacTime: {"key", "rows"}

    def apply(self, item) -> list[dict]:
        if isinstance(item, TimeOfDay):
            changed = item.text != self.time_of_day
            self.time_of_day = item.text
            return [{"type": "time_of_day", "text": item.text}] if changed else []
        if isinstance(item, RunTime):
            changed = item.text != self.timer or self.timer_stopped
            self.timer, self.timer_at, self.timer_stopped = item.text, time.time(), False
            out = [self.timer_delta()] if changed else []
            return out + self._check_provisional()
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

    # ---------- время победителя (limit_stop_time) ----------
    def apply_stop(self, item) -> list[dict]:
        """Кадр табло limit_stop_time (2031). Экраны его не показывают — только для времени победителя."""
        if not isinstance(item, RunTime):
            return []
        secs = run_seconds(item.text)
        prev = run_seconds(self.stop_text)
        out = []
        if self.provisional and secs is not None and (prev is None or secs < prev - 0.5 or secs <= 0):
            out += self._set_provisional("")          # новый забег: время сброшено
        self.stop_text, self.stop_at = item.text, time.time()
        return out + self._check_provisional()

    def _check_provisional(self) -> list[dict]:
        run = run_seconds(self.timer)
        stop = run_seconds(self.stop_text)
        if run is None or stop is None:
            return []
        if self.provisional and (run <= 0 or run < stop - 0.5):
            return self._set_provisional("")          # бегущее время начато заново
        if not self.provisional and stop > 0 and run - stop > STOP_LAG:
            return self._set_provisional(self.stop_text)
        return []

    def _set_provisional(self, text: str) -> list[dict]:
        if text == self.provisional:
            return []
        self.provisional = text
        return [self.provisional_delta()]

    def provisional_delta(self) -> dict:
        return {"type": "provisional", "text": self.provisional, "seconds": run_seconds(self.provisional),
                "key": (self.current or {}).get("key")}

    # ---------- реакция ReacTime ----------
    def apply_reaction(self, key, rows: list[dict]) -> list[dict]:
        """rows: [{"lane", "bib", "reaction", "false_start"}]. Реакция ложится в строки забега (по номеру,
        иначе по дорожке); на экраны — дельта reaction и обновлённый забег, если он сейчас на экране."""
        k = tuple(str(int(x)) for x in key)
        self.reaction = {"key": list(k), "rows": rows}
        out = [{"type": "reaction", "key": list(k), "rows": rows}]
        by_bib = {str(r.get("bib") or "").strip(): r for r in rows if str(r.get("bib") or "").strip()}
        by_lane = {str(r.get("lane") or "").strip(): r for r in rows if str(r.get("lane") or "").strip()}
        for row in list(self.store.db.execute("SELECT * FROM heats")):
            if _norm_key((row["event_no"], row["round"], row["heat"])) != k:
                continue
            lines = json.loads(row["lines"] or "[]")
            changed = False
            for l in lines:
                r = by_bib.get(str(l.get("bib") or "").strip()) or by_lane.get(str(l.get("lane") or "").strip())
                if r is None or not r.get("reaction") or l.get("reaction") == r["reaction"]:
                    continue
                l["reaction"] = r["reaction"]
                changed = True
            if not changed:
                continue
            hk = (row["event_no"], row["round"], row["heat"])
            with self.store.transaction():
                self.store.upsert_heat(hk, row["kind"], row["name"], row["wind"], bool(row["official"]),
                                       row["start_type"], json.dumps(lines, ensure_ascii=False))
            cur = self.current or {}
            if _norm_key(cur.get("key") or ()) == k and cur.get("kind") == row["kind"]:
                out.append({"type": "heat", "kind": row["kind"], "key": list(hk), "name": row["name"],
                            "wind": row["wind"], "wind_raw": row["wind"], "official": bool(row["official"]),
                            "start_type": row["start_type"], "participants": str(len(lines)), "lines": lines})
        return out

    def _heat(self, page: HeatPage) -> list[dict]:
        h = page.header
        if page.is_clear:
            self.current = None
            return [{"type": "clear"}]
        if not any(h.key):
            return []
        lines = [with_status(asdict(l)) for l in page.lines]
        r = self.reaction
        if r and _norm_key(h.key) == tuple(r["key"]):          # реакция пришла раньше, чем FinishLynx её узнал
            by_lane = {str(x.get("lane") or ""): x for x in r["rows"]}
            by_bib = {str(x.get("bib") or ""): x for x in r["rows"] if x.get("bib")}
            for l in lines:
                x = by_bib.get(l.get("bib", "").strip()) or by_lane.get(l.get("lane", "").strip())
                if x and x.get("reaction") and not l.get("reaction"):
                    l["reaction"] = x["reaction"]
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
                "at": round(self.timer_at, 3), "provisional": self.provisional}

    def snapshot(self) -> dict:
        snap = self.store.snapshot()
        snap.update(current=self.current, timer=self.timer_delta(),
                    timer_stopped=self.timer_stopped, message=self.message,
                    time_of_day=self.time_of_day, provisional=self.provisional_delta(), reaction=self.reaction)
        return snap


STOP_LAG = 0.5          # limit_stop_time отстал больше — победитель пересёк луч


def _norm_key(key) -> tuple:
    try:
        return tuple(str(int(str(x).strip())) for x in key)
    except ValueError:
        return tuple(str(x) for x in key)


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
