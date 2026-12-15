"""Стартовые с портала БФЛА сами: Сборщик раз в 30 с спрашивает lynx.evt по ключу соревнования.

GET https://портал/lynx/ingest/evt/?kind=track|field|verilynx, Bearer ключ, If-None-Match.
  200 — файл (UTF-16 с меткой, CRLF), ETag; 304 — без изменений; 401 — ключ не тот;
  403 — не сегодня / приём выключен; 404 — стартовых ещё нет.

Кто что берёт (Дима, 15.12.2026):
  track    — FinishLynx и ReacTime: lynx.evt во входной каталог (C:\\Lynx), Lynx перечитывает сам;
  verilynx — VeriLynx: lynx.evt в его входной каталог;
  field    — сектор: файл на диск Lynx не пишется, его отдаёт FieldLynx сам Сборщик вместо NetExchange.

Запись атомарная (временный файл -> замена), прежний файл — копией lynx.evt.bak, пустой или без забегов
не пишется. Файл занят Lynx — повтор через 5 с. Последний ответ портала хранится в data/startlists/,
чтобы после перезапуска без интернета стартовые были под рукой; при смене ключа (другое соревнование)
этот кеш стирается.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import shutil
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Callable

log = logging.getLogger("collector.startlists")

KINDS = ("track", "field", "verilynx")
NAMES = {"track": "бег", "field": "техника", "verilynx": "VeriLynx"}
EVERY = 30.0
BUSY_RETRY = 5.0
FILE = "lynx.evt"


def evt_url(ws_url: str) -> str:
    """wss://хост/ws/lynx-ingest/ -> https://хост/lynx/ingest/evt/ (ws:// -> http:// только в тестах)."""
    u = urllib.parse.urlsplit(ws_url)
    scheme = {"wss": "https", "ws": "http"}.get(u.scheme, u.scheme)
    return urllib.parse.urlunsplit((scheme, u.netloc, "/lynx/ingest/evt/", "", ""))


def decode(data: bytes) -> str:
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", errors="replace")
    if data[:3] == b"\xef\xbb\xbf":
        return data.decode("utf-8-sig", errors="replace")
    if len(data) >= 4 and data[1:2] == b"\x00" and data[3:4] == b"\x00":
        return data.decode("utf-16-le", errors="replace")
    for enc in ("utf-8", "cp1251"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")


def heat_lines(text: str) -> list[str]:
    """Строки забегов/видов (не спортсменов): «вид,круг,забег,название,…». Пустые и комментарии — мимо."""
    out = []
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith(",") or s.startswith(";"):
            continue
        parts = s.split(",")
        if len(parts) >= 3 and parts[0].strip().lstrip("#").strip().isdigit():
            out.append(s)
    return out


def heat_title(line: str) -> str:
    p = line.split(",")
    return (p[3].strip().strip('"') if len(p) > 3 else "") or "-".join(x.strip() for x in p[:3])


def key_fp(key: str) -> str:
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:12] if key else ""


def write_atomic(folder: Path, data: bytes, name: str = FILE) -> None:
    """lynx.evt: временный файл рядом -> замена; прежний — копией .bak. PermissionError — файл занят."""
    folder.mkdir(parents=True, exist_ok=True)
    dst = folder / name
    tmp = folder / (name + ".tmp")
    tmp.write_bytes(data)
    if dst.exists():
        try:
            shutil.copyfile(dst, folder / (name + ".bak"))
        except OSError:
            pass
    os.replace(tmp, dst)


class Feed:
    """Один вид файла (track / field / verilynx): куда писать, кто ждёт текст, что пришло последним."""

    def __init__(self, kind: str) -> None:
        self.kind = kind
        self.folders: set[Path] = set()
        self.listeners: list[Callable[[str], None]] = []
        self.data: bytes = b""
        self.text: str = ""
        self.etag: str = ""
        self.heats: int = 0
        self.at: float = 0.0               # когда последний раз пришёл новый файл
        self.checked: float = 0.0          # когда последний раз спросили портал
        self.error: str = ""
        self.pending: set[Path] = set()    # папки, куда не удалось записать (файл занят)
        self.written: dict[str, float] = {}
        self.busy_logged: set[Path] = set()


class StartLists:
    def __init__(self, home: Path, get_key: Callable[[], str], ws_url: str, every: float = EVERY,
                 fetch: Callable | None = None, saved_key: Callable[[], str] | None = None) -> None:
        """get_key — ключ, по которому можно работать (подтверждён сегодня) или "";
        saved_key — сохранённый ключ, даже не подтверждённый: по нему видно, что соревнование сменилось."""
        self.home = Path(home)
        self.get_key = get_key
        self.saved_key = saved_key or get_key
        self.url = evt_url(ws_url)
        self.every = every
        self.feeds: dict[str, Feed] = {}
        self._fetch = fetch or self._http
        self.cache_dir = self.home / "data" / "startlists"
        self._key_seen = ""

    # ---------- кто что хочет ----------
    def want(self, kind: str, folder: Path | str | None = None, on_text: Callable[[str], None] | None = None) -> Feed:
        if kind not in KINDS:
            raise ValueError(kind)
        f = self.feeds.get(kind)
        if f is None:
            f = self.feeds[kind] = Feed(kind)
            self._load_cache(f)
        if folder:
            p = Path(folder)
            if p not in f.folders:
                f.folders.add(p)
                if f.data:
                    f.pending.add(p)           # уже есть файл — положить и в новую папку
        if on_text is not None:
            f.listeners.append(on_text)
            if f.text:
                self._notify(f, on_text)
        return f

    def set_folder(self, kind: str, old: Path | str | None, new: Path | str) -> None:
        f = self.want(kind)
        if old:
            f.folders.discard(Path(old))
        self.want(kind, new)

    def text(self, kind: str) -> str:
        f = self.feeds.get(kind)
        return f.text if f else ""

    # ---------- кеш ----------
    def _meta_path(self) -> Path:
        return self.cache_dir / "meta.json"

    def _load_meta(self) -> dict:
        try:
            return json.loads(self._meta_path().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _load_cache(self, f: Feed) -> None:
        meta = self._load_meta()
        key = self.saved_key() or ""
        if meta.get("key") and (not key or meta.get("key") != key_fp(key)):
            return                                   # кеш другого соревнования (или ключа нет) — не брать
        try:
            data = (self.cache_dir / f"{f.kind}.evt").read_bytes()
        except OSError:
            return
        info = meta.get(f.kind) or {}
        self._accept(f, data, info.get("etag", ""), from_cache=True)
        f.at = float(info.get("at") or 0)

    def _save_cache(self, f: Feed) -> None:
        try:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            (self.cache_dir / f"{f.kind}.evt").write_bytes(f.data)
            meta = self._load_meta()
            meta["key"] = key_fp(self.get_key() or "")
            meta[f.kind] = {"etag": f.etag, "at": f.at, "heats": f.heats}
            self._meta_path().write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
        except OSError as e:
            log.warning("стартовые: кеш не записан: %s", e)

    def drop_cache(self, why: str) -> None:
        """Другое соединение / соревнование закончилось: стартовые прошлого соревнования больше не нужны."""
        try:
            shutil.rmtree(self.cache_dir)
        except OSError:
            pass
        for f in self.feeds.values():
            had = bool(f.data)
            f.data, f.text, f.etag, f.heats, f.at = b"", "", "", 0, 0.0
            f.pending.clear()
            if had:
                for cb in f.listeners:
                    self._notify(f, cb)
        log.info("стартовые: кеш очищен (%s)", why)

    # ---------- приём ----------
    def _accept(self, f: Feed, data: bytes, etag: str, from_cache: bool = False) -> bool:
        text = decode(data)
        heats = heat_lines(text)
        if not heats:
            if not from_cache:
                f.error = "портал отдал пустой файл — старый не трогаю"
                log.warning("стартовые (%s): пустой файл или без забегов — не записываю", NAMES[f.kind])
            return False
        old = set(heat_lines(f.text))
        f.data, f.text, f.etag, f.heats = data, text, etag, len(heats)
        f.error = ""
        if not from_cache:
            f.at = time.time()
            new = [heat_title(h) for h in heats if h not in old]
            log.info("стартовые (%s) обновлены: %d забегов%s", NAMES[f.kind], len(heats),
                     (", новое — " + "; ".join(new[:3]) + (" …" if len(new) > 3 else "")) if new and old else "")
            self._save_cache(f)
        f.pending = set(f.folders)
        for cb in f.listeners:
            self._notify(f, cb)
        return True

    def _notify(self, f: Feed, cb: Callable[[str], None]) -> None:
        try:
            cb(f.text)
        except Exception:
            log.exception("стартовые: обработчик %s", f.kind)

    def flush(self, f: Feed) -> None:
        """Положить файл в папки Lynx; занято — останется в pending и повторится через 5 с."""
        for folder in sorted(f.pending, key=str):
            try:
                write_atomic(folder, f.data)
            except PermissionError:
                if folder not in f.busy_logged:
                    log.warning("стартовые (%s): %s\\%s занят Lynx — повторю через %d с", NAMES[f.kind], folder, FILE,
                                BUSY_RETRY)
                    f.busy_logged.add(folder)
                continue
            except OSError as e:
                f.error = f"не записать в {folder}: {e}"
                log.warning("стартовые (%s): %s", NAMES[f.kind], f.error)
                continue
            f.pending.discard(folder)
            f.written[str(folder)] = time.time()
            f.busy_logged.discard(folder)
            log.info("стартовые (%s): %s\\%s записан (%d забегов)", NAMES[f.kind], folder, FILE, f.heats)

    def _http(self, url: str, key: str, etag: str) -> tuple[int, bytes, str]:
        req = urllib.request.Request(url, headers={"Authorization": f"Bearer {key}", "User-Agent": "LimitCollector"})
        if etag:
            req.add_header("If-None-Match", etag)
        ctx = ssl.create_default_context() if url.startswith("https://") else None
        try:
            with urllib.request.urlopen(req, timeout=30, context=ctx) as r:
                return r.status, r.read(), r.headers.get("ETag", "") or ""
        except urllib.error.HTTPError as e:
            try:
                body = e.read()
            except OSError:
                body = b""
            return e.code, body, ""
        except (urllib.error.URLError, OSError, TimeoutError) as e:
            return 0, str(e).encode("utf-8", "replace"), ""

    def check_key(self) -> None:
        key = self.saved_key() or ""
        meta_key = self._load_meta().get("key", "")
        if key and meta_key and meta_key != key_fp(key):
            self.drop_cache("новый ключ — другое соревнование")
        self._key_seen = self.get_key() or ""

    async def step(self, now: float | None = None) -> None:
        now = time.time() if now is None else now
        key = self.get_key() or ""
        if key != self._key_seen or (self.saved_key() or "") != getattr(self, "_saved_seen", None):
            self._saved_seen = self.saved_key() or ""
            self.check_key()
        loop = asyncio.get_running_loop()
        for f in list(self.feeds.values()):
            if f.pending and key:                    # в папки Lynx — только по подтверждённому ключу
                self.flush(f)
            if not key or now - f.checked < self.every:
                if not key:
                    f.error = "нет подтверждённого ключа портала (Контроллер «ОК» или окно Сборщика)"
                continue
            f.checked = now
            url = f"{self.url}?kind={f.kind}"
            code, body, etag = await loop.run_in_executor(None, self._fetch, url, key, f.etag)
            if code == 200:
                if self._accept(f, body, etag):
                    self.flush(f)
            elif code == 304:
                f.error = ""
            elif code == 401:
                f.error = "портал не принял ключ"
            elif code == 403:
                f.error = "портал: соревнование не сегодня или приём выключен"
            elif code == 404:
                f.error = "на портале ещё нет стартовых" if b"no_start" in body or not body else "портал ещё не умеет отдавать стартовые"
            elif code == 0:
                f.error = "нет связи с порталом"
            else:
                f.error = f"портал ответил {code}"

    def status(self) -> dict:
        out = {}
        for k, f in self.feeds.items():
            out[k] = {"heats": f.heats, "at": f.at, "error": f.error, "folders": [str(p) for p in sorted(f.folders, key=str)],
                      "busy": [str(p) for p in f.pending]}
        return out

    async def run(self) -> None:
        while True:
            try:
                await self.step()
            except Exception:
                log.exception("стартовые")
            await asyncio.sleep(BUSY_RETRY)
