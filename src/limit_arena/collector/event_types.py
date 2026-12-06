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
_VERTICAL_MARK = re.compile(r"^[OXox\-–]+$")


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
    if any(_VERTICAL_MARK.match(m.replace(" ", "")) for m in marks if m):
        return "jump_v"
    if any(w.strip() for w in winds):
        return "jump_h"
    return "throw"
