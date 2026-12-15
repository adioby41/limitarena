"""Таблицы для большого экрана (Full HD): чистые функции над данными ScreenModel.

Каждая возвращает вид {"mode": "table", "title", "subtitle", "columns": [...], "rows": [...]},
который рисует Table.qml страницами по 10 строк.

  heat_table      — стартовый или результаты одного забега;
  round_summary   — общая таблица всех забегов круга (по времени);
  final_lineup    — состав финала: Q — первые N в каждом забеге, q — следующие M лучших по времени;
  field_table     — итоги технического вида после K попыток (места по правилам WA).
"""
from __future__ import annotations

from .model import (FLAG_LABELS, STATUS_EN, ScreenModel, _float, event_title, flag_key, mark_value,
                    split_name, time_hundredths)

ROUND_NAMES = {"1": "Забеги", "2": "Полуфиналы", "3": "Финал"}


def time_seconds(t: str | None) -> float | None:
    """«56.441» -> 56.441, «1:50.20» -> 110.2, «1:02:03.5» -> 3723.5."""
    s = (t or "").strip()
    if not s:
        return None
    try:
        parts = [float(p) for p in s.replace(",", ".").split(":")]
    except ValueError:
        return None
    v = 0.0
    for p in parts:
        v = v * 60 + p
    return v if v > 0 else None


def _person(name: str, team: str) -> dict:
    sur, ini = split_name(name)
    fk = flag_key(team)
    parts = (name or "").split()
    first = " ".join(p[:1].upper() + p[1:].lower() for p in parts[:-1])     # большой экран: имя целиком
    return {"surname": sur, "initial": ini, "first": first, "team": team or "", "flag": fk, "flagLabel": FLAG_LABELS.get(fk, fk)}


def _run_line(l: dict) -> dict:
    st = (l.get("status_text") or "").upper()
    return {**_person(l.get("name") or "", l.get("team") or ""),
            "place": str(l.get("place") or ""), "lane": str(l.get("lane") or ""), "bib": str(l.get("bib") or ""),
            "time": time_hundredths(l.get("time")), "sec": time_seconds(l.get("time")),
            "status": STATUS_EN.get(st, st) if st else "", "reaction": l.get("reaction") or ""}


def _heats(m: ScreenModel, ev, rnd, kind="results") -> list[dict]:
    return sorted((h for h in m.data.get("heats", []) if str(h["event_no"]) == str(ev)
                   and str(h["round"]) == str(rnd) and h["kind"] == kind),
                  key=lambda h: int(h["heat"]) if str(h["heat"]).isdigit() else 0)


def _title(m: ScreenModel, ev, rnd) -> str:
    hs = [h for h in m.data.get("heats", []) if str(h["event_no"]) == str(ev) and str(h["round"]) == str(rnd)]
    return event_title(hs[-1]["name"]) if hs else ""


RUN_COLS = [{"key": "place", "label": "", "w": 7, "kind": "place"},
            {"key": "lane", "label": "ДОР", "w": 6, "align": "center"},
            {"key": "bib", "label": "№", "w": 7, "align": "center"},
            {"key": "name", "label": "", "w": 40, "kind": "name"},
            {"key": "team", "label": "", "w": 14, "kind": "team"},
            {"key": "result", "label": "", "w": 18, "align": "right", "kind": "result"},
            {"key": "mark", "label": "", "w": 8, "align": "center", "kind": "mark"}]


def _cells(r: dict, result: str = "", mark: str = "", place: str | None = None) -> dict:
    return {"place": r["place"] if place is None else place, "lane": r.get("lane", ""), "bib": str(r.get("bib") or ""),
            "surname": r["surname"], "initial": r["initial"], "first": r.get("first", ""), "team": r["flagLabel"] or r["team"],
            "flag": r.get("flag", ""), "result": result, "resultRed": bool(r.get("status")), "mark": mark}


def heat_table(m: ScreenModel, ev, rnd, heat, kind: str | None = None) -> dict | None:
    """Один забег. kind None — результаты, если есть, иначе стартовый."""
    hs = [h for h in m.data.get("heats", []) if [str(h["event_no"]), str(h["round"]), str(h["heat"])]
          == [str(ev), str(rnd), str(heat)] and (kind is None or h["kind"] == kind)]
    if not hs:
        return None
    h = next((x for x in hs if x["kind"] == "results"), hs[0])
    rows = [_run_line(l) for l in h["lines"] if (l.get("name") or "").strip() or (l.get("bib") or "").strip()]
    if h["kind"] == "results":
        rows = [r for r in rows if r["place"] or r["time"] or r["status"]]
        rows.sort(key=lambda r: (2, 0) if r["status"] else ((0, int(r["place"])) if r["place"].isdigit()
                                                             else (1, r["sec"] or 1e9)))
        cells = [_cells(r, r["status"] or r["time"]) for r in rows]
        sub = ("Результаты" if not h.get("official") else "Официальные результаты")
        cols = [c for c in RUN_COLS if c["key"] not in ("mark", "lane")]   # результаты: дорожка не нужна
    else:
        rows.sort(key=lambda r: int(r["lane"]) if r["lane"].isdigit() else 99)
        cells = [_cells(r, place="") for r in rows]
        sub = "Стартовый протокол"
        cols = [c for c in RUN_COLS if c["key"] not in ("place", "result", "mark")]
    wind = h.get("wind") or ""
    return {"mode": "table", "title": event_title(h["name"]),
            "subtitle": f"{ROUND_NAMES.get(str(rnd), '')} · Забег {h['heat']} · {sub}".strip(" ·")
                        + (f" · ветер {wind}" if wind and h["kind"] == "results" else ""),
            "columns": cols, "rows": cells}


def round_summary(m: ScreenModel, ev, rnd) -> dict | None:
    """Все забеги круга одной таблицей по времени; сошедшие и снятые — в конце."""
    rows = []
    for h in _heats(m, ev, rnd):
        for l in h["lines"]:
            r = _run_line(l)
            if r["surname"] and (r["sec"] or r["status"]):
                rows.append({**r, "heat": str(h["heat"])})
    if not rows:
        return None
    rows.sort(key=lambda r: (1, 0) if r["status"] or not r["sec"] else (0, r["sec"]))
    out, prev, place = [], None, 0
    for i, r in enumerate(rows):
        if r["status"] or not r["sec"]:
            out.append(_cells(r, r["status"], place=""))
            continue
        if r["sec"] != prev:
            place, prev = i + 1, r["sec"]
        c = _cells(r, r["time"], place=str(place))
        c["lane"] = r["heat"]
        out.append(c)
    cols = [dict(c, label="ЗАБ") if c["key"] == "lane" else c for c in RUN_COLS if c["key"] != "mark"]
    return {"mode": "table", "title": _title(m, ev, rnd),
            "subtitle": f"{ROUND_NAMES.get(str(rnd), '')} · Общая таблица".strip(" ·"),
            "columns": cols, "rows": out}


def final_lineup(m: ScreenModel, ev, rnd, q_heat: int, q_time: int) -> dict | None:
    """Состав финала по правилам квалификации: Q — первые q_heat мест в каждом забеге,
    q — следующие q_time лучших по времени среди остальных."""
    heats = _heats(m, ev, rnd)
    if not heats:
        return None
    big_q, rest = [], []
    for h in heats:
        for l in h["lines"]:
            r = _run_line(l)
            if not r["surname"] or r["status"] or not r["sec"]:
                continue
            (big_q if r["place"].isdigit() and int(r["place"]) <= q_heat else rest).append(r)
    rest.sort(key=lambda r: r["sec"])
    small_q = rest[:max(0, q_time)]
    fin = [(r, "Q") for r in big_q] + [(r, "q") for r in small_q]
    fin.sort(key=lambda t: t[0]["sec"])
    rows = [_cells(r, r["time"], mark, place=str(i + 1)) for i, (r, mark) in enumerate(fin)]
    for c in rows:
        c["lane"] = ""
    cols = [c for c in RUN_COLS if c["key"] != "lane"]
    return {"mode": "table", "title": _title(m, ev, rnd),
            "subtitle": f"Состав финала · Q — первые {q_heat} в забеге · q — ещё {q_time} по времени",
            "columns": cols, "rows": rows}


def field_table(m: ScreenModel, ev, rnd) -> dict | None:
    """Итоги технического вида после сделанных попыток: места, все попытки, лучший результат."""
    d = m.data
    evs = [e for e in d.get("events", []) if str(e["event_no"]) == str(ev) and str(e["round"]) == str(rnd)]
    if not evs:
        return None
    e = evs[-1]
    vertical = e.get("subtype") == "jump_v"
    ros = d.get("roster", {}).get(f"{e['event_no']}|{e['round']}", {})
    ranked = m.field_ranking(e["event_no"], e["round"], vertical)
    seen = {str(a.get("bib")) for a in ranked}
    rest = [{**a, "bib": bib, "place": "", "best": ""} for bib, a in ros.items() if str(bib) not in seen]
    rows = []
    if vertical:
        # высот бывает 10–15: видны последние 9; у кого все прыжки раньше — только место и результат
        hts = sorted({v["height"] for v in d.get("vertical", []) if str(v["event_no"]) == str(ev)
                      and str(v["round"]) == str(rnd)}, key=lambda x: _float(x) or 0)[-9:]
        cols = [{"key": "place", "label": "", "w": 6, "kind": "place"},
                {"key": "bib", "label": "№", "w": 6, "align": "center"},
                {"key": "name", "label": "", "w": 26, "kind": "name"},
                {"key": "team", "label": "", "w": 8, "kind": "team"}]
        cols += [{"key": f"a{i}", "label": h, "w": 6, "align": "center", "kind": "attempt"} for i, h in enumerate(hts)]
        cols.append({"key": "result", "label": "", "w": 10, "align": "right", "kind": "result"})
        for a in ranked + rest:
            marks = {v["height"]: v["marks"] or "" for v in d.get("vertical", []) if str(v["event_no"]) == str(ev)
                     and str(v["round"]) == str(rnd) and str(v["bib"]) == str(a.get("bib"))}
            best = a.get("best") or ("NM" if marks else "")
            c = _cells({**_person(a.get("name") or "", a.get("team") or ""), "bib": a.get("bib"), "place": str(a["place"]),
                        "status": best == "NM"}, best)
            for i, h in enumerate(hts):
                c[f"a{i}"] = marks.get(h, "")
            rows.append(c)
        after = f"высота {hts[-1]}" if hts else ""
    else:
        att = [x for x in d.get("attempts", []) if str(x["event_no"]) == str(ev) and str(x["round"]) == str(rnd)]
        n = max([int(x["attempt"]) for x in att] or [0])
        k = max(n, 3) if n <= 3 else 6
        cols = [{"key": "place", "label": "", "w": 7, "kind": "place"},
                {"key": "bib", "label": "№", "w": 6, "align": "center"},
                {"key": "name", "label": "", "w": 30 if k > 3 else 36, "kind": "name"},
                {"key": "team", "label": "", "w": 11, "kind": "team"}]
        cols += [{"key": f"a{i}", "label": str(i + 1), "w": 7 if k > 3 else 10, "align": "center", "kind": "attempt"}
                 for i in range(k)]
        cols.append({"key": "result", "label": "", "w": 12, "align": "right", "kind": "result"})
        for a in ranked + rest:
            mine = {int(x["attempt"]): x["mark"] for x in att if str(x["bib"]) == str(a.get("bib"))}
            best = a.get("best") or ("NM" if mine else "")
            c = _cells({**_person(a.get("name") or "", a.get("team") or ""), "bib": a.get("bib"), "place": str(a["place"]), "status": best == "NM"}, best)
            bv = mark_value(a.get("best"))
            for i in range(k):
                mk = mine.get(i + 1, "")
                c[f"a{i}"] = mk
                c[f"a{i}Best"] = bool(bv) and mark_value(mk) == bv
            rows.append(c)
        after = f"после {n} попыт{'ки' if n == 1 else 'ок'}" if n else ""
    return {"mode": "table", "title": event_title(e.get("name", "")),
            "subtitle": ("Итоги · " + after).strip(" ·"), "columns": cols, "rows": rows}


def catalog(m: ScreenModel) -> list[dict]:
    """Что можно вывести из этого Сборщика: виды, круги, забеги (для Контроллера)."""
    d = m.data
    out = []
    if m.kind == "finish":
        seen = {}
        for h in d.get("heats", []):
            k = (str(h["event_no"]), str(h["round"]))
            it = seen.setdefault(k, {"event_no": k[0], "round": k[1], "name": event_title(h["name"]),
                                     "heats": set(), "results": 0})
            it["heats"].add(str(h["heat"]))
            it["name"] = event_title(h["name"])
            if h["kind"] == "results":
                it["results"] += 1
        for it in seen.values():
            it["heats"] = sorted(it["heats"], key=lambda x: int(x) if x.isdigit() else 0)
            if it["event_no"] in ("0", "000") and not it["name"]:
                continue
            out.append(it)
    else:
        for e in d.get("events", []):
            out.append({"event_no": str(e["event_no"]), "round": str(e["round"]), "name": event_title(e["name"])})
    return out


def build(item: dict, m: ScreenModel | None) -> dict | None:
    """Пункт очереди / команды «таблица» -> вид. item["what"]: heat | summary | final | field."""
    if m is None:
        return None
    w = item.get("what")
    ev, rnd = item.get("event_no"), item.get("round")
    if w == "heat":
        return heat_table(m, ev, rnd, item.get("heat"))
    if w == "summary":
        return round_summary(m, ev, rnd)
    if w == "final":
        return final_lineup(m, ev, rnd, int(item.get("q") or 0), int(item.get("qt") or 0))
    if w == "field":
        return field_table(m, ev, rnd)
    return None


# ---------- представление участников (ТЗ п. 6.11) ----------
def intro_list(m: ScreenModel, ev, rnd, heat=None) -> dict | None:
    """Кого представлять: бег — стартовый забега по дорожкам; сектор — участники вида по порядку.
    -> {"title", "subtitle", "kind", "athletes": [{order, bib, surname, firstname, team, flagLabel}]}"""
    d = m.data or {}
    out = []
    if m.kind == "finish":
        hs = [h for h in d.get("heats", []) if [str(h["event_no"]), str(h["round"]), str(h["heat"])]
              == [str(ev), str(rnd), str(heat)]]
        if not hs:
            return None
        h = next((x for x in hs if x["kind"] == "start"), hs[0])
        for l in h["lines"]:
            if not (l.get("name") or "").strip():
                continue
            out.append({"order": str(l.get("lane") or ""), "bib": str(l.get("bib") or ""), **_names(l.get("name")),
                        "team": l.get("team") or "", "flagLabel": FLAG_LABELS.get(flag_key(l.get("team")), "")})
        out.sort(key=lambda a: int(a["order"]) if a["order"].isdigit() else 99)
        title = event_title(h["name"])
        sub = f"{ROUND_NAMES.get(str(rnd), '')} · Забег {heat}".strip(" ·")
    else:
        evs = [e for e in d.get("events", []) if str(e["event_no"]) == str(ev) and str(e["round"]) == str(rnd)]
        if not evs:
            return None
        ros = d.get("roster", {}).get(f"{evs[-1]['event_no']}|{evs[-1]['round']}", {})
        for i, (bib, a) in enumerate(ros.items()):
            out.append({"order": str(i + 1), "bib": str(bib), **_names(a.get("name")), "team": a.get("team") or "",
                        "flagLabel": FLAG_LABELS.get(flag_key(a.get("team")), "")})
        title = event_title(evs[-1].get("name", ""))
        sub = "Финал" if str(rnd) == "3" else ""
    if not out:
        return None
    return {"title": title, "subtitle": sub, "kind": m.kind, "athletes": out}


def _names(name) -> dict:
    """Lynx: «Имя Фамилия» -> фамилия крупно, имя полностью."""
    parts = (name or "").split()
    if not parts:
        return {"surname": "", "firstname": ""}
    if len(parts) == 1:
        return {"surname": parts[0].upper(), "firstname": ""}
    return {"surname": parts[-1].upper(), "firstname": " ".join(parts[:-1])}


# ---------- линейка вдоль ямы (прыжки в длину и тройной) ----------
RULER_DEFAULT = {"long": (5.0, 9.0), "triple": (11.0, 18.0)}


def ruler_view(m: ScreenModel, records: dict | None = None, cfg: dict | None = None) -> dict:
    """Линейка (длина, тройной) на ряду табло: увеличенная шкала вокруг результатов, сверху результат попытки
    с ветром, полосы попытки и лидера, метки 2 и 3 мест и рекорда РБ (без фамилий).
    Шкала стационарная, выставляется до соревнований: cfg {"from": 5, "to": 9} — длина,
    {"from3": 11, "to3": 18} — тройной; не задана — RULER_DEFAULT.
    Не длина и не тройной — пустая шкала."""
    cfg = cfg or {}
    out = {"mode": "ruler", "eventName": "", "flip": bool(cfg.get("flip")), "bg": cfg.get("bg") or "",
           "marks": [], "current": None}
    d = m.data
    card = d.get("card") or {}
    key = card.get("key") or []
    ev = next((e for e in d.get("events", []) if key and [e["event_no"], e["round"], e["flight"]] == key), None)
    if ev is None and d.get("events"):
        ev = d["events"][-1]
    marks, cur = [], None
    if ev is not None and (card.get("subtype") or ev.get("subtype")) == "jump_h":
        no, rnd = ev["event_no"], ev["round"]
        ranking = m.field_ranking(no, rnd, False)
        for a in ranking[:3]:
            v = mark_value(a.get("best"))
            if v:
                marks.append({"kind": str(a["place"]), "value": v, "mark": f"{v:.2f}"})
        rec = (records or {}).get(str(no))
        if rec and mark_value(rec.get("mark")):
            v = mark_value(rec["mark"])
            marks.append({"kind": "nr", "value": v, "mark": f"{v:.2f}", "label": rec.get("label") or "Рекорд РБ"})
        if card.get("bib") and [str(x) for x in key[:2]] == [str(no), str(rnd)]:
            res = card.get("result") or card.get("last_mark") or ""
            v = mark_value(res)
            nm = _names(card.get("name") or "")
            me = next((a for a in ranking if str(a.get("bib")) == str(card.get("bib"))), {})
            cur = {"kind": "cur", "value": v, "mark": f"{v:.2f}" if v else (res or "").upper(),
                   "surname": nm["surname"], "initial": (nm["firstname"][:1] + ".") if nm["firstname"] else "",
                   "team": me.get("team") or card.get("team") or "", "place": me.get("place") or "",
                   "flag": flag_key(me.get("team") or card.get("team") or ""),
                   "attempt": card.get("attempt") or 0, "wind": card.get("wind") or ""}
        out["eventName"] = event_title(ev.get("name", ""))
    # шкала стационарная: выставляется до соревнований, своя для длины и для тройного
    triple = "тройн" in (out["eventName"] or "").lower()
    lo, hi = (_float(cfg.get("from3")), _float(cfg.get("to3"))) if triple else (_float(cfg.get("from")), _float(cfg.get("to")))
    if lo is None or hi is None or hi - lo < 0.5:
        lo, hi = RULER_DEFAULT["triple" if triple else "long"]
    out.update({"from": lo, "to": hi, "marks": marks, "current": cur})
    return out
