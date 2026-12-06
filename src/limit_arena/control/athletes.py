"""Справка о спортсменах для представления: PB, SB, фото (ТЗ п. 6.11).

Папка athletes/ рядом с Контроллером:
  athletes.csv  — номер;фамилия;имя;PB;SB;фото  (заголовок по-русски или по-английски, разделитель ; или ,)
                  файл один на всех; в планах — выгрузка с portal.bfla.eu
  photos/       — фото: <номер>.jpg (или имя из колонки «фото»)
Поиск спортсмена: по нагрудному номеру, затем по фамилии и имени.
"""
from __future__ import annotations

import csv
import io
from pathlib import Path

COLS = {"bib": ("номер", "bib", "№", "нагрудный номер", "id"), "surname": ("фамилия", "surname", "last"),
        "firstname": ("имя", "name", "first", "firstname"), "pb": ("pb", "лр", "личный рекорд"),
        "sb": ("sb", "лрс", "лучший сезона", "лучший в сезоне"), "photo": ("фото", "photo")}
PHOTO_EXT = (".jpg", ".jpeg", ".png", ".webp")


def _key(surname: str, firstname: str) -> str:
    return f"{(surname or '').strip().lower()}|{(firstname or '').strip().lower()}".replace("ё", "е")


class Athletes:
    def __init__(self, folder: Path) -> None:
        self.folder = Path(folder)
        self.by_bib: dict[str, dict] = {}
        self.by_name: dict[str, dict] = {}
        self.load()

    def load(self) -> int:
        self.by_bib, self.by_name = {}, {}
        f = self.folder / "athletes.csv"
        if not f.exists():
            return 0
        raw = f.read_bytes()
        text = None
        for enc in ("utf-8-sig", "cp1251"):
            try:
                text = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        if text is None:
            return 0
        dialect = csv.Sniffer().sniff(text.splitlines()[0] if text else ";", delimiters=";,\t")
        rows = list(csv.reader(io.StringIO(text), dialect))
        if not rows:
            return 0
        head = [h.strip().lower() for h in rows[0]]
        idx = {k: next((i for i, h in enumerate(head) if h in names), None) for k, names in COLS.items()}
        for r in rows[1:]:
            get = lambda k: (r[idx[k]].strip() if idx[k] is not None and idx[k] < len(r) else "")
            a = {k: get(k) for k in COLS}
            if a["bib"]:
                self.by_bib[a["bib"]] = a
            if a["surname"]:
                self.by_name[_key(a["surname"], a["firstname"])] = a
        return len(rows) - 1

    def find(self, bib: str, surname: str = "", firstname: str = "") -> dict:
        return self.by_bib.get(str(bib or "")) or self.by_name.get(_key(surname, firstname)) or {}

    def photo(self, a: dict, bib: str) -> Path | None:
        d = self.folder / "photos"
        names = [a.get("photo")] if a.get("photo") else []
        names += [f"{bib}{e}" for e in PHOTO_EXT]
        for n in names:
            if n and (d / n).is_file():
                return d / n
        return None
