"""Расписание вывода экрана (ТЗ п. 6.9): в заданное время экран сам показывает логотип, текст,
картинку или видео, или возвращается в live. Работает и без Контроллера — расписание хранится
на ноутбуке экрана. Правила (п. 6.10): во время забега / попытки событие ждёт конца;
экран, включённый позже времени события, сразу применяет последнее прошедшее событие дня.

Пункт: {"at": "ЧЧ:ММ", "widget": "live|logo|blank|text|media|winner|top3", "text": "...", "name": "файл"}
или {"at": "ЧЧ:ММ", "widget": "item", "item": {пункт программы: таблица, слайдер…}} — показать на item.sec.
"""
from __future__ import annotations

import datetime as dt
import re

WIDGETS = ("live", "logo", "blank", "text", "media", "winner", "top3", "item")
_HM = re.compile(r"^([01]?\d|2[0-3])[:.]([0-5]\d)$")


def clean(items) -> list[dict]:
    """Проверить и упорядочить пункты; кривые отбросить."""
    out = []
    for it in items or []:
        if not isinstance(it, dict):
            continue
        m = _HM.match(str(it.get("at", "")).strip())
        w = str(it.get("widget", ""))
        if not m or w not in WIDGETS:
            continue
        row = {"at": f"{int(m.group(1)):02d}:{m.group(2)}", "widget": w,
               "text": str(it.get("text", ""))[:200], "name": str(it.get("name", ""))[:200]}
        if w == "item":
            from .program import clean_item
            row["item"] = clean_item(it.get("item"))
            if not row["item"]:
                continue
        out.append(row)
    return sorted(out, key=lambda i: i["at"])


def due(items: list[dict], now: dt.datetime, done: str) -> tuple[dict | None, str]:
    """Какой пункт применить сейчас. done — ключ последнего применённого («ГГГГ-ММ-ДД ЧЧ:ММ»).
    Возвращает (пункт или None, его ключ). Берётся последний прошедший сегодня и ещё не применённый."""
    hm = now.strftime("%H:%M")
    passed = [i for i in items if i["at"] <= hm]
    if not passed:
        return None, done
    last = passed[-1]
    key = f"{now:%Y-%m-%d} {last['at']}"
    if key == done:
        return None, done
    return last, key
