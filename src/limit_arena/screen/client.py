"""Связь экрана со Сборщиком: WebSocket в отдельном потоке, переподключение раз в 2 с.

Сообщения складываются в очередь; окно Qt забирает их в своём потоке.
С --demo в этом же потоке поднимается встроенный Сборщик с демо-потоком.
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
    def __init__(self, url: str, demo: str | None = None) -> None:
        self.url = url
        self.demo = demo
        self.inbox: queue.Queue = queue.Queue()
        self._thread = threading.Thread(target=self._run, name="collector-client", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def _run(self) -> None:
        asyncio.run(self._main())

    async def _main(self) -> None:
        if self.demo:
            self.url = await self._start_demo(self.demo)
        while True:
            try:
                async with websockets.connect(self.url, open_timeout=3, max_size=8 * 1024 * 1024) as ws:
                    log.info("connected to %s", self.url)
                    self.inbox.put({"type": "_connected", "value": True})
                    async for raw in ws:
                        try:
                            self.inbox.put(json.loads(raw))
                        except ValueError:
                            continue
            except (OSError, asyncio.TimeoutError, websockets.exceptions.WebSocketException) as e:
                log.debug("collector %s: %s", self.url, e)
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
