"""Программа вывода экрана: основной экран + очередь, которую ставит оператор.

  main   — основной экран: то, что показывается, когда очередь кончилась или пуста
           {"what": "live"} | {"what": "logo"} | {"what": "slider", "items": [...], "sec": 6}
           | {"what": "media", "name": "файл"} | {"what": "text", "text": "..."}
  queue  — пункты по очереди, каждый держится sec секунд (таблица — пока не пройдёт все страницы):
           {"what": "heat|summary|final|field", "src": "ws://…", "event_no", "round", "heat", "q", "qt"}
           и те же slider / media / text / logo
  loop   — по кругу; иначе после последнего пункта — основной экран.

Живое событие важнее очереди: идёт забег, только что пришли результаты или стартовый,
идёт попытка в секторе — экран показывает live, очередь стоит и продолжается с того же пункта.
"""
from __future__ import annotations

import math

TABLE_PAGE_SEC = 8.0           # как в Table.qml
ITEM_SEC = 12.0                # остальное по умолчанию
WHATS = ("live", "logo", "slider", "media", "text", "heat", "summary", "final", "field", "blank", "intro")


def clean_item(it) -> dict | None:
    if not isinstance(it, dict) or it.get("what") not in WHATS:
        return None
    out = {k: it[k] for k in ("what", "src", "event_no", "round", "heat", "q", "qt", "name", "text", "title")
           if it.get(k) not in (None, "")}
    if it.get("items"):
        out["items"] = [str(x) for x in it["items"]][:50]
    if isinstance(it.get("extra"), dict):            # представление: PB, SB, фото по номерам
        out["extra"] = {str(k): {kk: str(vv)[:80] for kk, vv in (v or {}).items()}
                        for k, v in list(it["extra"].items())[:60]}
    if it.get("what") == "intro":
        try:
            out["step"] = int(it.get("step", -1))
        except (TypeError, ValueError):
            out["step"] = -1
    try:
        if it.get("sec"):
            out["sec"] = max(2.0, min(600.0, float(it["sec"])))
    except (TypeError, ValueError):
        pass
    return out


class Program:
    def __init__(self, main: dict | None = None, items: list | None = None, loop: bool = False) -> None:
        self.main = clean_item(main) or {"what": "live"}
        self.queue: list[dict] = [x for x in (clean_item(i) for i in items or []) if x]
        self.loop = bool(loop)
        self.pos = 0
        self.started = None              # когда начался текущий пункт
        self.pin: dict | None = None     # «показать сейчас» из Контроллера — до «Live»
        self.paused = False              # «Live» в Контроллере — программа на паузе, экран показывает live
        self.wait = ""                   # почему очередь стоит: busy (идёт вид) | pin (показано сейчас) | ""
        self.timed: list[dict] = []      # пункты плана со временем (расписание): по одному, раньше очереди
        self.timed_started = None

    def set(self, main=None, items=None, loop=None) -> None:
        if main is not None:
            self.main = clean_item(main) or {"what": "live"}
        if items is not None:
            self.queue = [x for x in (clean_item(i) for i in items) if x]
            self.pos, self.started = 0, None
        if loop is not None:
            self.loop = bool(loop)
        self.paused = False              # сохранили программу — она снова работает

    def state(self) -> dict:
        return {"main": self.main, "queue": self.queue, "loop": self.loop,
                "pos": self.pos if self.pos < len(self.queue) else -1, "pin": self.pin, "paused": self.paused,
                "wait": self.wait}

    def skip(self) -> None:
        """Следующий пункт очереди сразу."""
        if self.pos < len(self.queue):
            self._next()
            self.started = None

    def current(self, now: float, live_busy: bool, render) -> tuple[dict | None, str]:
        """(вид или None — показывать live, откуда: pin | queue | main | live).
        render(item) -> вид или None (данных нет — пункт пропускается)."""
        self.wait = ""
        if self.pin is not None:
            v = render(self.pin)
            if v is not None:
                self.wait = "pin"
                return v, "pin"
        if live_busy or self.paused:
            self.wait = "busy" if live_busy and not self.paused else ""
            if self.started is not None:          # пункт прерван — потом покажем его заново целиком
                self.started = None
            self.timed_started = None
            return None, "live"
        while self.timed:                         # пункт плана со временем — сейчас, на свои секунды
            it = self.timed[0]
            v = render(it)
            if v is None:
                self.timed.pop(0)
                continue
            if self.timed_started is None:
                self.timed_started = now
            if now - self.timed_started < self._duration(it, v):
                return v, "queue"
            self.timed.pop(0)
            self.timed_started = None
        for _ in range(len(self.queue) + 1):
            if self.pos >= len(self.queue):
                break
            it = self.queue[self.pos]
            v = render(it)
            if v is None:                         # нет данных (вид ещё не начался) — дальше
                self._next()
                continue
            if self.started is None:
                self.started = now
            if now - self.started < self._duration(it, v):
                return v, "queue"
            self._next()
            self.started = None
        v = render(self.main) if self.main.get("what") != "live" else None
        return v, ("main" if v is not None else "live")

    def _next(self) -> None:
        self.pos += 1
        if self.pos >= len(self.queue) and self.loop and self.queue:
            self.pos = 0

    @staticmethod
    def _duration(it: dict, v: dict) -> float:
        if it.get("sec"):
            return float(it["sec"])
        if v.get("mode") == "table":
            pages = max(1, math.ceil(len(v.get("rows") or []) / 10))
            return pages * TABLE_PAGE_SEC + 1.0
        if v.get("mode") == "slider":
            return max(ITEM_SEC, len(v.get("items") or []) * float(v.get("sec") or 6))
        return ITEM_SEC
