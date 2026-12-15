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
    return json.dumps({"limit": 1, "host": socket.gethostname(), **info}, ensure_ascii=False).encode("utf-8")


def decode(data: bytes, addr: tuple) -> dict | None:
    try:
        msg = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None
    if not isinstance(msg, dict) or msg.get("limit") != 1 or msg.get("role") not in ("screen", "collector"):
        return None
    msg["ip"] = addr[0]
    return msg


def local_ipv4() -> list[str]:
    """IPv4 этого компьютера (кроме 127.x): Wi-Fi, кабель, виртуальные адаптеры."""
    ips = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except OSError:
        pass
    try:                                       # адрес «в сторону интернета» — основной адаптер
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        ips.add(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    return sorted(ip for ip in ips if not ip.startswith("127."))


def _sockets() -> list[tuple[str, socket.socket]]:
    """Свой сокет на каждый адаптер: Windows шлёт 255.255.255.255 только через один
    (часто виртуальный, WSL/Hyper-V) — и экраны в настоящей сети не слышат друг друга."""
    out = []
    for ip in local_ipv4() + [""]:
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            s.setblocking(False)
            if ip:
                s.bind((ip, 0))
            out.append((ip, s))
        except OSError:
            pass
    return out


async def announce_forever(info_fn, port: int = DISCOVERY_PORT, targets=("255.255.255.255",),
                           every: float = ANNOUNCE_SEC) -> None:
    """info_fn() -> dict: что сообщать (вызывается каждый раз, можно менять на ходу).
    Шлём через каждый сетевой адаптер: общий broadcast и broadcast его подсети /24."""
    socks, made = [], 0.0
    try:
        while True:
            if time.time() - made > 60:            # адаптеры меняются (подключили кабель, Wi-Fi)
                for _, s in socks:
                    s.close()
                socks, made = _sockets(), time.time()
            try:
                data = encode(info_fn())
            except Exception:                      # сбой в сборе сведений не должен ронять программу
                log.exception("announce")
                await asyncio.sleep(every)
                continue
            for ip, s in socks:
                # адресные цели (127.0.0.1, IP Контроллера) — одним общим сокетом; broadcast — через каждый адаптер
                dests = [t for t in targets if not ip or t == "255.255.255.255"]
                if ip and "255.255.255.255" in targets:
                    dests.append(ip.rsplit(".", 1)[0] + ".255")
                for t in dests:
                    try:
                        s.sendto(data, (t, port))
                    except OSError as e:          # нет сети — попробуем позже
                        log.debug("announce %s -> %s: %s", ip or "*", t, e)
            await asyncio.sleep(every)
    finally:
        for _, s in socks:
            s.close()


def ip_rank(ip: str) -> int:
    """Чем меньше, тем лучше адрес для других компьютеров сети."""
    try:
        a, b = (int(x) for x in ip.split(".")[:2])
    except ValueError:
        return 9
    if a == 192 and b == 168 or a == 10:
        return 0
    if a == 172 and 16 <= b <= 31:
        return 2                      # часто виртуальный адаптер (WSL, Hyper-V, Docker)
    if a == 127:
        return 5
    if a == 169 and b == 254:
        return 4
    return 1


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
        # копия папки на другом ПК может унести тот же id — различаем ещё по компьютеру и порту
        key = (msg["role"], f'{msg.get("id")}|{msg.get("host", "")}|{msg.get("port", "")}')
        old = self.nodes.get(key)
        ips = set(old.get("ips", [])) if old else set()
        ips.add(msg["ip"])
        # держим лучший адрес: настоящая сеть (192.168.x, 10.x) лучше виртуальных адаптеров
        # WSL/Hyper-V (172.16–31.x) — до них другие компьютеры не достучатся
        if old and old["ip"] != msg["ip"] and now - old.get("ip_seen", 0) <= STALE_SEC \
                and ip_rank(old["ip"]) <= ip_rank(msg["ip"]):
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
