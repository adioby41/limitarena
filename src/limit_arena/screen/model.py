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

import json
import time
import re
from dataclasses import dataclass, field

CLOCK_STALE_SEC = 1.0          # кадров нет дольше — часы остановлены (после «Стоп»)
STOP_HOLD_SEC = 120.0          # остановившееся время держим на табло до результатов, но не дольше
CLOCK_JUMP_SEC = 2.0          # время прыгнуло больше чем на 2 с — это новый старт (исправлен с картинки)
MAX_RACE_SEC = 24 * 3600      # время суток идёт отдельным кадром (D), поэтому часы забега — любые до суток
SPRINT_MAX_M = 400            # спринт (решение 15.12.2026): до 400 м включительно; длиннее — «бегущее время + лидеры»
LONG_RACE_M = SPRINT_MAX_M
RACE_START_SEC = 60.0         # часы забега должны пройти через 0…60 с, иначе это не старт
WINNER_SEC = 10.0             # на длинных: карточка победителя столько секунд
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


_NO_TEAM = {"unattached", "independent", "лично", "без команды", "н/к", "-"}


def flag_label(team: str | None, key: str) -> str:
    """Подпись плашки: известная область/страна — её сокращение; иначе команда коротко
    («BLR» как есть, «NIKE» -> «NIK», «University of Texas» -> «UNI»). Без команды — пусто."""
    if key:
        return FLAG_LABELS.get(key, key)
    t = (team or "").strip()
    if not t or t.lower() in _NO_TEAM:
        return ""
    if len(t) <= 4 and " " not in t:
        return t.upper()
    word = re.split(r"[\s\-.,]+", t)[0]
    return word[:3].upper()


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


def event_distance(name: str | None) -> int:
    """Дистанция в метрах из названия вида: «Бег 5000 м», «3000 м с/п», «Ходьба 20 км». 0 — не понять."""
    import re
    s = (name or "").lower().replace(",", ".")
    best = 0
    for m in re.finditer(r"(\d+(?:\.\d+)?)\s*(км|km)?", s):
        v = float(m.group(1)) * (1000 if m.group(2) else 1)
        if s[max(0, m.start() - 1):m.start()] == "u":              # U20 — не дистанция
            continue
        best = max(best, int(v))
    return best


def clock_text(t: str | None) -> str:
    """Бегущее время без пустых часов: «0:14:38.8» -> «14:38.8», «0:05.2» -> «5.2»."""
    import re
    s = (t or "").strip()
    s = re.sub(r"^0+:(?=\d)", "", s)          # «0:14:38.8» / «0:05.2»
    s = re.sub(r"^0(?=\d)", "", s)             # «05.2» -> «5.2», «05:12.3» -> «5:12.3»
    return s


def time_hundredths(t: str | None) -> str:
    """Время как прислал FinishLynx. Тысячные (56.441 / 56.444) Lynx даёт, когда разводит
    равных по сотым, — по правилам они и выводятся. Дописываем только одну цифру: 12.9 -> 12.90."""
    s = (t or "").strip()
    m = _TIME.match(s)
    if m and len(m.group(3)) == 1:
        return s + "0"
    return s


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
    _winner_seen: dict = field(default_factory=dict)
    _clock_ok: bool = False                       # видели старт часов с нуля
    card_at: float = 0.0
    profile: str = ""                      # мероприятие Сборщика   # забег -> когда появился победитель
    # команда Контроллера поверх live: winner / top3 / blank / text / logo (ТЗ п. 6.6, 6.10)
    override: dict | None = None

    # ---------- приём ----------
    def apply(self, msg: dict, now: float | None = None) -> None:
        now = time.time() if now is None else now
        t = msg.get("type")
        if t == "snapshot":
            self.kind = msg.get("kind", "")
            self.node = msg.get("node", "")
            self.profile = msg.get("profile", "")
            self.data = msg.get("data") or {}
            self.data.setdefault("events", [])
            self.data.setdefault("attempts", [])
            self.data.setdefault("vertical", [])
            self.data.setdefault("athletes", [])
            self.data.setdefault("heats", [])
            self.data["roster"] = {}
            for a in self.data["athletes"]:
                self._roster_put(a.get("event_no"), a.get("round"), a.get("bib"),
                                 a.get("name"), a.get("team"), a.get("place"), a.get("best"))
            self.data.setdefault("standings", {})
            self.heat_at = now if self.data.get("current") else 0.0
        elif t == "delta":
            for item in msg.get("items", []):
                self._item(item, now)

    def _item(self, it: dict, now: float) -> None:
        d = self.data
        t = it.get("type")
        if t == "card":
            d["card"] = it
            self.card_at = now
        elif t == "current":
            k = it.get("key") or ["", "", ""]
            self._roster_put(k[0], k[1], it.get("bib"), it.get("name"), it.get("team"), it.get("place"), None)
        elif t == "standings":
            k = it.get("key") or ["", "", ""]
            d.setdefault("standings", {})[f"{k[0]}|{k[1]}"] = it.get("rows") or []
            for r in it.get("rows") or []:
                self._roster_put(k[0], k[1], r.get("bib"), r.get("name"), r.get("team"), r.get("place"), r.get("best"))
        elif t == "timer":
            prev = d.get("timer") or {}
            if self.kind == "finish":
                running_before = self._clock_running(prev, now)
                sec = it.get("seconds")
                # старт — часы пошли после паузы (или с нуля); на соревнованиях время бывает запущено
                # «с ходу» после ошибки — с любого значения, поэтому значение не проверяется
                # скачок часов на идущем времени (старт исправлен «с картинки», время перезапущено без паузы)
                jumped = False
                if running_before and sec is not None and prev.get("seconds") is not None and prev.get("received"):
                    expect = prev["seconds"] + (now - prev["received"])
                    jumped = abs(sec - expect) > CLOCK_JUMP_SEC
                if it.get("pre_start"):
                    self._clock_ok = False         # сброс часов: ждём старт
                elif sec is not None and (sec < RACE_START_SEC or not running_before or jumped):
                    self._clock_ok = True
                d["timer"] = dict(it, received=now)
                if self._clock_ok and not it.get("pre_start") and not it.get("stopped") and (not running_before or jumped):
                    self.clock_started_at = now
                    self._winner_seen.clear()          # новый старт — победитель снова 10 с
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
            if h["kind"] == "results" and any(str(l.get("place") or "") == "1" for l in h["lines"]):
                self._winner_seen.setdefault((h["event_no"], h["round"], h["heat"]), now)
        elif t == "clear":
            d["current"] = None
            self.heat_at = now
        elif t == "message":
            d["message"] = it.get("lines") or []
            self.message_at = now
        elif t == "time_of_day":
            d["time_of_day"] = it.get("text", "")
        elif t == "provisional":               # время победителя по первому лучу (limit_stop_time)
            d["provisional"] = dict(it, received=now)
        elif t == "reaction":                  # реакция ReacTime (строки забега приходят отдельным heat)
            d["reaction"] = it

    def _roster_put(self, ev, rd, bib, name, team, place, best) -> None:
        if not bib:
            return
        ros = self.data.setdefault("roster", {}).setdefault(f"{ev}|{rd}", {})
        cur = ros.get(str(bib), {})
        ros[str(bib)] = {"bib": str(bib), "name": name or cur.get("name", ""), "team": team or cur.get("team", ""),
                         "place": str(place) if place not in (None, "") else cur.get("place", ""),
                         "best": best or cur.get("best", "")}

    # ---------- команды Контроллера ----------
    OVERRIDES = ("winner", "top3", "blank", "text", "logo", "media", "countdown")

    def command(self, widget: str, text: str = "", now: float | None = None) -> None:
        """widget: winner | top3 | blank | text | logo | live (снять команду, вернуть live)."""
        now = time.time() if now is None else now
        if widget not in self.OVERRIDES:
            self.override = None
            return
        card = self.data.get("card") or {}
        cur = self.data.get("current") or {}
        self.override = {"widget": widget, "text": text, "since": now,
                         "key": list(card.get("key") or []) if self.kind == "field" else list(cur.get("key") or [])}

    def _override_expired(self, now: float) -> bool:
        """Итоги, включённые вручную, сами снимаются со стартом следующего забега / вызовом
        следующего вида (ТЗ п. 6.10). Текст, логотип и «пусто» держатся до команды «live»."""
        o = self.override
        if o and o["widget"] == "countdown":           # отсчёт: «СТАРТ» 10 с — и снова live
            try:
                return now > float(json.loads(o.get("text") or "{}").get("at", 0)) + 10
            except (ValueError, TypeError):
                return True
        if not o or o["widget"] not in ("winner", "top3"):
            return False
        if self.kind == "finish":
            if self.clock_started_at > o["since"]:
                return True
            cur = self.data.get("current") or {}
            return self.heat_at > o["since"] and cur.get("kind") == "start" and list(cur.get("key") or []) != o["key"]
        card = self.data.get("card") or {}
        return bool(o["key"]) and bool(card.get("key")) and list(card["key"])[:2] != o["key"][:2]

    def podium(self) -> tuple[str, list[dict]]:
        """(название вида, призёры по местам) для итоговых карточек."""
        d = self.data
        if self.kind == "finish":
            cur = d.get("current") or {}
            k = cur.get("key")
            heat = next((h for h in d.get("heats", []) if k and [h["event_no"], h["round"], h["heat"]] == k
                         and h["kind"] == "results"), None)
            if not heat:
                heat = next((h for h in reversed(d.get("heats", [])) if h["kind"] == "results"), None)
            if not heat:
                return "", []
            rows = [r for r in self._rows(heat) if r["place"].isdigit() and int(r["place"]) <= 3]
            return event_title(heat["name"]), [{"place": r["place"], "surname": r["surname"], "initial": r["initial"],
                                                "flag": r["flag"], "flagLabel": r["flagLabel"], "result": r["time"]}
                                               for r in rows]
        card = d.get("card") or {}
        key = card.get("key") or (d.get("events")[-1:] and [d["events"][-1]["event_no"], d["events"][-1]["round"], ""]) or None
        if not key:
            return "", []
        ev = next((e for e in d.get("events", []) if [e["event_no"], e["round"]] == list(key)[:2]), {})
        ranked = self.field_ranking(key[0], key[1], ev.get("subtype") == "jump_v")
        rows = []
        for a in ranked:
            if int(a["place"]) > 3:
                break
            sur, ini = split_name(a["name"])
            fk = flag_key(a["team"])
            rows.append({"place": str(a["place"]), "surname": sur, "initial": ini, "flag": fk,
                         "flagLabel": flag_label(a["team"], fk), "result": a["best"]})
        return event_title(ev.get("name", "")), rows

    def field_ranking(self, ev_no, rnd, vertical: bool) -> list[dict]:
        """Места считаем сами по всем попыткам (правила WA), а не по месту, которое FieldLynx
        прислал при вызове спортсмена, — то устаревает, как только кто-то его обходит.
        Высота/шест: лучшая взятая высота; при равенстве — меньше неудач на ней,
        затем меньше неудач всего до неё включительно. Длина/метания: лучшая попытка,
        при равенстве — следующая лучшая и т. д. Совсем равные делят место."""
        d = self.data
        ros = d.get("roster", {}).get(f"{ev_no}|{rnd}", {})
        scored = []
        for bib, a in ros.items():
            if vertical:
                rows = sorted((v for v in d.get("vertical", []) if v["event_no"] == ev_no and v["round"] == rnd
                               and v["bib"] == bib), key=lambda v: _float(v["height"]) or 0)
                cleared = [v for v in rows if "O" in (v["marks"] or "")]
                if not cleared:
                    continue
                top = cleared[-1]
                h = _float(top["height"]) or 0
                at_best = (top["marks"] or "").split("O")[0].count("X")
                total = sum((v["marks"] or "").count("X") for v in rows if (_float(v["height"]) or 0) <= h)
                score = (h, -at_best, -total)
                best = top["height"]
            else:
                marks = sorted((mark_value(x["mark"]) for x in d.get("attempts", []) if x["event_no"] == ev_no
                                and x["round"] == rnd and x["bib"] == bib and mark_value(x["mark"])), reverse=True)
                if not marks:
                    continue
                score = tuple(marks)
                best = next(x["mark"] for x in d.get("attempts", []) if x["event_no"] == ev_no and x["round"] == rnd
                            and x["bib"] == bib and mark_value(x["mark"]) == marks[0])
            scored.append((score, {**a, "best": best}))
        scored.sort(key=lambda t: t[0], reverse=True)
        out, prev, place = [], None, 0
        for i, (sc, a) in enumerate(scored):
            if sc != prev:
                place = i + 1
                prev = sc
            out.append({**a, "place": place})
        if not out:                                   # данных попыток нет — таблица FieldLynx
            st = d.get("standings", {}).get(f"{ev_no}|{rnd}") or []
            out = [{**r, "place": int(r["place"])} for r in st if str(r.get("place", "")).isdigit()]
            out.sort(key=lambda r: r["place"])
        return out

    def _override_view(self, base: dict, now: float) -> dict | None:
        o = self.override
        if not o:
            return None
        if self._override_expired(now):
            self.override = None
            return None
        w = o["widget"]
        if w in ("winner", "top3"):
            name, rows = self.podium()
            if not rows:
                return {**base, "mode": "idle", "override": w}      # итогов ещё нет — логотип
            if w == "winner":
                first = rows[0]
                return {**base, "mode": "winner", "eventName": name, "override": w, **first}
            # при дележе мест — все, кто в тройке (две «3» и т. д.), Top3.qml пишет их в столбик
            top = [r for r in rows if str(r.get("place", "")).isdigit() and int(r["place"]) <= 3] or rows[:3]
            return {**base, "mode": "top3", "eventName": name, "rows": top, "override": w}
        if w == "text":
            return {**base, "mode": "text", "text": o.get("text", ""), "override": w}
        if w == "blank":
            return {**base, "mode": "blank", "override": w}
        if w == "countdown":                             # обратный отсчёт до начала вида
            try:
                c = json.loads(o.get("text") or "{}")
            except ValueError:
                c = {}
            return {**base, "mode": "countdown", "title": c.get("title", ""), "at": float(c.get("at") or 0), "override": w}
        if w == "media":
            name = o.get("text", "")
            kind = "video" if name.lower().rsplit(".", 1)[-1] in ("mp4", "mov", "m4v", "webm", "avi", "mkv", "wmv") else "image"
            return {**base, "mode": "media", "media": name, "mediaKind": kind, "override": w}
        return {**base, "mode": "idle", "timeOfDay": "", "override": w}           # logo

    def live_busy(self, now: float | None = None) -> bool:
        """Идёт забег или попытка — событие расписания подождёт (ТЗ п. 6.10)."""
        now = time.time() if now is None else now
        if self.kind == "finish":
            return self._clock_running(self.data.get("timer") or {}, now)
        card = self.data.get("card") or {}
        return card.get("slot") == "timer" and bool((card.get("timer") or {}).get("active"))

    START_HOLD_SEC = 60.0      # стартовый на большом экране держится, потом снова очередь
    RESULT_HOLD_SEC = 30.0     # результаты забега — столько, потом очередь
    CARD_HOLD_SEC = 20.0       # сектор: спортсмен вызван / результат попытки

    def attention(self, now: float | None = None) -> bool:
        """Живое событие, ради которого очередь программы встаёт: забег, свежие результаты
        или стартовый, попытка в секторе."""
        now = time.time() if now is None else now
        if not self.connected:
            return False
        if self.live_busy(now):
            return True
        if self.kind == "finish":
            mode = self._finish_view(now).get("mode")
            if mode in ("clock", "finish", "chase"):
                return True
            cur = self.data.get("current") or {}
            hold = self.START_HOLD_SEC if cur.get("kind") == "start" else self.RESULT_HOLD_SEC
            return bool(cur) and now - self.heat_at < hold
        return bool(self.data.get("card")) and now - self.card_at < self.CARD_HOLD_SEC

    # ---------- что рисовать ----------
    def view(self, now: float | None = None) -> dict:
        now = time.time() if now is None else now
        base = {"kind": self.kind, "node": self.node, "connected": self.connected,
                "timeOfDay": self.data.get("time_of_day", "")}
        ov = self._override_view(base, now)
        if ov is not None:
            return ov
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
        v["flagLabel"] = flag_label(v["team"], v["flag"])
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
        if timer["seconds"] >= MAX_RACE_SEC:
            return False                       # «10:23:31» — часы Lynx идут с утра без старта, это не забег
        if not self._clock_ok:
            return False                       # «49:29» без старта с нуля — часы не сброшены, не забег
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
                   and timer.get("seconds") < MAX_RACE_SEC
                   and not timer.get("pre_start") and self.clock_started_at > 0
                   and timer["received"] >= self.heat_at and now - timer["received"] <= STOP_HOLD_SEC
                   and not (heat and heat["kind"] == "results" and self.heat_at >= timer["received"]))
        out["clockStopped"] = stopped
        rows = self._rows(heat) if heat else []
        only_winner = (heat and heat["kind"] == "results" and len(rows) == 1 and rows[0]["place"] == "1")
        long_race = bool(heat) and event_distance(heat["name"]) > SPRINT_MAX_M
        first_at = None
        if results_fresh and rows and rows[0]["place"] == "1" and \
                (heat["event_no"], heat["round"], heat["heat"]) in self._winner_seen:
            hk = (heat["event_no"], heat["round"], heat["heat"])
            first_at = self._winner_seen.setdefault(hk, now)
        # предварительное время победителя (табло limit_stop_time замерло на первом луче) — этого забега
        pv = d.get("provisional") or {}
        prov = pv.get("text") or ""
        if prov and (pv.get("received", 0) < self.clock_started_at or not self.clock_started_at):
            prov = ""
        out["provisional"] = ""
        out["leaders"] = []
        if long_race and (running or stopped) and not (results_fresh and first_at is not None and not running):
            # 800 м и дальше: бегущее время крупно, пока идёт забег; под ним плашка — предварительное время
            # победителя, после 1 места — 1, 2, 3 с фамилиями и временем
            mode = "clock"
            if results_fresh and rows and rows[0]["place"] == "1":
                out["leaders"] = [r for r in rows if r["place"] in ("1", "2", "3")][:3]
            elif prov:
                out["leaders"] = [{"place": "1", "surname": "", "initial": "", "time": time_hundredths(prov),
                                   "provisional": True, "flag": "", "flagLabel": ""}]
        elif results_fresh and long_race and first_at is not None:
            # время встало / кадры кончились — победитель крупно 10 с, затем результаты
            t0 = max(first_at, timer.get("received") or first_at)
            mode = "finish" if now - t0 <= WINNER_SEC else "results"
        elif (results_fresh and first_at is not None and now - first_at <= WINNER_SEC
              and not long_race):
            mode = "finish"                    # первый финишировал — победитель крупно 10 с
        elif results_fresh and only_winner:
            mode = "finish"                    # оценён пока только победитель — его карточка
        elif (results_fresh and self.clock_started_at > 0 and now - self.heat_at <= FINISH_SEC
              and first_at is None):
            # забег только что закончился — победитель крупно; если его 10 с уже отстояли,
            # новые результаты (дописали ещё кого-то) — сразу таблица, победитель снова не выходит
            mode = "finish"
        elif results_fresh:
            mode = "results"
        elif running or stopped:
            mode = "clock"
            if prov:                           # спринт: победитель пересёк луч — крупно его предварительное время
                out["provisional"] = time_hundredths(prov)
        elif heat:
            mode = "results" if heat["kind"] == "results" else "start"
        else:
            mode = "idle"
        out["mode"] = mode
        out["clockText"] = clock_text(timer.get("text", "")) if mode in ("clock", "chase") else ""
        if out["provisional"]:
            out["clockStopped"] = True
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
            r["flagLabel"] = flag_label(r["team"], r["flag"])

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
