"""Отчёт о соревновании (PDF): сколько шёл каждый вид и забег, паузы, хронология.

Данные — журналы Сборщиков (collector/journal.py), которые Контроллер забирает по сети.
summarize(журналы) — чистая функция (проверяется тестами), build_pdf(сводка, путь) — PDF.
"""
from __future__ import annotations

import time
from pathlib import Path

ASSETS = Path(__file__).resolve().parent.parent / "screen" / "assets" / "fonts"


def hm(ts: float | None) -> str:
    return time.strftime("%H:%M:%S", time.localtime(ts)) if ts else "—"


def dur(sec: float | None) -> str:
    if sec is None or sec < 0:
        return "—"
    sec = int(round(sec))
    h, m, s = sec // 3600, sec % 3600 // 60, sec % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def race_time(s) -> str:
    if s is None:
        return "—"
    m, sec = divmod(float(s), 60)
    return f"{int(m)}:{sec:04.1f}" if m else f"{sec:.1f}"


def summarize(journals: list[dict], profile: str = "") -> dict:
    """journals: [{"node", "kind", "entries": [...], "events": [...]}] -> сводка для отчёта."""
    allent = []
    races: dict = {}               # ключ забега -> записи
    fields: dict = {}              # ключ вида -> данные
    for j in journals:
        src = j.get("node", "")
        names = {f"{e['event_no']}-{e['round']}": e.get("name", "") for e in j.get("events") or []}
        for e in j.get("entries") or []:
            e = {**e, "source": src}
            if e["kind"] != "attempt":
                allent.append(e)
            if j.get("kind") == "finish" and e["key"]:
                r = races.setdefault((src, e["key"]), {"key": e["key"], "source": src, "name": "", "starts": []})
                if e["data"].get("name"):
                    r["name"] = e["data"]["name"]
                if e["kind"] == "race_start":
                    r["starts"].append({"start": e["ts"]})
                elif e["kind"] == "race_stop" and r["starts"]:
                    r["starts"][-1].update(stop=e["ts"], race=e["data"].get("race_seconds"))
                elif e["kind"] in ("startlist", "results", "official"):
                    r.setdefault(e["kind"], e["ts"])
                    if e["data"].get("participants"):
                        r["participants"] = e["data"]["participants"]
            if j.get("kind") == "field":
                k = e["data"].get("event") if e["kind"] == "attempt" else e["key"]
                if not k:
                    continue
                f = fields.setdefault((src, k), {"key": k, "source": src, "name": names.get(k, ""),
                                                 "open": None, "first": None, "last": None, "bibs": set(), "attempts": set()})
                if e["kind"] == "field_open":
                    f["open"] = f["open"] or e["ts"]
                    f["name"] = f["name"] or e["data"].get("name", "")
                elif e["kind"] == "attempt":
                    f["first"] = min(f["first"] or e["ts"], e["ts"])
                    f["last"] = max(f["last"] or e["ts"], e["ts"])
                    f["bibs"].add(e["data"].get("bib"))
                    f["attempts"].add(e["key"])

    race_rows = []
    for r in races.values():
        st = r["starts"][-1] if r["starts"] else {}
        parts = r["key"].split("-")
        race_rows.append({"name": r["name"], "heat": parts[2] if len(parts) > 2 else "", "round": parts[1] if len(parts) > 1 else "",
                          "source": r["source"], "startlist": r.get("startlist"), "start": st.get("start"),
                          "stop": st.get("stop"), "race": st.get("race"), "restarts": max(0, len(r["starts"]) - 1),
                          "results": r.get("results"), "official": r.get("official"),
                          "participants": r.get("participants")})
    race_rows.sort(key=lambda x: x["start"] or x["startlist"] or x["results"] or 0)
    prev_stop, gaps = None, []
    for x in race_rows:
        x["gap"] = (x["start"] - prev_stop) if (x["start"] and prev_stop) else None
        if x["gap"] is not None:
            gaps.append(x["gap"])
        prev_stop = x["stop"] or prev_stop

    # виды бега целиком: от первого стартового до последних результатов
    ev_rows: dict = {}
    for x in race_rows:
        k = (x["name"], x["round"])
        e = ev_rows.setdefault(k, {"name": x["name"], "round": x["round"], "heats": 0, "begin": None, "end": None})
        e["heats"] += 1
        for t in (x["startlist"], x["start"]):
            if t:
                e["begin"] = min(e["begin"] or t, t)
        for t in (x["official"], x["results"], x["stop"]):
            if t:
                e["end"] = max(e["end"] or t, t)
    field_rows = []
    for f in fields.values():
        begin = f["first"] or f["open"]
        field_rows.append({"name": f["name"] or f["key"], "source": f["source"], "open": f["open"], "first": f["first"],
                           "last": f["last"], "dur": (f["last"] - begin) if (f["last"] and begin) else None,
                           "athletes": len([b for b in f["bibs"] if b]), "attempts": len(f["attempts"])})
    field_rows.sort(key=lambda x: x["first"] or x["open"] or 0)
    allent.sort(key=lambda e: e["ts"])
    t0 = allent[0]["ts"] if allent else None
    t1 = max([e["ts"] for e in allent] + [f["last"] for f in field_rows if f["last"]]) if allent else None
    return {"profile": profile, "begin": t0, "end": t1, "total": (t1 - t0) if t0 and t1 else None,
            "races": race_rows, "race_events": sorted(ev_rows.values(), key=lambda e: e["begin"] or 0),
            "fields": field_rows, "avg_gap": (sum(gaps) / len(gaps)) if gaps else None,
            "max_gap": max(gaps) if gaps else None, "timeline": allent,
            "days": sorted({time.strftime("%d.%m.%Y", time.localtime(e["ts"])) for e in allent})}


def build_pdf(s: dict, path: Path) -> Path:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    for n, f in (("Body", "DejaVuSans.ttf"), ("BodyB", "DejaVuSans-Bold.ttf"), ("Head", "Oswald-Bold.ttf")):
        try:
            pdfmetrics.getFont(n)
        except KeyError:
            pdfmetrics.registerFont(TTFont(n, str(ASSETS / f)))
    graphite, lime = colors.HexColor("#16181A"), colors.HexColor("#C6F432")
    h1 = ParagraphStyle("h1", fontName="Head", fontSize=24, leading=28, textColor=graphite)
    h2 = ParagraphStyle("h2", fontName="Head", fontSize=15, leading=19, textColor=graphite, spaceBefore=10, spaceAfter=6)
    p = ParagraphStyle("p", fontName="Body", fontSize=9.5, leading=13)
    small = ParagraphStyle("s", fontName="Body", fontSize=8, leading=10, textColor=colors.HexColor("#666666"))

    def table(head, rows, widths):
        t = Table([head] + rows, colWidths=[w * mm for w in widths], repeatRows=1, hAlign="LEFT")
        t.setStyle(TableStyle([
            ("FONT", (0, 0), (-1, 0), "BodyB", 8), ("FONT", (0, 1), (-1, -1), "Body", 8.5),
            ("BACKGROUND", (0, 0), (-1, 0), graphite), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F2F2EE")]),
            ("LINEBELOW", (0, 0), (-1, 0), 1.5, lime), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
        return t

    story = [Paragraph("ОТЧЁТ О СОРЕВНОВАНИИ", h1),
             Paragraph(s.get("profile") or "Без мероприятия (по дням)", ParagraphStyle("pp", parent=p, fontSize=12, leading=16)),
             Spacer(1, 4),
             Paragraph(f"Дни: {', '.join(s['days']) or '—'} &nbsp;·&nbsp; начало {hm(s['begin'])} &nbsp;·&nbsp; "
                       f"окончание {hm(s['end'])} &nbsp;·&nbsp; всего {dur(s['total'])}", p),
             Paragraph(f"Забегов: {len(s['races'])} &nbsp;·&nbsp; видов бега: {len(s['race_events'])} &nbsp;·&nbsp; "
                       f"технических видов: {len(s['fields'])} &nbsp;·&nbsp; пауза между забегами: средняя "
                       f"{dur(s['avg_gap'])}, наибольшая {dur(s['max_gap'])}", p)]
    if s["race_events"]:
        story += [Paragraph("БЕГ — ВИДЫ", h2),
                  table(["Вид", "Круг", "Забегов", "Начало", "Окончание", "Длительность"],
                        [[Paragraph(e["name"], p), {"1": "забеги", "2": "полуфинал", "3": "финал"}.get(e["round"], e["round"]),
                          e["heats"], hm(e["begin"]), hm(e["end"]),
                          dur((e["end"] - e["begin"]) if e["end"] and e["begin"] else None)] for e in s["race_events"]],
                        [92, 22, 18, 26, 26, 30])]
    if s["races"]:
        story += [Paragraph("БЕГ — ЗАБЕГИ", h2),
                  table(["Вид", "Заб.", "Уч.", "Стартовый", "Старт", "Финиш", "Время бега", "Пауза",
                         "Результаты", "Офиц."],
                        [[Paragraph(x["name"], p), x["heat"], x["participants"] or "", hm(x["startlist"]), hm(x["start"]),
                          hm(x["stop"]), race_time(x["race"]) + (f" (+{x['restarts']} рестарт)" if x["restarts"] else ""),
                          dur(x["gap"]), hm(x["results"]), hm(x["official"])] for x in s["races"]],
                        [66, 10, 10, 22, 22, 22, 32, 18, 22, 22])]
    if s["fields"]:
        story += [Paragraph("ТЕХНИЧЕСКИЕ ВИДЫ", h2),
                  table(["Вид", "Сектор", "Вызван", "1-я попытка", "Последняя", "Длительность", "Участн.", "Попыток"],
                        [[Paragraph(f["name"], p), f["source"], hm(f["open"]), hm(f["first"]), hm(f["last"]),
                          dur(f["dur"]), f["athletes"], f["attempts"]] for f in s["fields"]],
                        [80, 30, 22, 24, 24, 30, 20, 18])]
    if s["timeline"]:
        story += [Paragraph("ХРОНОЛОГИЯ", h2),
                  table(["Время", "Узел", "Событие"],
                        [[time.strftime("%d.%m %H:%M:%S", time.localtime(e["ts"])), e["source"], Paragraph(e["text"], p)]
                         for e in s["timeline"]], [30, 30, 200])]
    story += [Spacer(1, 8), Paragraph(f"LIMIT Арена · сформировано {time.strftime('%d.%m.%Y %H:%M')}", small)]
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    SimpleDocTemplate(str(path), pagesize=landscape(A4), leftMargin=14 * mm, rightMargin=14 * mm,
                      topMargin=12 * mm, bottomMargin=12 * mm, title="Отчёт о соревновании",
                      author="LIMIT Арена").build(story)
    return path
