"""Локальная мини-база Сборщика (ТЗ, п. 5.2–5.3).

Один файл SQLite на день: data/ГГГГ-ММ-ДД.sqlite рядом с программой.
Запись атомарная (одна транзакция на страницу Lynx), исправление попытки
перезаписывает строку по ключу.
"""
from __future__ import annotations

import datetime as dt
import json
import shutil
import sqlite3
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
  event_no TEXT, round TEXT, flight TEXT,
  name TEXT, subtype TEXT, subtype_manual INTEGER DEFAULT 0,
  official INTEGER DEFAULT 0, max_attempts INTEGER,
  updated REAL,
  PRIMARY KEY (event_no, round, flight)
);
CREATE TABLE IF NOT EXISTS athletes (
  event_no TEXT, round TEXT, bib TEXT,
  flight TEXT, name TEXT, team TEXT, place TEXT, best TEXT,
  updated REAL,
  PRIMARY KEY (event_no, round, bib)
);
CREATE TABLE IF NOT EXISTS heats (
  event_no TEXT, round TEXT, heat TEXT, kind TEXT,
  name TEXT, wind TEXT, official INTEGER DEFAULT 0, start_type TEXT,
  lines TEXT, updated REAL,
  PRIMARY KEY (event_no, round, heat, kind)
);
CREATE TABLE IF NOT EXISTS vertical (
  event_no TEXT, round TEXT, bib TEXT, seq INTEGER,
  height TEXT, marks TEXT, official INTEGER DEFAULT 0, updated REAL,
  PRIMARY KEY (event_no, round, bib, seq)
);
CREATE TABLE IF NOT EXISTS attempts (
  event_no TEXT, round TEXT, bib TEXT, attempt INTEGER,
  mark TEXT, wind TEXT, official INTEGER DEFAULT 0, updated REAL,
  PRIMARY KEY (event_no, round, bib, attempt)
);
CREATE TABLE IF NOT EXISTS journal (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts REAL, kind TEXT, key TEXT, text TEXT, data TEXT
);
"""


def day_file(data_dir: Path, day: dt.date | None = None) -> Path:
    day = day or dt.date.today()
    return data_dir / f"{day:%Y-%m-%d}.sqlite"


class Store:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.db = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.executescript(SCHEMA)

    def close(self) -> None:
        self.db.close()

    # ---------- журнал соревнования (journal.py) ----------
    def add_journal(self, ts: float, kind: str, key: str, text: str, data: dict | None = None) -> None:
        self.db.execute("INSERT INTO journal(ts, kind, key, text, data) VALUES (?,?,?,?,?)",
                        (ts, kind, key, text, json.dumps(data or {}, ensure_ascii=False)))

    def journal(self) -> list[dict]:
        out = []
        for r in self.db.execute("SELECT ts, kind, key, text, data FROM journal ORDER BY id"):
            d = dict(r)
            d["data"] = json.loads(d["data"] or "{}")
            out.append(d)
        return out

    # ---------- запись ----------
    def transaction(self):
        return _Tx(self.db)

    def upsert_event(self, key, name: str, subtype: str | None, official: bool) -> None:
        now = time.time()
        self.db.execute(
            """INSERT INTO events(event_no, round, flight, name, subtype, official, updated)
               VALUES(?,?,?,?,?,?,?)
               ON CONFLICT(event_no, round, flight) DO UPDATE SET
                 name=excluded.name, official=excluded.official, updated=excluded.updated,
                 subtype=CASE WHEN events.subtype_manual=1 OR excluded.subtype IS NULL
                              THEN events.subtype ELSE excluded.subtype END""",
            (*key, name, subtype, int(official), now))

    def set_subtype(self, key, subtype: str, manual: bool = True) -> None:
        self.db.execute(
            "UPDATE events SET subtype=?, subtype_manual=? WHERE event_no=? AND round=? AND flight=?",
            (subtype, int(manual), *key))

    def get_event(self, key) -> sqlite3.Row | None:
        return self.db.execute(
            "SELECT * FROM events WHERE event_no=? AND round=? AND flight=?", key).fetchone()

    def upsert_athlete(self, event_no, round_, bib, flight, name, team, place=None, best=None) -> None:
        self.db.execute(
            """INSERT INTO athletes(event_no, round, bib, flight, name, team, place, best, updated)
               VALUES(?,?,?,?,?,?,?,?,?)
               ON CONFLICT(event_no, round, bib) DO UPDATE SET
                 flight=excluded.flight,
                 name=COALESCE(NULLIF(excluded.name,''), athletes.name),
                 team=COALESCE(NULLIF(excluded.team,''), athletes.team),
                 place=COALESCE(excluded.place, athletes.place),
                 best=COALESCE(excluded.best, athletes.best),
                 updated=excluded.updated""",
            (event_no, round_, bib, flight, name, team, place, best, time.time()))

    def upsert_attempt(self, event_no, round_, bib, attempt: int, mark: str, wind: str,
                       official: bool) -> None:
        self.db.execute(
            """INSERT INTO attempts(event_no, round, bib, attempt, mark, wind, official, updated)
               VALUES(?,?,?,?,?,?,?,?)
               ON CONFLICT(event_no, round, bib, attempt) DO UPDATE SET
                 mark=excluded.mark,
                 wind=CASE WHEN excluded.wind='' AND excluded.mark=attempts.mark
                           THEN attempts.wind ELSE excluded.wind END,
                 official=excluded.official, updated=excluded.updated""",
            (event_no, round_, bib, attempt, mark, wind, int(official), time.time()))

    def upsert_heat(self, key, kind: str, name: str, wind: str, official: bool,
                    start_type: str, lines_json: str) -> None:
        """Последний кадр забега целиком (ТЗ, п. 5.2): каждый кадр FinishLynx
        содержит весь забег, поэтому запись просто заменяется."""
        self.db.execute(
            """INSERT INTO heats(event_no, round, heat, kind, name, wind, official, start_type, lines, updated)
               VALUES(?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(event_no, round, heat, kind) DO UPDATE SET
                 name=excluded.name, wind=excluded.wind, official=excluded.official,
                 start_type=excluded.start_type, lines=excluded.lines, updated=excluded.updated""",
            (*key, kind, name, wind, int(official), start_type, lines_json, time.time()))

    def clear_heat(self, key) -> int:
        """Убрать результаты забега (тестовый запуск в FinishLynx, которого там уже нет). Стартовый остаётся."""
        return self.db.execute("DELETE FROM heats WHERE event_no=? AND round=? AND heat=? AND kind='results'",
                               tuple(str(k) for k in key)).rowcount

    def upsert_vertical(self, event_no, round_, bib, height: str, marks: str,
                        official: bool) -> int:
        """Высота/шест: одна строка на высоту в серии спортсмена (ТЗ, п. 5.2).
        Возвращает порядковый номер высоты в серии.

          * та же высота, что последняя, — обновление отметок (1.00 X -> 1.00 XXO);
          * старая высота с теми же или более ранними отметками — повтор
            (переподключение, второй канал, повторный вывод таблицы);
          * старая высота с другими отметками, пока спортсмен не выбыл, —
            исправление этой высоты;
          * иначе — новая строка: подъём планки или перепрыжка после XXX.
        Перепрыжка на той же высоте пока не различается — нужна реальная запись.
        """
        rows = self.db.execute(
            "SELECT seq, height, marks FROM vertical WHERE event_no=? AND round=? AND bib=? "
            "ORDER BY seq", (event_no, round_, bib)).fetchall()
        last = rows[-1] if rows else None
        if last is None:
            seq = 1
        elif last["height"] == height:
            if last["marks"].startswith(marks) and last["marks"] != marks:
                return last["seq"]                  # запоздавший промежуточный кадр
            seq = last["seq"]
        else:
            older = [r for r in rows if r["height"] == height]
            # тот же или более ранний момент той же высоты ("X" при записанном "XXO")
            same = [r for r in older if r["marks"].startswith(marks)]
            out = last["marks"].endswith("XXX")
            if same:
                return same[-1]["seq"]
            seq = older[-1]["seq"] if older and not out else last["seq"] + 1
        self.db.execute(
            """INSERT INTO vertical(event_no, round, bib, seq, height, marks, official, updated)
               VALUES(?,?,?,?,?,?,?,?)
               ON CONFLICT(event_no, round, bib, seq) DO UPDATE SET
                 height=excluded.height, marks=excluded.marks,
                 official=excluded.official, updated=excluded.updated""",
            (event_no, round_, bib, seq, height, marks, int(official), time.time()))
        return seq

    # ---------- чтение ----------
    def snapshot(self) -> dict:
        ev = [dict(r) for r in self.db.execute("SELECT * FROM events ORDER BY event_no, round, flight")]
        ath = [dict(r) for r in self.db.execute("SELECT * FROM athletes")]
        att = [dict(r) for r in self.db.execute(
            "SELECT * FROM attempts ORDER BY event_no, round, bib, attempt")]
        vert = [dict(r) for r in self.db.execute(
            "SELECT * FROM vertical ORDER BY event_no, round, bib, seq")]
        heats = []
        for r in self.db.execute("SELECT * FROM heats ORDER BY event_no, round, heat, kind"):
            d = dict(r)
            d["lines"] = json.loads(d["lines"] or "[]")
            heats.append(d)
        return {"events": ev, "athletes": ath, "attempts": att, "vertical": vert, "heats": heats}

    def counts(self) -> dict:
        q = lambda t: self.db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        return {"events": q("events"), "athletes": q("athletes"), "attempts": q("attempts"),
                "vertical": q("vertical"), "heats": q("heats")}


class _Tx:
    def __init__(self, db: sqlite3.Connection) -> None:
        self.db = db

    def __enter__(self):
        self.db.execute("BEGIN")
        return self

    def __exit__(self, exc_type, *_):
        self.db.execute("ROLLBACK" if exc_type else "COMMIT")
        return False


# ---------- обслуживание (ТЗ, п. 5.3) ----------
def cleanup_old(dirs: list[Path], keep_days: int | None, today: dt.date | None = None) -> list[Path]:
    """Удалить файлы старше keep_days (по дате в имени ГГГГ-ММ-ДД, иначе по mtime).
    keep_days=None — «Никогда». Текущий день не трогается."""
    if keep_days is None:
        return []
    today = today or dt.date.today()
    limit = today - dt.timedelta(days=keep_days)
    removed = []
    for d in dirs:
        if not d.exists():
            continue
        for f in d.iterdir():
            if not f.is_file():
                continue
            try:
                day = dt.date.fromisoformat(f.name[:10])
            except ValueError:
                day = dt.date.fromtimestamp(f.stat().st_mtime)
            if day < limit:
                f.unlink(missing_ok=True)
                removed.append(f)
    return removed


def reset(store: Store, archive: bool = True) -> tuple[Store, Path | None]:
    """«Обнулить базу»: по умолчанию перенос в data/archive/, затем пустая база."""
    path = store.path
    store.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")   # всё из журнала — в файл
    store.close()
    for suffix in ("-wal", "-shm"):
        Path(str(path) + suffix).unlink(missing_ok=True)
    saved = None
    if archive and path.exists():
        arch = path.parent / "archive"
        arch.mkdir(exist_ok=True)
        stamp = f"{dt.datetime.now():%H%M%S}"
        saved = arch / f"{path.stem}_{stamp}.sqlite"
        n = 1
        while saved.exists():                               # архив никогда не перезаписывается
            saved = arch / f"{path.stem}_{stamp}_{n}.sqlite"
            n += 1
        shutil.move(str(path), saved)
    else:
        path.unlink(missing_ok=True)
    new = Store(path)
    new.db.execute("VACUUM")
    return new, saved


def restore(store: Store, archived: Path) -> Store:
    """«Восстановить из архива»: текущая база уходит в архив, выбранная становится рабочей."""
    store, _ = reset(store, archive=True)
    path = store.path
    store.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    store.close()
    for suffix in ("", "-wal", "-shm"):
        Path(str(path) + suffix).unlink(missing_ok=True)
    shutil.copy2(archived, path)
    return Store(path)
