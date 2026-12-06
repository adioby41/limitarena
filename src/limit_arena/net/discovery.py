"""Автопоиск в сети (ТЗ п. 2.1): Сборщики и Экраны раз в 2 с шлют короткое UDP-сообщение
на широковещательный адрес, Контроллер их слушает. Без настройки IP.

Сообщение — JSON в одну строку: {"limit": 1, "role": "screen"|"collector", "id": ..., "name": ...,
"port": <порт WebSocket>, ...}. Адрес отправителя берётся из самого UDP-пакета.
"""
from __future__ import annotations

import asyncio
import json
import logging
import socket
import time

log = logging.getLogger("discovery")
DISCOVERY_PORT = 8095
ANNOUNCE_SEC = 2.0
STALE_SEC = 7.0          # не слышно дольше — узел пропал из списка


def encode(info: dict) -> bytes:
    return json.dumps({"limit": 1, **info}, ensure_ascii=False).encode("utf-8")


def decode(data: bytes, addr: tuple) -> dict | None:
    try:
        msg = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None
    if not isinstance(msg, dict) or msg.get("limit") != 1 or msg.get("role") not in ("screen", "collector"):
        return None
    msg["ip"] = addr[0]
    return msg


async def announce_forever(info_fn, port: int = DISCOVERY_PORT, targets=("255.255.255.255",),
                           every: float = ANNOUNCE_SEC) -> None:
    """info_fn() -> dict: что сообщать (вызывается каждый раз, можно менять на ходу)."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    sock.setblocking(False)
    try:
        while True:
            data = encode(info_fn())
            for t in targets:
                try:
                    sock.sendto(data, (t, port))
                except OSError as e:          # нет сети — попробуем позже
                    log.debug("announce to %s: %s", t, e)
            await asyncio.sleep(every)
    finally:
        sock.close()


class _Proto(asyncio.DatagramProtocol):
    def __init__(self, cb) -> None:
        self.cb = cb

    def datagram_received(self, data, addr) -> None:
        msg = decode(data, addr)
        if msg:
            self.cb(msg)


class Listener:
    """Слушает объявления; nodes — {(role, id): msg + "seen"}."""

    def __init__(self, port: int = DISCOVERY_PORT) -> None:
        self.port = port
        self.nodes: dict[tuple[str, str], dict] = {}
        self._transport = None

    def _on(self, msg: dict) -> None:
        """Один узел может слышаться с нескольких адресов (у ноутбука Wi-Fi и кабель, VPN):
        держим первый адрес, пока он жив, — иначе один экран появился бы дважды."""
        now = time.time()
        key = (msg["role"], str(msg.get("id")))
        old = self.nodes.get(key)
        ips = set(old.get("ips", [])) if old else set()
        ips.add(msg["ip"])
        if old and old["ip"] != msg["ip"] and now - old.get("ip_seen", 0) <= STALE_SEC:
            msg["ip"] = old["ip"]
            msg["ip_seen"] = old["ip_seen"]
        else:
            msg["ip_seen"] = now
        msg["ips"] = sorted(ips)
        msg["seen"] = now
        self.nodes[key] = msg

    async def start(self) -> None:
        loop = asyncio.get_running_loop()
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("0.0.0.0", self.port))
        self._transport, _ = await loop.create_datagram_endpoint(lambda: _Proto(self._on), sock=sock)

    def alive(self, role: str, now: float | None = None) -> list[dict]:
        now = time.time() if now is None else now
        return sorted((m for (r, _), m in self.nodes.items() if r == role and now - m["seen"] <= STALE_SEC),
                      key=lambda m: str(m.get("name", "")))

    def close(self) -> None:
        if self._transport:
            self._transport.close()
