"""Модель экрана: снимок + изменения от Сборщика -> что рисовать прямо сейчас.

Чистая логика без Qt, чтобы её можно было проверить тестами на реальных записях.

Сектор (FieldLynx), ТЗ п. 6.1а–6.4:
  * длина, тройной, метания: таймер попытки, на его месте результат;
  * высота, шест: высота планки всегда, рядом таймер, после прыжка — отметка.
Бег (FinishLynx), ТЗ п. 6.1 и сверка 06.12.2026:
  * часы — только пока время забега идёт (кадр не старше 1 с) и оно не «до старта»;
  * результаты новее старта — таблица результатов; иначе стартовый протокол;
  * статусы (ФС, ДК, НС, НФ) — в конце таблицы.
"""
from __future__ import annotations

import time
import re
from dataclasses import dataclass, field

CLOCK_STALE_SEC = 1.0          # кадров нет дольше — часы остановлены (после «Стоп»)
STOP_HOLD_SEC = 120.0          # остановившееся время держим на табло до результатов, но не дольше
FINISH_SEC = 6.0               # после финиша: сначала карточка победителя забега, потом таблица
YELLOW_SEC = 15                # ≤15 с на попытку — по правилам поднимается жёлтый флаг
MESSAGE_SEC = 10.0             # сообщение судьи поверх раскладки
WIND_LIMIT = 2.0
REACTION_LIMIT = 0.100

MARK_LABELS = {"O": "ВЗЯТА", "X": "НЕУДАЧА", "-": "ПРОПУСК"}


def _float(v) -> float | None:
    try:
        return float(str(v).replace(",", ".").replace("+", ""))
    except (TypeError, ValueError):
        return None


def wind_over(wind: str | None) -> bool:
    w = _float(wind)
    return w is not None and w > WIND_LIMIT


# статусы бега из Lynx -> как в протоколах WA
STATUS_EN = {"ФС": "DQ", "ДК": "DQ", "НС": "DNS", "НФ": "DNF",
             "FS": "DQ", "DQ": "DQ", "DNS": "DNS", "DNF": "DNF"}

# принадлежность из Lynx -> ключ флага (картинка assets/flags/<ключ>.png)
FLAG_KEYS = {
    "брестская": "Br", "br": "Br", "витебская": "Vt", "vt": "Vt", "гомельская": "Gm", "gm": "Gm",
    "гродненская": "Gr", "gr": "Gr", "минская": "Mn", "mn": "Mn", "могилевская": "Mg",
    "могилёвская": "Mg", "mg": "Mg", "г.минск": "Mi", "г. минск": "Mi", "минск": "Mi", "mi": "Mi",
    "беларусь": "BLR", "blr": "BLR", "литва": "LTU", "ltu": "LTU", "латвия": "LAT", "lat": "LAT",
    "казахстан": "KAZ", "kaz": "KAZ", "узбекистан": "UZB", "uzb": "UZB", "россия": "RUS", "rus": "RUS",
}
# подпись-заглушка, если картинки флага нет
FLAG_LABELS = {"Br": "БРЕ", "Vt": "ВИТ", "Gm": "ГОМ", "Gr": "ГРО", "Mn": "МИН", "Mg": "МОГ", "Mi": "Г.МН"}


def flag_key(team: str | None) -> str:
    """«Гродненская-г.Минск» -> флаг первого региона (он получает очки x1)."""
    t = (team or "").strip()
    if not t:
        return ""
    first = t.split("-")[0].strip().lower() if not t.lower().startswith("г.") else t.lower()
    return FLAG_KEYS.get(first, FLAG_KEYS.get(t.lower(), ""))


def split_name(name: str | None) -> tuple[str, str]:
    """Lynx шлёт «Имя Фамилия» -> («ФАМИЛИЯ», «И.»). Двойная фамилия через дефис — одно слово."""
    parts = (name or "").split()
    if not parts:
        return "", ""
    if len(parts) == 1:
        return parts[0].upper(), ""
    return parts[-1].upper(), parts[0][0].upper() + "."


_GROUP = re.compile(r"\s+((?:мужчины|женщины|юниоры|юниорки|юноши|девушки|мальчики|девочки|ветераны)\b.*)$", re.I)


def event_title(name: str | None) -> str:
    """«Прыжок в высоту Мужчины» -> «Прыжок в высоту · Мужчины» (как на макете)."""
    n = (name or "").strip()
    if " · " in n:
        return n
    return _GROUP.sub(r" · \1", n)


_TIME = re.compile(r"^(?:(\d+):)?(\d+)\.(\d+)$")


def time_hundredths(t: str | None) -> str:
    """Время с тысячными -> сотые, округление вверх (правила WA): 2.011 -> 2.02, 56.441 -> 56.45.
    Тысячные FinishLynx показывает только чтобы развести равных; на табло — сотые."""
    s = (t or "").strip()
    m = _TIME.match(s)
    if not m:
        return s
    mins, secs, frac = m.group(1), int(m.group(2)), m.group(3)
    if len(frac) < 2:
        frac = frac.ljust(2, "0")                                  # «12.9» -> «12.90»
    hund = int(frac[:2]) + (1 if int(frac[2:] or 0) > 0 else 0)
    if hund >= 100:
        hund -= 100
        secs += 1
    if mins is not None:
        mm = int(mins)
        if secs >= 60:
            secs -= 60
            mm += 1
        return f"{mm}:{secs:02d}.{hund:02d}"
    return f"{secs}.{hund:02d}"


def mark_value(mark: str | None) -> float | None:
    return _float(mark) if mark and mark not in ("X", "-") else None


@dataclass
class ScreenModel:
    kind: str = ""                         # field | finish
    node: str = ""
    connected: bool = False
    data: dict = field(default_factory=dict)
    # бег
    heat_at: float = 0.0                   # когда пришёл последний забег
    clock_started_at: float = 0.0          # первый кадр идущего времени после паузы
    message_at: float = 0.0

    # ---------- приём ----------
    def apply(self, msg: dict, now: float | None = None) -> None:
        now = time.time() if now is None else now
        t = msg.get("type")
        if t == "snapshot":
            self.kind = msg.get("kind", "")
            self.node = msg.get("node", "")
            self.data = msg.get("data") or {}
            self.data.setdefault("events", [])
            self.data.setdefault("attempts", [])
            self.data.setdefault("vertical", [])
            self.data.setdefault("athletes", [])
            self.data.setdefault("heats", [])
            self.heat_at = now if self.data.get("current") else 0.0
        elif t == "delta":
            for item in msg.get("items", []):
                self._item(item, now)

    def _item(self, it: dict, now: float) -> None:
        d = self.data
        t = it.get("type")
        if t == "card":
            d["card"] = it
        elif t == "timer":
            prev = d.get("timer") or {}
            if self.kind == "finish":
                running_before = self._clock_running(prev, now)
                d["timer"] = dict(it, received=now)
                if not it.get("pre_start") and not it.get("stopped") and not running_before:
                    self.clock_started_at = now
            else:
                d["timer"] = it
        elif t == "attempt":
            key = (it["key"][0], it["key"][1], it["bib"], it["attempt"])
            d["attempts"] = [a for a in d["attempts"]
                             if (a["event_no"], a["round"], a["bib"], a["attempt"]) != key]
            d["attempts"].append({"event_no": key[0], "round": key[1], "bib": key[2],
                                  "attempt": key[3], "mark": it["mark"], "wind": it["wind"]})
        elif t == "vertical":
            key = (it["key"][0], it["key"][1], it["bib"], it["seq"])
            d["vertical"] = [v for v in d["vertical"]
                             if (v["event_no"], v["round"], v["bib"], v["seq"]) != key]
            d["vertical"].append({"event_no": key[0], "round": key[1], "bib": key[2],
                                  "seq": key[3], "height": it["height"], "marks": it["marks"]})
        elif t == "event":
            ev = {"event_no": it["key"][0], "round": it["key"][1], "flight": it["key"][2],
                  "name": it["name"], "subtype": it["subtype"], "official": int(it["official"])}
            d["events"] = [e for e in d["events"] if (e["event_no"], e["round"], e["flight"])
                           != (ev["event_no"], ev["round"], ev["flight"])] + [ev]
        elif t == "heat":
            h = {"event_no": it["key"][0], "round": it["key"][1], "heat": it["key"][2],
                 "kind": it["kind"], "name": it["name"], "wind": it["wind"],
                 "official": int(it["official"]), "lines": it["lines"]}
            d["heats"] = [x for x in d["heats"] if (x["event_no"], x["round"], x["heat"], x["kind"])
                          != (h["event_no"], h["round"], h["heat"], h["kind"])] + [h]
            d["current"] = {"key": it["key"], "kind": it["kind"]}
            self.heat_at = now
        elif t == "clear":
            d["current"] = None
            self.heat_at = now
        elif t == "message":
            d["message"] = it.get("lines") or []
            self.message_at = now
        elif t == "time_of_day":
            d["time_of_day"] = it.get("text", "")

    # ---------- что рисовать ----------
    def view(self, now: float | None = None) -> dict:
        now = time.time() if now is None else now
        base = {"kind": self.kind, "node": self.node, "connected": self.connected,
                "timeOfDay": self.data.get("time_of_day", "")}
        if self.kind == "field":
            v = {**base, **self._field_view()}
        elif self.kind == "finish":
            v = {**base, **self._finish_view(now)}
        else:
            return {**base, "mode": "idle"}
        if not self.connected:
            # Hold при потере связи (ТЗ п. 7.5): последний кадр держим,
            # но таймер и бегущее время не должны замирать на табло.
            if v.get("slot") == "timer":
                v.update(slot="idle", timerText="")
            if v.get("mode") == "clock":
                v["mode"] = "start" if v.get("rows") else "idle"
            v["clockText"] = ""
        return v

    # ----- сектор -----
    def _field_view(self) -> dict:
        d = self.data
        card = d.get("card") or {}
        if not card.get("bib"):
            return {"mode": "idle"}
        key = card.get("key") or ["", "", ""]
        ev = next((e for e in d["events"] if [e["event_no"], e["round"], e["flight"]] == key), {})
        subtype = card.get("subtype") or ev.get("subtype") or ""
        timer = card.get("timer") or {}
        total = timer.get("total") or 0
        secs = timer.get("seconds")
        v = {
            "mode": "field", "subtype": subtype, "eventName": event_title(ev.get("name", "")),
            "official": bool(ev.get("official")),
            "bib": card.get("bib"), "name": card.get("name") or "", "team": card.get("team") or "",
            "place": card.get("place") or "", "attempt": card.get("attempt") or 0,
            "slot": card.get("slot", "idle"),
            "timerText": timer.get("text", "") if timer.get("active") else "",
            "timerSeconds": secs or 0, "timerTotal": total,
            "timerFrac": (secs / total) if (secs and total) else 0.0,
            "timerLow": bool(secs) and secs <= YELLOW_SEC,
            "result": card.get("result") or "", "wind": card.get("wind") or "",
            "windOver": wind_over(card.get("wind")),
            "height": card.get("height") or "", "lastMark": card.get("last_mark") or "",
            "markLabel": MARK_LABELS.get(card.get("last_mark") or "", ""),
            "marks": card.get("marks") or "",
        }
        v["surname"], v["initial"] = split_name(v["name"])
        v["flag"] = flag_key(v["team"])
        v["flagLabel"] = FLAG_LABELS.get(v["flag"], v["flag"])
        if subtype == "jump_v":
            rows = sorted((r for r in d["vertical"] if r["event_no"] == key[0]
                           and r["round"] == key[1] and r["bib"] == card["bib"]),
                          key=lambda r: r["seq"])
            v["heights"] = [{"height": r["height"], "marks": r["marks"]} for r in rows][-6:]
        else:
            rows = sorted((a for a in d["attempts"] if a["event_no"] == key[0]
                           and a["round"] == key[1] and a["bib"] == card["bib"]),
                          key=lambda a: a["attempt"])
            best = max((mark_value(a["mark"]) or 0 for a in rows), default=0)
            v["series"] = [{"n": a["attempt"], "mark": a["mark"], "wind": a.get("wind") or "",
                            "windOver": wind_over(a.get("wind")),
                            "best": best > 0 and mark_value(a["mark"]) == best} for a in rows]
            v["best"] = f"{best:.2f}" if best else ""
        return v

    # ----- бег -----
    def _clock_running(self, timer: dict, now: float) -> bool:
        if not timer or timer.get("stopped") or timer.get("pre_start"):
            return False
        if timer.get("seconds") is None or "received" not in timer:
            return False                       # из снимка или без времени — не идёт
        return now - timer["received"] <= CLOCK_STALE_SEC

    def _finish_view(self, now: float) -> dict:
        d = self.data
        timer = d.get("timer") or {}
        running = self._clock_running(timer, now)
        msg = d.get("message") or []
        out: dict = {"message": " ".join(msg) if msg and now - self.message_at <= MESSAGE_SEC else ""}
        cur = d.get("current")
        heat = None
        if cur:
            k = cur["key"]
            heat = next((h for h in d["heats"] if [h["event_no"], h["round"], h["heat"]] == k
                         and h["kind"] == cur["kind"]), None)
        results_fresh = heat and heat["kind"] == "results" and self.heat_at >= self.clock_started_at
        # часы шли и встали (кадров нет > 1 с), результатов ещё нет — держим последнее время
        stopped = (not running and bool(timer) and "received" in timer and timer.get("seconds") is not None
                   and not timer.get("pre_start") and self.clock_started_at > 0
                   and timer["received"] >= self.heat_at and now - timer["received"] <= STOP_HOLD_SEC
                   and not (heat and heat["kind"] == "results" and self.heat_at >= timer["received"]))
        out["clockStopped"] = stopped
        rows = self._rows(heat) if heat else []
        only_winner = (heat and heat["kind"] == "results" and len(rows) == 1 and rows[0]["place"] == "1")
        if results_fresh and only_winner:
            mode = "finish"                    # оценён пока только победитель — его карточка
        elif results_fresh and self.clock_started_at > 0 and now - self.heat_at <= FINISH_SEC:
            mode = "finish"                    # забег только что закончился — победитель крупно
        elif results_fresh:
            mode = "results"
        elif running or stopped:
            mode = "clock"
        elif heat:
            mode = "results" if heat["kind"] == "results" else "start"
        else:
            mode = "idle"
        out["mode"] = mode
        out["clockText"] = timer.get("text", "") if mode == "clock" else ""
        if heat:
            out.update(eventName=event_title(heat["name"]), heatLabel=f"Забег {heat['heat']}",
                       official=bool(heat["official"]), wind=heat.get("wind") or "",
                       windOver=wind_over(heat.get("wind")), rows=rows)
        else:
            out.update(eventName="", heatLabel="", official=False, wind="", windOver=False, rows=[])
        return out

    @staticmethod
    def _rows(heat: dict) -> list[dict]:
        rows = []
        for l in heat["lines"]:
            rt = _float(l.get("reaction"))
            rows.append({"place": l.get("place") or "", "lane": l.get("lane") or "",
                         "bib": l.get("bib") or "", "name": l.get("name") or "",
                         "team": l.get("team") or "", "time": time_hundredths(l.get("time")),
                         "delta": l.get("delta") or "", "status": l.get("status_text") or "",
                         "statusEn": STATUS_EN.get((l.get("status_text") or "").upper(), l.get("status_text") or ""),
                         "reaction": l.get("reaction") or "",
                         "reactionWarn": rt is not None and 0 < rt < REACTION_LIMIT})

        rows = [r for r in rows if r["name"].strip() or r["bib"].strip()]    # пустые строки Lynx не выводим
        for r in rows:
            r["surname"], r["initial"] = split_name(r["name"])
            r["flag"] = flag_key(r["team"])
            r["flagLabel"] = FLAG_LABELS.get(r["flag"], r["flag"])

        def order(r):
            if r["status"]:
                return (2, 0)
            if r["place"].isdigit():
                return (0, int(r["place"]))
            lane = r["lane"]
            return (1, int(lane) if str(lane).isdigit() else 99)
        if heat["kind"] == "results":
            # ещё не оценённые (нет места, времени и статуса) на табло не выводим
            rows = [r for r in rows if r["place"] or r["time"] or r["status"]]
            rows.sort(key=order)
        else:
            rows.sort(key=lambda r: (1 if r["status"] else 0,
                                     int(r["lane"]) if str(r["lane"]).isdigit() else 99))
        return rows
