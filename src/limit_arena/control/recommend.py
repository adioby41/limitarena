"""Рекомендации оператору: что сейчас уместно показать на табло.

Контроллер сам читает данные Сборщиков и замечает моменты:
  сектор, длина/метания — закончился круг попыток (все, кто прыгает в этом круге, сделали K-ю попытку);
  сектор, высота/шест  — закончилась высота (кто-то уже прыгает следующую);
  фотофиниш            — пришли результаты забега; прошли все забеги круга (общая таблица, состав финала).
Каждая рекомендация несёт готовый пункт программы экрана (program.py) — «Показать», «В очередь» или скрыть.
Чистая функция: scan(url, имя, модель, уже_было) -> новые рекомендации.
"""
from __future__ import annotations

from ..screen.model import ScreenModel, _float, event_title

ROUND_RU = {"1": "забеги", "2": "полуфиналы", "3": "финал"}


def _ord(k: int) -> str:
    return f"{k}-я"


def scan(url: str, name: str, m: ScreenModel, seen: set) -> list[dict]:
    out: list[dict] = []

    def rec(key: str, text: str, item: dict, actions=("show", "queue"), group: str = ""):
        """group — рекомендации одного вида: новая (больше попыток, выше высота) заменяет прежнюю."""
        if key in seen:
            return
        seen.add(key)
        out.append({"id": f"{name}|{key}", "text": text, "source": name, "group": f"{name}|{group or key}",
                    "item": {**item, "src": url, "title": item.get("title") or text}, "actions": list(actions)})

    d = m.data or {}
    if m.kind == "field":
        for e in d.get("events", []):
            ev, rnd = str(e["event_no"]), str(e["round"])
            title = event_title(e.get("name", ""))
            base = {"what": "field", "event_no": ev, "round": rnd}
            if e.get("subtype") == "jump_v":
                rows = [v for v in d.get("vertical", []) if str(v["event_no"]) == ev and str(v["round"]) == rnd]
                hts = sorted({v["height"] for v in rows}, key=lambda x: _float(x) or 0)
                for h in hts[:-1]:                             # есть следующая высота — эта закончена
                    rec(f"{ev}|{rnd}|h{h}", f"{title}: закончилась высота {h}",
                        {**base, "title": f"{title} · после высоты {h}"}, group=f"{ev}|{rnd}|field")
                # все выбыли — вид окончен. Выбыл = три неудачи подряд по всем высотам
                # (пропуск «-» не сбрасывает: «XX-» на 1.55 и «X» на 1.60 — выбыл)
                seqs: dict = {}
                for v in sorted(rows, key=lambda v: _float(v["height"]) or 0):
                    seqs[v["bib"]] = seqs.get(v["bib"], "") + (v["marks"] or "").upper().replace("-", "")
                if seqs and all(x.endswith("XXX") or x.endswith("R") for x in seqs.values()):
                    if hts:
                        rec(f"{ev}|{rnd}|h{hts[-1]}", f"{title}: закончилась высота {hts[-1]}",
                            {**base, "title": f"{title} · после высоты {hts[-1]}"}, group=f"{ev}|{rnd}|field")
                    rec(f"{ev}|{rnd}|end", f"{title}: вид окончен — итоги", {**base, "title": f"{title} · итоги"},
                        group=f"{ev}|{rnd}|field")
            else:
                att = [a for a in d.get("attempts", []) if str(a["event_no"]) == ev and str(a["round"]) == rnd]
                started = {str(a["bib"]) for a in att if int(a["attempt"]) == 1}
                n = len(started)
                if not n:
                    continue
                for k in range(1, 7):
                    need = n if k <= 3 else min(8, n)
                    have = {str(a["bib"]) for a in att if int(a["attempt"]) == k}
                    if len(have) >= need:
                        txt = f"{title}: закончилась {_ord(k)} попытка" if k < 6 else f"{title}: вид окончен — итоги"
                        if k == 3 and n > 8:
                            txt = f"{title}: закончилась 3-я попытка — восьмёрка в финал"
                        rec(f"{ev}|{rnd}|a{k}", txt, {**base, "title": f"{title} · после {k} попыт{'ки' if k == 1 else 'ок'}"},
                            group=f"{ev}|{rnd}|field")
    elif m.kind == "finish":
        rounds: dict = {}
        for h in d.get("heats", []):
            k = (str(h["event_no"]), str(h["round"]))
            r = rounds.setdefault(k, {"start": set(), "results": set(), "name": h["name"]})
            r[h["kind"] if h["kind"] in ("start", "results") else "start"].add(str(h["heat"]))
            if h["kind"] == "results" and h.get("official"):
                title = event_title(h["name"])
                rec(f"{k[0]}|{k[1]}|{h['heat']}", f"{title}: результаты, забег {h['heat']}",
                    {"what": "heat", "event_no": k[0], "round": k[1], "heat": str(h["heat"]),
                     "title": f"{title} · забег {h['heat']}"})
        for (ev, rnd), r in rounds.items():
            if ev in ("0", "000"):
                continue
            title = event_title(r["name"])
            heats = r["start"] | r["results"]
            if len(heats) > 1 and heats <= r["results"]:
                rec(f"{ev}|{rnd}|all", f"{title}: прошли все забеги ({len(heats)}) — общая таблица",
                    {"what": "summary", "event_no": ev, "round": rnd, "title": f"{title} · общая таблица"})
                if rnd != "3":
                    rec(f"{ev}|{rnd}|final", f"{title}: можно показать состав финала",
                        {"what": "final", "event_no": ev, "round": rnd, "q": 2, "qt": 2,
                         "title": f"{title} · состав финала"}, actions=("show", "queue", "final"))
    return out
