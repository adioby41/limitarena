"""Снимки на портал БФЛА: фотофиниш (FinishLynx) и кадры попыток (VeriLynx).

ТЗ «Сборщик LIMIT — снимки фотофиниша и заступов на портал» (14.12.2026) с поправками:
  * старые снимки — это файлы, которые лежали в папке при первом проходе (а не по времени файла);
  * Сборщик сектора берёт только кадры своих видов (вид он видит в потоке FieldLynx) — два сектора
    в одной папке не отправят чужое;
  * уходят все попытки, не только заступы; на снимок наносится карточка (photo_card);
  * повторы — до конца дня появления файла (не меньше 3 ч).

Папка опрашивается раз в 2 с (iterdir + stat). Учёт — data/portal_images.db. Файлы Lynx не трогаем.
"""
from __future__ import annotations

import asyncio
import datetime as dt
import json
import logging
import re
import sqlite3
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Callable

log = logging.getLogger("collector")

EXTS = {".jpg", ".jpeg", ".png"}
MAX_BYTES = 15 * 1024 * 1024
POLL_SEC = 2.0
RETRY = [10, 20, 30, 60, 120]
RETRY_LONG = 300
MIN_KEEP_SEC = 3 * 3600
DATA_WAIT_SEC = 20.0               # ждать результаты забега / отметку попытки для подписи
ATTEMPT_BASE = 1                    # VeriLynx считает попытки с 1 (0 в имени — значит с 0)
DEFAULT_DIR = Path("C:/Lynx")

_CODE = re.compile(r"(\d{1,4})-(\d{1,2})-(\d{1,3})")
_TAIL = re.compile(r"^\D+(\d+)\D+(\d+)\D*$")


def parse_name(name: str) -> tuple[str, tuple] | None:
    """001-1-01.jpg -> ("finish", (1,1,1)); 015-1-01_121_2.jpg -> ("field", (15,1,1,"121",2))."""
    p = Path(name)
    if p.suffix.lower() not in EXTS:
        return None
    m = _CODE.search(p.stem)
    if not m or re.search(r"\d", p.stem[:m.start()]):
        return None
    code = tuple(int(x) for x in m.groups())
    rest = p.stem[m.end():]
    if not re.search(r"\d", rest):
        return "finish", code
    t = _TAIL.match(rest)
    if t:
        return "field", (*code, str(int(t.group(1))), int(t.group(2)))
    return None


def image_url(ws_url: str) -> str:
    """wss://хост/ws/lynx-ingest/ -> https://хост/lynx/ingest/image/ (ws:// -> http:// только в тестах)."""
    u = urllib.parse.urlsplit(ws_url)
    scheme = {"wss": "https", "ws": "http"}.get(u.scheme, u.scheme)
    return urllib.parse.urlunsplit((scheme, u.netloc, "/lynx/ingest/image/", "", ""))


def dir_file(home: Path, kind: str, sector: int | None) -> Path:
    return home / (f"images_field_{sector}.dir" if kind == "field" else "images_finish.dir")


def resolve_folder(home: Path, kind: str, sector: int | None, arg: str | None = None) -> Path | None:
    """--images ПАПКА запоминается в images_*.dir; «-» выключает. Без настройки — data/lynx_images."""
    f = dir_file(home, kind, sector)
    if arg is not None:
        f.write_text(arg.strip() + "\n", encoding="utf-8")
    try:
        v = f.read_text(encoding="utf-8").strip()
    except OSError:
        v = ""
    if v == "-":
        return None
    if v:
        return Path(v)
    # Lynx кладёт снимок в свой «Выходной каталог» (File -> Опции -> База данных), по умолчанию C:\\Lynx
    if DEFAULT_DIR.is_dir():
        return DEFAULT_DIR
    d = home / "data" / "lynx_images"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _day_end(ts: float) -> float:
    d = dt.datetime.fromtimestamp(ts).date() + dt.timedelta(days=1)
    return dt.datetime.combine(d, dt.time()).timestamp()


SCHEMA = """
CREATE TABLE IF NOT EXISTS folders (folder TEXT PRIMARY KEY, started REAL);
CREATE TABLE IF NOT EXISTS files (
  path TEXT PRIMARY KEY, name TEXT, size INTEGER, mtime REAL, status TEXT,
  tries INTEGER DEFAULT 0, next_at REAL DEFAULT 0, first_seen REAL, deadline REAL,
  stable_at REAL DEFAULT 0, note TEXT DEFAULT '', done_at REAL DEFAULT 0
);
"""
# status: old — лежал до начала слежения; new — увиден, ждём, что дописан; queued — в очереди;
# attached / skipped — готово; rejected — портал не принял; expired — не дождался


class ImageSender:
    def __init__(self, home: Path, kind: str, folder: Path, get_key: Callable[[], str], url: str,
                 lookup: Callable[[str, tuple], dict | None] | None = None,
                 known_events: Callable[[], set] | None = None,
                 post: Callable[..., tuple[int, dict]] | None = None, render: bool = True) -> None:
        self.home, self.kind, self.folder = home, kind, Path(folder)
        self.get_key, self.url = get_key, image_url(url)
        self.lookup = lookup or (lambda k, c: None)
        self.known_events = known_events
        self.post = post or self._post
        self.render = render
        (home / "data").mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(home / "data" / "portal_images.db"), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self.last = ""
        self._busy = False
        self.bad_key = ""                        # портал ответил bad_key на этот ключ — ждём новый
        self.dir_file: Path | None = None        # images_*.dir — куда запомнить папку, выбранную в окне
        self.cached = self.status()               # окно и объявление читают это (база — только в потоке Сборщика)

    # ---------- папка ----------
    def set_folder(self, folder: str) -> None:
        """Папка выбрана в окне Сборщика: запомнить и сразу следить за ней (старые файлы в ней не уйдут)."""
        self.folder = Path(folder)
        if self.dir_file is not None:
            self.dir_file.write_text(str(folder).strip() + "\n", encoding="utf-8")
        log.info("снимки: папка снимков теперь %s", self.folder)
    def _mine(self, name: str) -> tuple[str, tuple] | None:
        r = parse_name(name)
        return r if r and r[0] == self.kind else None

    def scan(self, now: float | None = None) -> None:
        now = now or time.time()
        try:
            entries = [p for p in self.folder.iterdir() if p.suffix.lower() in EXTS]
        except OSError:
            return
        key = str(self.folder.resolve()).lower()
        first = self.db.execute("SELECT started FROM folders WHERE folder=?", (key,)).fetchone() is None
        with self.db:
            if first:
                self.db.execute("INSERT INTO folders VALUES(?,?)", (key, now))
                for p in entries:
                    try:
                        st = p.stat()
                    except OSError:
                        continue
                    self.db.execute("INSERT OR IGNORE INTO files(path,name,size,mtime,status,first_seen) "
                                    "VALUES(?,?,?,?,'old',?)", (str(p), p.name, st.st_size, st.st_mtime, now))
                log.info("снимки: слежу за папкой %s (старых файлов %d — не отправляются)", self.folder, len(entries))
                return
            for p in entries:
                if not self._mine(p.name):
                    continue
                try:
                    st = p.stat()
                except OSError:
                    continue
                row = self.db.execute("SELECT * FROM files WHERE path=?", (str(p),)).fetchone()
                if row is None or (row["size"], row["mtime"]) != (st.st_size, st.st_mtime) and row["status"] != "new":
                    # новый файл или Lynx переписал снимок после правки — уйдёт заново
                    self.db.execute(
                        "INSERT INTO files(path,name,size,mtime,status,first_seen,deadline,tries,next_at,note) "
                        "VALUES(?,?,?,?,'new',?,?,0,0,'') ON CONFLICT(path) DO UPDATE SET size=excluded.size, "
                        "mtime=excluded.mtime, status='new', first_seen=excluded.first_seen, deadline=excluded.deadline, "
                        "tries=0, next_at=0, note='', stable_at=0",
                        (str(p), p.name, st.st_size, st.st_mtime, now, max(now + MIN_KEEP_SEC, _day_end(now))))
                elif row["status"] == "new":
                    if (row["size"], row["mtime"]) == (st.st_size, st.st_mtime):
                        if 0 < st.st_size <= MAX_BYTES:
                            self.db.execute("UPDATE files SET status='queued', stable_at=? WHERE path=?", (now, str(p)))
                        else:
                            self.db.execute("UPDATE files SET status='rejected', note=?, done_at=? WHERE path=?",
                                            ("пустой" if not st.st_size else "больше 15 МБ", now, str(p)))
                            log.warning("снимки: %s не отправлен — %s", p.name, "пустой файл" if not st.st_size else "больше 15 МБ")
                    else:
                        self.db.execute("UPDATE files SET size=?, mtime=? WHERE path=?", (st.st_size, st.st_mtime, str(p)))

    # ---------- отправка ----------
    def next_due(self, now: float) -> sqlite3.Row | None:
        rows = self.db.execute("SELECT * FROM files WHERE status='queued' ORDER BY first_seen, name").fetchall()
        known = self.known_events() if (self.known_events and self.kind == "field") else None
        for r in rows:
            if now > (r["deadline"] or 0):
                with self.db:
                    self.db.execute("UPDATE files SET status='expired', done_at=? WHERE path=?", (now, r["path"]))
                log.warning("снимки: %s не дождался приёма порталом%s", r["name"], f" ({r['note']})" if r["note"] else "")
                continue
            if r["next_at"] > now:
                continue
            if known is not None:
                ev = self._mine(r["name"])[1][0]
                if ev not in known:                       # кадр чужого сектора (или вид ещё не пришёл)
                    continue
            return r
        return None

    def _prepare(self, row: sqlite3.Row, now: float) -> tuple[Path, bool]:
        """Файл для отправки: с подписью (data/photos/имя) или оригинал. False — подождать данные."""
        src = Path(row["path"])
        if not self.render:
            return src, True
        kind, code = self._mine(row["name"])
        info = self.lookup(kind, code)
        if not info and now - (row["stable_at"] or now) < DATA_WAIT_SEC:
            return src, False
        if not info:
            return src, True
        from .photo_card import render
        out = render(src, self.home / "data" / "photos" / (src.stem + ".jpg"), kind, info)
        return (out or src), True

    async def step(self, now: float | None = None) -> bool:
        """Одна отправка (если есть что). True — что-то отправлялось."""
        now = now or time.time()
        if self._busy:
            return False
        key = (self.get_key() or "").strip()
        if not key or key == self.bad_key:
            return False
        row = self.next_due(now)
        if row is None:
            return False
        path, ready = self._prepare(row, now)
        if not ready:
            return False
        self._busy = True
        try:
            loop = asyncio.get_running_loop()
            code, body = await loop.run_in_executor(None, self.post, path, row["name"], key)
        finally:
            self._busy = False
        if (body or {}).get("error") == "bad_key":
            if self.bad_key != key:
                log.warning("снимки: портал не принял ключ (bad_key) — снимки ждут новый ключ")
            self.bad_key = key
            return True
        self._result(row, code, body, now)
        return True

    def _result(self, row: sqlite3.Row, code: int, body: dict, now: float) -> None:
        st = (body or {}).get("status")
        err = (body or {}).get("error") or (f"HTTP {code}" if code else "нет сети")
        with self.db:
            if code == 200 and st in ("attached", "skipped"):
                self.db.execute("UPDATE files SET status=?, done_at=?, note=? WHERE path=?",
                                (st, now, str(body.get("target") or ""), row["path"]))
                self.last = row["name"]
                log.info("снимки: %s %s%s", row["name"], "→" if st == "attached" else "не нужен:",
                         f" {body.get('target')}" if body.get("target") else "")
            elif (body or {}).get("retry") or code in (0, 401, 403, 409, 429) or code >= 500:
                n = row["tries"] + 1
                wait = RETRY[n - 1] if n <= len(RETRY) else RETRY_LONG
                self.db.execute("UPDATE files SET tries=?, next_at=?, note=? WHERE path=?",
                                (n, now + wait, err, row["path"]))
                if err not in ("no_target",) and n in (1, len(RETRY) + 1):
                    log.info("снимки: %s ждёт — %s", row["name"], err)
            else:
                self.db.execute("UPDATE files SET status='rejected', done_at=?, note=? WHERE path=?",
                                (now, err, row["path"]))
                log.warning("снимки: портал не принял %s — %s (код %s)", row["name"], err, code)

    def _post(self, path: Path, name: str, key: str) -> tuple[int, dict]:
        q = urllib.parse.urlencode({"kind": self.kind, "name": name})
        data = Path(path).read_bytes()
        ctype = "image/png" if Path(path).suffix.lower() == ".png" else "image/jpeg"
        req = urllib.request.Request(f"{self.url}?{q}", data=data, method="POST",
                                     headers={"Authorization": f"Bearer {key}", "Content-Type": ctype})
        ctx = ssl.create_default_context() if self.url.startswith("https://") else None
        try:
            with urllib.request.urlopen(req, timeout=60, context=ctx) as r:
                return r.status, _json(r.read())
        except urllib.error.HTTPError as e:
            return e.code, _json(e.read())
        except (urllib.error.URLError, OSError, TimeoutError):
            return 0, {}

    # ---------- состояние ----------
    def status(self, now: float | None = None) -> dict:
        now = now or time.time()
        c = dict(self.db.execute("SELECT status, COUNT(*) FROM files GROUP BY status").fetchall())
        recent = self.db.execute("SELECT COUNT(*) FROM files WHERE status IN ('rejected','expired') AND done_at>?",
                                 (now - 3600,)).fetchone()[0]
        waiting = c.get("new", 0) + c.get("queued", 0)
        level = "red" if recent else ("yellow" if waiting else "green")
        if self.bad_key and self.bad_key == (self.get_key() or "").strip():
            level = "red"
        return {"folder": str(self.folder), "sent": c.get("attached", 0), "skipped": c.get("skipped", 0),
                "waiting": waiting, "rejected": c.get("rejected", 0) + c.get("expired", 0),
                "last": self.last, "level": level,
                "bad_key": bool(self.bad_key and self.bad_key == (self.get_key() or "").strip())}

    async def run(self) -> None:
        while True:
            try:
                self.scan()
                while await self.step():
                    self.cached = self.status()
                self.cached = self.status()
            except Exception:
                log.exception("снимки: сбой прохода")
            await asyncio.sleep(POLL_SEC)


def _json(b: bytes) -> dict:
    try:
        v = json.loads(b.decode("utf-8", "replace") or "{}")
        return v if isinstance(v, dict) else {}
    except ValueError:
        return {}


# ---------- данные для подписи из базы Сборщика ----------
def store_lookup(get_db: Callable[[], sqlite3.Connection]) -> Callable[[str, tuple], dict | None]:
    def num(v) -> int:
        try:
            return int(str(v).strip())
        except ValueError:
            return -1

    def lookup(kind: str, code: tuple) -> dict | None:
        db = get_db()
        if kind == "finish":
            from .photo_card import finish_lines
            for r in db.execute("SELECT * FROM heats WHERE kind='results'"):
                if (num(r["event_no"]), num(r["round"]), num(r["heat"])) == code:
                    rows = finish_lines({"lines": json.loads(r["lines"] or "[]")})
                    if not rows:
                        return None
                    return {"title": f"{(r['name'] or '').strip()}, забег {code[2]}", "rows": rows}
            return None
        e, rnd, fl, bib, att = code
        n = att + (1 if att == 0 or ATTEMPT_BASE == 0 else 0)
        mark = None
        for r in db.execute("SELECT * FROM attempts WHERE bib=?", (bib,)):
            if (num(r["event_no"]), num(r["round"]), num(r["attempt"])) == (e, rnd, n):
                mark = r["mark"]
        if not mark:
            return None
        ath = next((r for r in db.execute("SELECT * FROM athletes WHERE bib=?", (bib,))
                    if (num(r["event_no"]), num(r["round"])) == (e, rnd)), None)
        ev = next((r for r in db.execute("SELECT * FROM events")
                   if (num(r["event_no"]), num(r["round"])) == (e, rnd)), None)
        return {"name": ath["name"] if ath else "", "team": ath["team"] if ath else "", "bib": bib,
                "event": (ev["name"] or "").strip() if ev else "", "attempt": n, "mark": mark or ""}
    return lookup


def store_events(get_db: Callable[[], sqlite3.Connection]) -> Callable[[], set]:
    def known() -> set:
        out = set()
        for (e,) in get_db().execute("SELECT DISTINCT event_no FROM events"):
            try:
                out.add(int(str(e).strip()))
            except ValueError:
                pass
        return out
    return known
