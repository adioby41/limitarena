"""Связь экрана со Сборщиком: WebSocket в отдельном потоке, переподключение раз в 2 с.

Сообщения складываются в очередь; окно Qt забирает их в своём потоке.
С --demo в этом же потоке поднимается встроенный Сборщик с демо-потоком.

Канал Контроллера (ТЗ п. 2.1, 7): экран сам слушает WebSocket на control_port и раз в 2 с
объявляет себя в сети (UDP). Контроллер подключается, получает состояние экрана
(что показано + сам кадр для предпросмотра) и шлёт команды:
  {"cmd": "show", "widget": "winner|top3|blank|text|logo|live", "text": "..."}
  {"cmd": "collector", "url": "ws://ip:порт"}   — переключить экран на другой Сборщик
  {"cmd": "name", "name": "..."}                — переименовать экран
"""
from __future__ import annotations

import asyncio
import json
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
                 info=None, discovery_port: int | None = None) -> None:
        self.discovery_port = discovery_port
        self.url = url
        self.demo = demo
        self.inbox: queue.Queue = queue.Queue()
        self.control_port = control_port
        self.info = info or (lambda: {})          # что объявлять в сети (id, name…)
        self.status: dict = {}                    # последнее состояние экрана — ставит окно Qt
        self._ws = None
        self._thread = threading.Thread(target=self._run, name="collector-client", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def _run(self) -> None:
        asyncio.run(self._main())

    async def _main(self) -> None:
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
                            self.inbox.put(json.loads(raw))
                        except ValueError:
                            continue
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
                await self._command(msg)
        except websockets.exceptions.WebSocketException:
            pass
        finally:
            self._controllers.discard(ws)

    async def _command(self, msg: dict) -> None:
        cmd = msg.get("cmd")
        if cmd == "collector" and msg.get("url"):
            self.url = str(msg["url"])
            log.info("controller: switch collector to %s", self.url)
            self.inbox.put({"type": "_control", "cmd": "collector", "url": self.url})
            if self._ws is not None:
                await self._ws.close()             # цикл переподключится уже к новому адресу
        elif cmd in ("show", "name"):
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
