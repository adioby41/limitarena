"""Ядро Контроллера (ТЗ п. 2.1, 7): находит Экраны и Сборщики в сети, держит связь с каждым
Экраном и отправляет ему команды. Без Qt — работает в своём потоке asyncio, проверяется тестами.

Экран сам объявляет себя (UDP) и слушает WebSocket; Контроллер подключается к нему,
получает состояние раз в 0,3 с (что показано, к какому Сборщику подключён, кадр для предпросмотра)
и шлёт команды {"cmd": ...}.
"""
from __future__ import annotations

import asyncio
import json
import logging
import threading
import time

import websockets

from ..net.discovery import DISCOVERY_PORT, Listener

log = logging.getLogger("control")
RECONNECT_SEC = 2.0


class ControlCore:
    def __init__(self, discovery_port: int = DISCOVERY_PORT) -> None:
        self.listener = Listener(discovery_port)
        self.screens: dict[str, dict] = {}        # addr -> состояние экрана
        self.manual: set[str] = set()             # адреса, добавленные вручную (ip:порт)
        self._tasks: dict[str, asyncio.Task] = {}
        self._ws: dict[str, object] = {}
        self.loop: asyncio.AbstractEventLoop | None = None
        self.version = 0                          # растёт при любом изменении — окну пора перерисоваться
        self._thread: threading.Thread | None = None

    # ---------- запуск ----------
    def start_thread(self) -> None:
        self._thread = threading.Thread(target=lambda: asyncio.run(self.run()), name="control-core", daemon=True)
        self._thread.start()

    async def run(self) -> None:
        self.loop = asyncio.get_running_loop()
        try:
            await self.listener.start()
        except OSError as e:
            log.warning("автопоиск недоступен (порт %d занят?): %s", self.listener.port, e)
        while True:
            self._sync_connections()
            await asyncio.sleep(0.5)

    # ---------- кто в сети ----------
    def _wanted(self) -> dict[str, dict]:
        out = {}
        for m in self.listener.alive("screen"):
            out[f"{m['ip']}:{m['port']}"] = m
        for addr in self.manual:
            out.setdefault(addr, {"ip": addr.rsplit(":", 1)[0], "port": int(addr.rsplit(":", 1)[1])})
        return out

    def _sync_connections(self) -> None:
        for addr, info in self._wanted().items():
            st = self.screens.setdefault(addr, {"addr": addr, "online": False, "name": info.get("name") or addr})
            for k in ("id", "name", "mode"):
                if info.get(k) and not st.get("online"):
                    st[k] = info[k]
            if addr not in self._tasks or self._tasks[addr].done():
                self._tasks[addr] = asyncio.ensure_future(self._screen_loop(addr))

    def collectors(self) -> list[dict]:
        return [{"name": m.get("name", ""), "kind": m.get("kind", ""), "url": f"ws://{m['ip']}:{m['port']}",
                 "screens": m.get("screens", 0)} for m in self.listener.alive("collector")]

    async def _screen_loop(self, addr: str) -> None:
        url = f"ws://{addr}"
        while addr in self._wanted():
            try:
                async with websockets.connect(url, open_timeout=3, max_size=4 * 1024 * 1024) as ws:
                    self._ws[addr] = ws
                    log.info("screen %s connected", addr)
                    async for raw in ws:
                        try:
                            msg = json.loads(raw)
                        except ValueError:
                            continue
                        if msg.get("type") == "screen":
                            st = self.screens.setdefault(addr, {"addr": addr})
                            st.update(msg, online=True, seen=time.time())
                            self.version += 1
            except (OSError, asyncio.TimeoutError, websockets.exceptions.WebSocketException) as e:
                log.debug("screen %s: %s", addr, e)
            self._ws.pop(addr, None)
            if self.screens.get(addr, {}).get("online"):
                self.screens[addr]["online"] = False
                self.version += 1
            await asyncio.sleep(RECONNECT_SEC)
        self.screens.pop(addr, None)
        self.version += 1

    # ---------- команды (из любого потока) ----------
    def send(self, addr: str, msg: dict) -> None:
        if self.loop is None:
            return
        self.loop.call_soon_threadsafe(lambda: asyncio.ensure_future(self._send(addr, msg)))

    async def _send(self, addr: str, msg: dict) -> None:
        ws = self._ws.get(addr)
        if ws is None:
            log.warning("screen %s offline, command dropped: %s", addr, msg)
            return
        try:
            await ws.send(json.dumps(msg, ensure_ascii=False))
        except websockets.exceptions.WebSocketException:
            pass

    def show(self, addr: str, widget: str, text: str = "") -> None:
        self.send(addr, {"cmd": "show", "widget": widget, "text": text})

    def show_all(self, widget: str, text: str = "") -> None:
        for addr in list(self.screens):
            self.show(addr, widget, text)

    def set_collector(self, addr: str, url: str) -> None:
        self.send(addr, {"cmd": "collector", "url": url})

    def rename(self, addr: str, name: str) -> None:
        self.send(addr, {"cmd": "name", "name": name})

    def add_manual(self, text: str) -> str | None:
        """«192.168.1.20» или «192.168.1.20:8094» -> адрес; ошибка ввода — None."""
        t = text.strip().replace("ws://", "")
        if not t:
            return None
        host, _, port = t.partition(":")
        try:
            port_n = int(port) if port else 8094
        except ValueError:
            return None
        addr = f"{host}:{port_n}"
        self.manual.add(addr)
        return addr

    def snapshot(self) -> list[dict]:
        return sorted(self.screens.values(), key=lambda s: (not s.get("online"), str(s.get("name", ""))))
