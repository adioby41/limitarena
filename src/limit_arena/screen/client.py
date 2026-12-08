"""Связь экрана со Сборщиком: WebSocket в отдельном потоке, переподключение раз в 2 с.

Сообщения складываются в очередь; окно Qt забирает их в своём потоке.
С --demo в этом же потоке поднимается встроенный Сборщик с демо-потоком.

Канал Контроллера (ТЗ п. 2.1, 7): экран сам слушает WebSocket на control_port и раз в 2 с
объявляет себя в сети (UDP). Контроллер подключается, получает состояние экрана
(что показано + сам кадр для предпросмотра) и шлёт команды:
  {"cmd": "show", "widget": "winner|top3|blank|text|logo|live", "text": "..."}
  {"cmd": "collector", "url": "ws://ip:порт"}   — переключить экран на другой Сборщик
  {"cmd": "name", "name": "..."}                — переименовать экран
  {"cmd": "group", "group": "..."}              — группа экранов (для команд сразу нескольким)
  {"cmd": "media", "name": "файл", "port": 8096, "size": N}  — скачать у Контроллера и показать
  {"cmd": "fetch", ...}                         — только скачать (для расписания)
  {"cmd": "schedule", "items": [...]}           — расписание вывода (schedule.py)
  {"cmd": "program", "main": {...}, "queue": [...], "loop": bool} — основной экран и очередь (program.py)
  {"cmd": "show", "widget": "item", "item": {...}}  — показать пункт сейчас (таблица, слайдер) до «Live»
"""
from __future__ import annotations

import asyncio
import json
import time
import logging
import queue
import tempfile
import threading
from pathlib import Path

import websockets

log = logging.getLogger("screen.client")
RECONNECT_SEC = 2.0


class CollectorClient:
    def __init__(self, url: str, demo: str | None = None, *, control_port: int | None = None,
                 info=None, discovery_port: int | None = None, cache_dir=None) -> None:
        self.discovery_port = discovery_port
        self.cache_dir = Path(cache_dir) if cache_dir else Path(tempfile.gettempdir()) / "limit_cache"
        self.url = url
        self.demo = demo
        self.inbox: queue.Queue = queue.Queue()
        self.control_port = control_port
        self.licence_code = ""                       # действующий ключ экрана — для Сборщика без ключа
        self.info = info or (lambda: {})          # что объявлять в сети (id, name…)
        self.status: dict = {}                    # последнее состояние экрана — ставит окно Qt
        self._ws = None
        self._loop = None
        self.sources: set = set()                 # доп. Сборщики для очереди большого экрана
        self._thread = threading.Thread(target=self._run, name="collector-client", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def _run(self) -> None:
        asyncio.run(self._main())

    def add_source(self, url: str) -> None:
        """Подписаться ещё на один Сборщик (сектор для итогов технических видов и т. п.).
        Его сообщения идут в ту же очередь с пометкой "_src"."""
        if not url or url == self.url or url in self.sources:
            return
        self.sources.add(url)
        if self._loop is not None:
            asyncio.run_coroutine_threadsafe(self._source_loop(url), self._loop)

    async def _source_loop(self, url: str) -> None:
        while url in self.sources:
            try:
                async with websockets.connect(url, open_timeout=3, max_size=8 * 1024 * 1024) as ws:
                    log.info("source connected: %s", url)
                    self.inbox.put({"type": "_connected", "value": True, "_src": url})
                    async for raw in ws:
                        try:
                            m = json.loads(raw)
                        except ValueError:
                            continue
                        if await self._give_licence(ws, m):
                            continue
                        m["_src"] = url
                        self.inbox.put(m)
            except (OSError, asyncio.TimeoutError, websockets.exceptions.WebSocketException) as e:
                log.debug("source %s: %s", url, e)
            self.inbox.put({"type": "_connected", "value": False, "_src": url})
            await asyncio.sleep(RECONNECT_SEC)

    async def _give_licence(self, ws, m) -> bool:
        """Сборщик без ключа: экран передаёт ему ключ, полученный от Контроллера."""
        if not isinstance(m, dict) or m.get("type") != "locked":
            return False
        if self.licence_code:
            await ws.send(json.dumps({"type": "licence", "code": self.licence_code}))
            log.info("licence -> collector")
        return True

    async def _main(self) -> None:
        self._loop = asyncio.get_running_loop()
        for u in list(self.sources):
            self._loop.create_task(self._source_loop(u))
        if self.demo:
            self.url = await self._start_demo(self.demo)
        if self.control_port is not None:
            await self._start_control()
        while True:
            try:
                async with websockets.connect(self.url, open_timeout=3, max_size=8 * 1024 * 1024) as ws:
                    self._ws = ws
                    log.info("connected to %s", self.url)
                    self.inbox.put({"type": "_connected", "value": True})
                    async for raw in ws:
                        try:
                            m = json.loads(raw)
                        except ValueError:
                            continue
                        if not await self._give_licence(ws, m):
                            self.inbox.put(m)
            except (OSError, asyncio.TimeoutError, websockets.exceptions.WebSocketException) as e:
                log.debug("collector %s: %s", self.url, e)
            self._ws = None
            self.inbox.put({"type": "_connected", "value": False})
            await asyncio.sleep(RECONNECT_SEC)

    async def _start_demo(self, kind: str) -> str:
        from ..collector.app import Collector, Config
        col = Collector(Config(home=Path(tempfile.mkdtemp(prefix="limit_demo_")), kind=kind,
                               raw=False, ws_host="127.0.0.1", ws_port=0))
        server = await websockets.serve(col._ws_handler, "127.0.0.1", 0)
        port = list(server.sockets)[0].getsockname()[1]
        asyncio.get_running_loop().create_task(col.demo(loop=True))
        log.info("demo collector (%s) on port %d", kind, port)
        return f"ws://127.0.0.1:{port}"

    # ---------- канал Контроллера ----------
    async def _start_control(self) -> None:
        from ..net.discovery import announce_forever
        self._controllers: set = set()
        server = await websockets.serve(self._control_handler, "0.0.0.0", self.control_port,
                                        max_size=1024 * 1024)
        self.control_port = list(server.sockets)[0].getsockname()[1]
        log.info("control channel on port %d", self.control_port)
        loop = asyncio.get_running_loop()
        from ..net.discovery import DISCOVERY_PORT
        loop.create_task(announce_forever(lambda: {"role": "screen", "port": self.control_port,
                                                   "collector": self.url, **self.info()},
                                          port=self.discovery_port or DISCOVERY_PORT))
        loop.create_task(self._push_status())

    async def _control_handler(self, ws) -> None:
        self._controllers.add(ws)
        log.info("controller connected: %s", ws.remote_address[0] if ws.remote_address else "?")
        try:
            await ws.send(self._status_json())
            async for raw in ws:
                try:
                    msg = json.loads(raw)
                except ValueError:
                    continue
                if msg.get("cmd") == "time":            # сверка часов с Контроллером
                    await ws.send(json.dumps({"type": "time", "t": time.time(), "sent": msg.get("sent")}))
                    continue
                await self._command(msg, ws.remote_address[0] if ws.remote_address else "127.0.0.1")
        except websockets.exceptions.WebSocketException:
            pass
        finally:
            self._controllers.discard(ws)

    async def _command(self, msg: dict, peer: str = "127.0.0.1") -> None:
        cmd = msg.get("cmd")
        if cmd in ("media", "fetch") and msg.get("name"):
            ok = await asyncio.get_running_loop().run_in_executor(None, self._download, peer, msg)
            if ok and cmd == "media":
                wait = float(msg.get("at") or 0) - time.time()
                if 0 < wait < 10:                       # общий старт на всех экранах
                    await asyncio.sleep(wait)
                self.inbox.put({"type": "_control", "cmd": "show", "widget": "media", "text": msg["name"]})
            return
        if cmd == "collector" and msg.get("url"):
            self.url = str(msg["url"])
            log.info("controller: switch collector to %s", self.url)
            self.inbox.put({"type": "_control", "cmd": "collector", "url": self.url})
            if self._ws is not None:
                await self._ws.close()             # цикл переподключится уже к новому адресу
        elif cmd in ("show", "name", "group", "schedule", "program", "profile", "resume", "intro", "licence", "queue", "ruler", "flags", "size"):
            self.inbox.put({"type": "_control", **msg})

    def _status_json(self) -> str:
        return json.dumps({"type": "screen", **self.info(), "collector": self.url, **self.status},
                          ensure_ascii=False)

    async def _push_status(self) -> None:
        last = ""
        while True:
            await asyncio.sleep(0.3)
            if not self._controllers:
                continue
            msg = self._status_json()
            if msg == last:
                continue
            last = msg
            for ws in list(self._controllers):
                try:
                    await ws.send(msg)
                except websockets.exceptions.WebSocketException:
                    self._controllers.discard(ws)

    def _download(self, peer: str, msg: dict) -> bool:
        """Файл у Контроллера: http://<его IP>:<порт>/<имя> -> cache/<имя>. Уже есть такого размера — не качаем."""
        import urllib.parse
        import urllib.request
        raw = str(msg["name"]).replace("\\", "/")
        # можно только файл или photos/файл (фото для представления), никаких «..»
        parts = [p for p in raw.split("/") if p and p not in (".", "..")]
        name = "/".join(parts[-2:]) if len(parts) >= 2 and parts[-2] == "photos" else (parts[-1] if parts else "")
        if not name:
            return False
        dst = self.cache_dir / name
        dst.parent.mkdir(parents=True, exist_ok=True)
        size = int(msg.get("size") or 0)
        if dst.exists() and size and dst.stat().st_size == size:
            return True
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        url = f"http://{peer}:{int(msg.get('port') or 8096)}/{urllib.parse.quote(name, safe='/')}"
        tmp = dst.with_suffix(dst.suffix + ".part")
        try:
            with urllib.request.urlopen(url, timeout=15) as r, open(tmp, "wb") as f:
                while chunk := r.read(1 << 20):
                    f.write(chunk)
            tmp.replace(dst)
            log.info("media downloaded: %s (%d bytes)", name, dst.stat().st_size)
            return True
        except OSError as e:
            log.warning("media download failed %s: %s", url, e)
            try:
                tmp.unlink()
            except OSError:
                pass
            return False
