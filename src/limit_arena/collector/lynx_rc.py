"""Сборщик сам просит Lynx выгрузить снимок (Remote Control, как AthleticLOCAL у athletic.net).

FinishLynx и VeriLynx сами снимки в папку не кладут: внешняя программа шлёт им по TCP команду
  Command=ImageExport;File=<имя без пути>;\\r\\n   ->   Reply=Ok;\\r\\n
(FinishLynx Remote Control Specification). Включается в Lynx: FinishLynx — File -> Options ->
General -> Remote Control = Network (listen), порт 7100; VeriLynx — скрытые настройки
File -> Ctrl+Shift+Options, порт 7101.

Когда:
  * фотофиниш — только спринт (до 400 м включительно), когда расставлены места 1–3 (оператор смотрит
    на лидеров); после правки мест призёров — снова;
  * сектор — судья сохранил попытку (пришла новая отметка в потоке FieldLynx).
Файл кладётся в папку снимков с именем, которое разбирает images.parse_name.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time
from pathlib import Path

log = logging.getLogger("collector")

PORTS = {"finish": 7100, "field": 7101}
SETTLE_SEC = {"finish": 2.0, "field": 1.0}   # дать Lynx дорисовать/судье поправить
_STATUSES = {"DNS", "DNF", "DQ", "НС", "НФ", "ДК", "ФС", "FS", "DSQ"}


def finish_name(key) -> str:
    e, r, h = (int(str(x).strip() or 0) for x in key)
    return f"{e:03d}-{r}-{h:02d}.jpg"


def field_name(key, bib: str, attempt: int) -> str:
    e, r, f = (int(str(x).strip() or 0) for x in key)
    return f"{e:03d}-{r}-{f:02d}_{str(bib).strip()}_{int(attempt)}.jpg"


def heat_complete(lines: list[dict]) -> bool:
    """У каждого в забеге есть место или статус — как у FinishLynx перед выгрузкой снимка."""
    rows = [l for l in lines if (l.get("name") or l.get("bib") or "").strip()]
    if not rows:
        return False
    for l in rows:
        place = str(l.get("place") or "").strip().upper()
        tm = str(l.get("time") or "").strip().upper()
        st = str(l.get("status") or "").strip()            # разбор кладёт DNF/DNS/DQ сюда, место пустое
        if not (place.isdigit() or st or place in _STATUSES or tm in _STATUSES):
            return False
    return any(str(l.get("place") or "").strip().isdigit() for l in rows)


import re as _re
SPRINT_MAX_M = 400                         # фотофиниш нужен на спринте: до 400 м включительно


def event_distance(name: str) -> int | None:
    """Дистанция из названия вида: «Бег 60 Мужчины» → 60, «100 Meter Hurdles» → 100,
    «Эстафета 4x400» → 400 (этап), «Бег 800 шт» → 800. Нет числа — None."""
    n = name or ""
    m = _re.search(r"\d+\s*[xхX×Х]\s*(\d{2,5})", n)
    if m:
        return int(m.group(1))
    m = _re.search(r"(?<![\w.])(\d{2,5})(?![\d.,])", n)
    return int(m.group(1)) if m else None


def is_sprint(name: str) -> bool:
    d = event_distance(name)
    return d is None or d <= SPRINT_MAX_M


def leaders_placed(lines: list[dict]) -> list[dict] | None:
    """Места 1–3 расставлены (или все, если в забеге меньше): снимок нужен, пока оператор смотрит
    на лидеров, а не когда ставит последнего. Возвращает строки призёров или None."""
    rows = [l for l in lines if (l.get("name") or l.get("bib") or "").strip()]
    if not rows:
        return None
    places = {}
    for l in rows:
        p = str(l.get("place") or "").strip()
        if p.isdigit():
            places.setdefault(int(p), l)
    need = min(3, len(rows))
    if all(k in places for k in range(1, need + 1)):
        return [places[k] for k in range(1, need + 1)]
    if heat_complete(lines) and places:               # меньше трёх финишировали, остальные DNF/DQ
        return [places[k] for k in sorted(places)][:3]
    return None


class LynxExporter:
    def __init__(self, kind: str, folder: Path, host: str = "127.0.0.1", port: int | None = None) -> None:
        self.kind, self.folder, self.host = kind, Path(folder), host
        self.port = port or PORTS[kind]
        self._due: dict[str, tuple[float, str]] = {}   # имя файла -> (когда, отпечаток)
        self._done: dict[str, str] = {}                # имя файла -> отпечаток выгруженного
        self._fail_logged = 0.0
        self.ok = 0

    # ---------- решение «пора выгружать» из потока Lynx ----------
    def observe(self, deltas: list[dict], now: float | None = None) -> None:
        now = now or time.time()
        for d in deltas:
            t = d.get("type")
            if self.kind == "finish" and t == "heat" and d.get("kind") == "results":
                lines = d.get("lines") or []
                if not any(str(x).strip("0 ") for x in d.get("key") or []):   # забег без номера (000-0-00)
                    continue
                if not is_sprint(d.get("name") or ""):        # выносливость (800 м и дальше) — без снимка
                    continue
                top = leaders_placed(lines)
                if not top:
                    continue
                fp = hashlib.sha1(json.dumps([(l.get("place"), l.get("bib"), l.get("time")) for l in top],
                                             ensure_ascii=False).encode()).hexdigest()
                self._want(finish_name(d["key"]), fp, now)
            elif self.kind == "field" and t == "attempt" and d.get("mark"):
                name = field_name(d["key"], d.get("bib", ""), d.get("attempt") or 0)
                self._want(name, str(d.get("mark")), now)

    def _want(self, name: str, fp: str, now: float) -> None:
        if self._done.get(name) == fp:
            return
        cur = self._due.get(name)
        if cur and cur[1] == fp:
            return
        self._due[name] = (now + SETTLE_SEC[self.kind], fp)

    # ---------- выгрузка ----------
    async def export(self, file: Path, timeout: float = 5.0) -> tuple[bool, str]:
        """(True, "") — Lynx ответил Reply=Ok; иначе (False, почему): нет связи / молчит / ответ Lynx."""
        try:
            r, w = await asyncio.wait_for(asyncio.open_connection(self.host, self.port), timeout)
        except (OSError, asyncio.TimeoutError) as e:
            return False, f"нет связи ({e.__class__.__name__})"
        try:
            # FinishLynx (проверено 15.12.2026) принимает только имя без пути: File=001-3-01 -> Reply=Ok,
            # файл ложится в его «Выходной каталог» (обычно C:\Lynx); путь или кавычки -> Reply=Error
            w.write(f"Command=ImageExport;File={Path(file).stem};\r\n".encode("utf-8"))
            await w.drain()
            # Lynx сначала повторяет нашу команду (эхо), ответ Reply=… приходит следующей строкой
            end = asyncio.get_running_loop().time() + timeout
            last = b""
            while True:
                left = end - asyncio.get_running_loop().time()
                if left <= 0:
                    raise asyncio.TimeoutError
                line = await asyncio.wait_for(r.readline(), left)
                if not line:
                    return False, "Lynx закрыл соединение" + (f" (последнее: {last.decode('utf-8', 'replace').strip()})" if last else "")
                last = line
                if b"Reply=Ok" in line:
                    return True, ""
                if b"Reply=" in line:
                    return False, "ответ Lynx: " + line.decode("utf-8", "replace").strip()
        except asyncio.TimeoutError:
            return False, "соединение есть, но Lynx не ответил"
        except OSError as e:
            return False, f"обрыв ({e.__class__.__name__})"
        finally:
            w.close()

    async def step(self, now: float | None = None) -> None:
        now = now or time.time()
        for name, (at, fp) in sorted(self._due.items(), key=lambda x: x[1][0]):
            if at > now:
                continue
            del self._due[name]
            self.folder.mkdir(parents=True, exist_ok=True)
            ok, why = await self.export(self.folder / name)
            lynx = "FinishLynx" if self.kind == "finish" else "VeriLynx"
            if ok:
                self._done[name] = fp
                self.ok += 1
                log.info("снимки: %s выгрузил %s", lynx, name)
            elif why.startswith("нет связи"):
                if now - self._fail_logged > 600:
                    self._fail_logged = now
                    log.warning("снимки: %s не принимает команды на 127.0.0.1:%d (%s) — включите Remote Control "
                                "(Network (listen), порт %d) и перезапустите %s, см. Docs\\SETUP.txt",
                                lynx, self.port, why, self.port, lynx)
            else:
                log.warning("снимки: %s не выгрузил %s — %s", lynx, name, why)

    async def run(self) -> None:
        while True:
            try:
                await self.step()
            except Exception:
                log.exception("снимки: выгрузка Lynx")
            await asyncio.sleep(0.5)
