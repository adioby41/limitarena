"""Справка о спортсменах для представления: PB, SB, фото (ТЗ п. 6.11).

Папка athletes/ рядом с Контроллером:
  athletes.csv  — номер;фамилия;имя;вид;PB;SB;команда;фото  (заголовок по-русски или по-английски, ; или ,)
                  «вид» — номер вида в Lynx: у одного спортсмена PB/SB в каждом виде свои (необязательно)
  photos/       — фото: <номер>.jpg (или имя из колонки «фото»)
  athletes.zip  — выгрузка с portal.bfla.eu («Спортсмены для Арены»): распаковывается сама, если новее csv
Поиск спортсмена: по номеру и виду, по номеру, затем по фамилии и имени.
"""
from __future__ import annotations

import csv
import io
import zipfile
from pathlib import Path, PurePosixPath

COLS = {"bib": ("номер", "bib", "№", "нагрудный номер", "id"), "surname": ("фамилия", "surname", "last"),
        "firstname": ("имя", "name", "first", "firstname"), "pb": ("pb", "лр", "личный рекорд"),
        "sb": ("sb", "лрс", "лучший сезона", "лучший в сезоне"), "photo": ("фото", "photo"),
        "event": ("вид", "event", "event_no"), "team": ("команда", "team", "принадлежность")}
PHOTO_EXT = (".jpg", ".jpeg", ".png", ".webp")


def _key(surname: str, firstname: str) -> str:
    return f"{(surname or '').strip().lower()}|{(firstname or '').strip().lower()}".replace("ё", "е")


class Athletes:
    def __init__(self, folder: Path) -> None:
        self.folder = Path(folder)
        self.by_bib: dict[str, dict] = {}
        self.by_event: dict[tuple[str, str], dict] = {}
        self.by_name: dict[str, dict] = {}
        self.records: dict[str, dict] = {}       # рекорд РБ по номеру вида Lynx (records.csv с портала)
        self.stamp = None
        self.load()

    def unpack(self, zf: Path) -> bool:
        """athletes.zip с портала: athletes.csv и photos/ — в папку; пути из архива только внутрь неё."""
        try:
            with zipfile.ZipFile(zf) as z:
                names = z.namelist()
                if "athletes.csv" not in names:
                    return False
                for n in names:
                    p = PurePosixPath(n)
                    if n.endswith("/") or p.is_absolute() or ".." in p.parts:
                        continue
                    if not (n in ("athletes.csv", "records.csv") or (len(p.parts) == 2 and p.parts[0] == "photos")):
                        continue
                    dst = self.folder.joinpath(*p.parts)
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    dst.write_bytes(z.read(n))
            return True
        except (OSError, zipfile.BadZipFile):
            return False

    def _stamp(self):
        out = []
        for n in ("athletes.csv", "athletes.zip"):
            f = self.folder / n
            out.append(f.stat().st_mtime if f.exists() else None)
        return tuple(out)

    def refresh(self) -> None:
        """Файл заменили во время старта — перечитать."""
        if self._stamp() != self.stamp:
            self.load()

    def load(self) -> int:
        self.by_bib, self.by_event, self.by_name = {}, {}, {}
        f = self.folder / "athletes.csv"
        zf = self.folder / "athletes.zip"
        if zf.exists() and (not f.exists() or zf.stat().st_mtime > f.stat().st_mtime):
            self.unpack(zf)
        self.stamp = self._stamp()
        self.records = self._records()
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
                self.by_bib.setdefault(a["bib"], a)
                if a["event"]:
                    self.by_event[(a["bib"], a["event"])] = a
            if a["surname"]:
                self.by_name[_key(a["surname"], a["firstname"])] = a
        return len(rows) - 1

    def _records(self) -> dict[str, dict]:
        """records.csv: вид;рекорд;кто;подпись — для линейки в секторе."""
        f = self.folder / "records.csv"
        if not f.exists():
            return {}
        try:
            text = f.read_bytes().decode("utf-8-sig")
        except (OSError, UnicodeDecodeError):
            return {}
        rows = list(csv.reader(io.StringIO(text), delimiter=";"))
        out = {}
        for r in rows[1:]:
            if len(r) >= 2 and r[0].strip() and r[1].strip():
                out[r[0].strip()] = {"mark": r[1].strip(), "who": (r[2] if len(r) > 2 else "").strip(),
                                     "label": (r[3] if len(r) > 3 else "").strip() or "Рекорд РБ"}
        return out

    def summary(self) -> str:
        if not self.by_bib and not self.by_name and not self.records:
            return f"Справка пустая. Папка: {self.folder}"
        n = len(self.by_bib) or len(self.by_name)
        pics = sum(1 for p in (self.folder / "photos").glob("*") if p.suffix.lower() in PHOTO_EXT) \
            if (self.folder / "photos").is_dir() else 0
        events = len({e for _, e in self.by_event})
        return (f"Спортсменов: {n}" + (f", видов: {events}" if events else "") + f", фото: {pics}"
                + (f", рекордов РБ: {len(self.records)}" if self.records else "") + "."
                f"\nПапка: {self.folder}")

    def import_file(self, src: Path) -> str:
        import shutil
        src = Path(src)
        if src.suffix.lower() == ".zip":
            if not zipfile.is_zipfile(src):
                return "Это не архив."
            dst = self.folder / "athletes.zip"
            if src.resolve() != dst.resolve():
                shutil.copyfile(src, dst)
            if not self.unpack(dst):
                return "В архиве нет athletes.csv."
        elif src.suffix.lower() == ".csv":
            dst = self.folder / "athletes.csv"
            if src.resolve() != dst.resolve():
                shutil.copyfile(src, dst)
            z = self.folder / "athletes.zip"
            if z.exists():
                z.unlink()                         # иначе старый архив снова перекроет таблицу
        else:
            return "Нужен .zip с портала или .csv."
        self.load()
        return "Загружено. " + self.summary()

    def find(self, bib: str, surname: str = "", firstname: str = "", event=None) -> dict:
        bib = str(bib or "")
        if event not in (None, "") and (bib, str(event)) in self.by_event:
            return self.by_event[(bib, str(event))]
        if event not in (None, "") and self.by_event:
            # в справке по видам: другой вид этого спортсмена — фото и имя да, PB/SB нет
            a = self.by_bib.get(bib) or self.by_name.get(_key(surname, firstname))
            return {**a, "pb": "", "sb": ""} if a else {}
        return self.by_bib.get(bib) or self.by_name.get(_key(surname, firstname)) or {}

    def photo(self, a: dict, bib: str) -> Path | None:
        d = self.folder / "photos"
        names = [a.get("photo")] if a.get("photo") else []
        names += [f"{bib}{e}" for e in PHOTO_EXT]
        for n in names:
            if n and (d / n).is_file():
                return d / n
        return None
