"""Определение подтипа вида (ТЗ, п. 5.1): run / jump_h / jump_v / throw."""
from __future__ import annotations

import json
import re
from pathlib import Path

DEFAULT_WORDS: dict[str, list[str]] = {
    "jump_v": ["высот", "шест", "high jump", "pole vault", "hj", "pv"],
    "jump_h": ["длин", "тройн", "long jump", "triple jump", "lj", "tj"],
    "throw": ["ядр", "диск", "копь", "копь", "молот", "мяч", "граната",
              "shot", "discus", "javelin", "hammer", "throw"],
}
_ORDER = ("jump_v", "jump_h", "throw")   # «прыжок с шестом» раньше общих слов
_VERTICAL_MARK = re.compile(r"^\s*(\d+[.,]\d+)\s+([OXoxХх\-–]+)\s*$")
NO_WIND = {"NW", "N/W", "-", "—"}


def parse_vertical(mark: str) -> tuple[str | None, str]:
    """'1.00 XXO' -> ('1.00', 'XXO'); '1.05 ---' -> ('1.05', '---'); '1.00' -> ('1.00', '')
    (вызов на высоту). Формат сверен с записью FieldLynx 06.12.2026."""
    m = re.match(r"^\s*(\d+[.,]\d+)\s*([OXoxХх\-–]*)\s*$", mark or "")
    if not m:
        return None, (mark or "").strip()
    marks = m.group(2).upper().replace("Х", "X").replace("–", "-")
    return m.group(1).replace(",", "."), marks


def clean_wind(wind: str) -> str:
    """'NW' — ветер ещё не введён: для экранов это пусто."""
    w = (wind or "").strip()
    return "" if w.upper() in NO_WIND else w


def load_words(path: Path | None) -> dict[str, list[str]]:
    words = {k: list(v) for k, v in DEFAULT_WORDS.items()}
    if path and path.exists():
        extra = json.loads(path.read_text(encoding="utf-8"))
        for k, v in extra.items():
            words.setdefault(k, []).extend(x.lower() for x in v)
    return words


def by_name(name: str, words: dict[str, list[str]]) -> str | None:
    low = f" {name.lower()} "
    for kind in _ORDER:
        for w in words.get(kind, []):
            if len(w) <= 2:
                if re.search(rf"\b{re.escape(w)}\b", low):
                    return kind
            elif w in low:
                return kind
    return None


def by_marks(marks: list[str], winds: list[str]) -> str:
    if any(_VERTICAL_MARK.match(m) for m in marks if m):
        return "jump_v"
    if any(clean_wind(w) for w in winds):
        return "jump_h"
    return "throw"
