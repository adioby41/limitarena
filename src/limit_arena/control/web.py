"""Пульт с телефона или планшета: Контроллер отдаёт страницу по локальной сети.

Открыть на телефоне в той же сети: http://<IP ноутбука Контроллера>:8097 и ввести код доступа,
который показан вверху окна Контроллера (новый при каждом запуске). Без интернета.

  GET  /                — страница пульта (mobile.html)
  GET  /font.ttf        — фирменный шрифт
  GET  /api/state?k=код — экраны, группы, рекомендации, мероприятие (опрос раз в секунду)
  POST /api/cmd?k=код   — команда: {"a": "show|logos|item|rec|text", ...}
"""
from __future__ import annotations

import json
import logging
import random
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

log = logging.getLogger("control.web")
WEB_PORT = 8097
HERE = Path(__file__).resolve().parent
FONT = HERE.parent / "screen" / "assets" / "fonts" / "Oswald-Bold.ttf"
WIDGETS = ("live", "winner", "top3", "logo", "blank", "text")


def countdown_at(when: str) -> float:
    """«5» — через 5 минут, «14:30» — к этому времени (если прошло — завтра). Метка времени."""
    import datetime as _dt
    import time as _t
    w = when.strip().replace(".", ":")
    if ":" in w:
        hh, mm = (int(x) for x in w.split(":")[:2])
        now = _dt.datetime.now()
        at = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
        if at < now - _dt.timedelta(minutes=1):
            at += _dt.timedelta(days=1)
        return at.timestamp()
    return _t.time() + float(w.replace(",", ".")) * 60


def local_ip() -> str:
    """IP этого компьютера в локальной сети (пакеты никуда не уходят)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def describe(view: dict) -> str:
    """Что сейчас на экране — одной строкой для телефона."""
    m = (view or {}).get("mode", "")
    title = view.get("eventName") or view.get("title") or ""
    names = {"idle": "Логотип", "blank": "Пусто", "clock": "Бег идёт", "start": "Стартовый",
             "results": "Результаты", "finish": "Финиш — победитель", "chase": "Финиш — длинная дистанция",
             "field": "Сектор", "winner": "Победитель", "top3": "Топ-3", "text": "Текст",
             "media": "Картинка / видео", "slider": "Логотипы", "table": "Таблица"}
    s = names.get(m, m)
    if m == "text":
        return f"Текст: {view.get('text', '')}"
    return f"{s} · {title}" if title else s


class WebRemote:
    def __init__(self, core, port: int = WEB_PORT, code: str | None = None) -> None:
        self.core = core
        self.port = port
        self.code = code or f"{random.randint(0, 9999):04d}"
        self.url = ""
        self.shots: dict[str, bytes] = {}       # адрес экрана -> JPEG предпросмотра (снимает окно Контроллера)
        self.last_seen = 0.0                    # когда телефон последний раз спрашивал — снимать только тогда
        self.guard = None                       # licence.Guard Контроллера: без ключа пульт просит ключ

    def start(self) -> bool:
        remote = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, fmt, *args):
                log.debug("web: " + fmt, *args)

            def _send(self, code: int, body: bytes, ctype: str) -> None:
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def _json(self, obj, code: int = 200) -> None:
                self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

            def _authed(self) -> bool:
                k = parse_qs(urlparse(self.path).query).get("k", [""])[0]
                if k != remote.code:
                    self._json({"error": "code"}, 403)
                    return False
                return True

            def do_GET(self):
                path = urlparse(self.path).path
                if path in ("/", "/index.html"):
                    self._send(200, (HERE / "mobile.html").read_bytes(), "text/html; charset=utf-8")
                elif path == "/font.ttf" and FONT.exists():
                    self._send(200, FONT.read_bytes(), "font/ttf")
                elif path == "/report.pdf":
                    if not self._authed():
                        pass
                    elif remote.core.locked:
                        self._send(403, "Нет ключа".encode("utf-8"), "text/plain; charset=utf-8")
                    else:
                        try:
                            rp = remote.core.make_report()
                        except Exception:
                            log.exception("отчёт")
                            rp = None
                        if rp is None:
                            self._send(503, "Нет Сборщиков на связи".encode("utf-8"), "text/plain; charset=utf-8")
                        else:
                            self.send_response(200)
                            data = rp.read_bytes()
                            self.send_header("Content-Type", "application/pdf")
                            self.send_header("Content-Disposition", "attachment; filename=\"report.pdf\"")
                            self.send_header("Content-Length", str(len(data)))
                            self.end_headers()
                            self.wfile.write(data)
                elif path == "/api/state":
                    if self._authed():
                        import time as _t
                        remote.last_seen = _t.time()
                        self._json(remote.state())
                elif path == "/api/shot":
                    if self._authed():
                        a = parse_qs(urlparse(self.path).query).get("a", [""])[0]
                        img = remote.shots.get(a)
                        if img:
                            self._send(200, img, "image/jpeg")
                        else:
                            self._send(404, b"", "image/jpeg")
                else:
                    self._send(404, b"not found", "text/plain")

            def do_POST(self):
                if urlparse(self.path).path != "/api/cmd" or not self._authed():
                    if urlparse(self.path).path != "/api/cmd":
                        self._send(404, b"not found", "text/plain")
                    return
                try:
                    n = int(self.headers.get("Content-Length") or 0)
                    msg = json.loads(self.rfile.read(min(n, 65536)) or b"{}")
                except ValueError:
                    return self._json({"ok": False}, 400)
                self._json(remote.command(msg))

        try:
            srv = ThreadingHTTPServer(("0.0.0.0", self.port), H)
        except OSError as e:
            log.warning("пульт для телефона: порт %d занят: %s", self.port, e)
            return False
        self.port = srv.server_address[1]
        self.url = f"http://{local_ip()}:{self.port}"
        self.link = f"{self.url}/?k={self.code}"            # QR-код: открыть и сразу войти
        threading.Thread(target=srv.serve_forever, name="web-remote", daemon=True).start()
        log.info("пульт для телефона: %s (код %s)", self.url, self.code)
        return True

    # ---------- данные и команды ----------
    def qr_png(self, path) -> bool:
        """QR-код ссылки на пульт (с кодом входа) — картинка для окна Контроллера."""
        try:
            import segno
            segno.make(self.link, error="m").save(str(path), scale=12, border=2, dark="#16181A", light="#ECEBE4")
            return True
        except Exception:
            log.exception("QR")
            return False

    def state(self) -> dict:
        c = self.core
        if c.locked:
            return {"locked": True, "reason": self.guard.error if self.guard is not None else "Нет ключа"}
        screens = [{"addr": s.get("addr"), "name": s.get("name") or s.get("addr"), "online": bool(s.get("online")),
                    "group": s.get("group", ""), "override": s.get("override", ""),
                    "now": describe(s.get("view") or {}),
                    "queue": len(((s.get("program") or {}).get("queue")) or []),
                    "qinfo": s.get("queue_info") or {}, "layout": s.get("layout", ""), "size": c.size_of(s),
                    "intro": ((s.get("program") or {}).get("pin") or {}).get("what") == "intro"} for s in c.snapshot()]
        media = c.media_files()
        return {"profile": c.profile, "groups": c.groups(), "screens": screens, "media": media,
                "recs": [{"id": r["id"], "text": r["text"], "source": r.get("source", "")} for r in c.recs[:20]]}

    def _targets(self, t: str, skip_busy: bool = False) -> list[str]:
        t = str(t or "")
        return self.core.targets(t[6:], skip_busy) if t.startswith("group:") else [t]

    def command(self, msg: dict) -> dict:
        """{"ok": bool} или {"ok": False, "confirm": [...]} — на группе идёт вид, нужно подтверждение:
        повторить с "force": true (всем) или "skip": true (только свободным)."""
        if msg.get("a") == "key":                 # ключ с телефона (Контроллер подхватит за 2 с)
            if self.guard is None:
                return {"ok": False, "error": "Ключ не нужен"}
            ok = self.guard.apply(str(msg.get("code") or "")[:2000])
            return {"ok": ok, "error": "" if ok else self.guard.error}
        if self.core.locked:
            return {"ok": False, "error": "Нет ключа"}
        t = str(msg.get("t", "group:"))
        group_cmd = (t.startswith("group:") and msg.get("a") in ("show", "logos", "media", "countdown")
                     and msg.get("w") != "live")
        if group_cmd and not msg.get("force") and not msg.get("skip"):
            busy = self.core.busy(t[6:])
            if busy:
                return {"ok": False, "confirm": [b["name"] + (" — " + b["now"] if b["now"] else "") for b in busy]}
        return {"ok": self._do(msg, self._targets(t, bool(msg.get("skip"))))}

    def _do(self, msg: dict, tg: list[str]) -> bool:
        a = msg.get("a")
        c = self.core
        if a == "show" and msg.get("w") in WIDGETS:
            for addr in tg:
                c.show(addr, msg["w"], str(msg.get("text") or "")[:200])
            return True
        if a == "logos":
            imgs = [n for n in c.media_files() if not n.lower().endswith((".mp4", ".mov", ".m4v", ".webm", ".avi", ".mkv", ".wmv"))]
            for addr in tg:
                if imgs:
                    c.show_item(addr, {"what": "slider", "items": imgs, "sec": 6})
            return bool(imgs)
        if a == "media" and str(msg.get("name") or "") in c.media_files():
            c.media_together(tg, str(msg["name"]))
            return True
        if a == "countdown":
            try:
                at = countdown_at(str(msg.get("when") or "5"))
            except ValueError:
                return False
            c.countdown(tg, str(msg.get("title") or "")[:120], at)
            return True
        if a == "intro" and msg.get("step") in ("next", "prev", "list", "first"):
            for addr in tg:
                c.intro_step(addr, msg["step"])
            return True
        if a == "queue" and msg.get("op") in ("pause", "skip", "resume", "stop"):
            for addr in tg:
                if msg["op"] == "resume":
                    c.send(addr, {"cmd": "resume"})
                elif msg["op"] == "stop":
                    prog = (c.screens.get(addr) or {}).get("program") or {}
                    c.set_program(addr, prog.get("main") or {"what": "live"}, [], bool(prog.get("loop")))
                else:
                    c.send(addr, {"cmd": "queue", "op": msg["op"]})
            return True
        if a == "rec":
            r = next((x for x in c.recs if x["id"] == msg.get("id")), None)
            if r is None:
                return False
            if msg.get("do") in ("show", "queue"):
                for addr in tg:
                    (c.show_item if msg["do"] == "show" else c.queue_add)(addr, r["item"])
            c.dismiss(r["id"])
            return True
        return False
