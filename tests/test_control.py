"""Контроллер ↔ Экран: автопоиск, состояние экрана, команды (без Qt, по настоящей сети 127.0.0.1)."""
import asyncio
import socket
import time

from limit_arena.control.core import ControlCore
from limit_arena.net import discovery
from limit_arena.screen.client import CollectorClient


def free_udp_port() -> int:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def wait(cond, timeout=8.0):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False


def test_discovery_roundtrip():
    port = free_udp_port()

    async def go():
        lst = discovery.Listener(port)
        await lst.start()
        task = asyncio.ensure_future(discovery.announce_forever(
            lambda: {"role": "collector", "id": "Сектор 1:8101", "name": "Сектор 1", "kind": "field", "port": 8101},
            port=port, targets=("127.0.0.1",), every=0.1))
        for _ in range(50):
            await asyncio.sleep(0.05)
            if lst.alive("collector"):
                break
        task.cancel()
        lst.close()
        return lst.alive("collector")

    found = asyncio.run(go())
    assert found and found[0]["name"] == "Сектор 1" and found[0]["port"] == 8101 and found[0]["ip"] == "127.0.0.1"
    assert discovery.decode(b"garbage", ("1.2.3.4", 1)) is None


def test_controller_drives_screen():
    disc = free_udp_port()
    scr = CollectorClient("ws://127.0.0.1:9", control_port=0, discovery_port=disc,
                          info=lambda: {"id": "s1", "name": "Табло сектор 1", "mode": "led"})
    scr.status = {"view": {"mode": "field", "surname": "СУЧКОВА"}, "connected": False}
    scr.start()
    assert wait(lambda: scr.control_port not in (0, None))

    core = ControlCore(discovery_port=disc)
    core.start_thread()
    addr = core.add_manual(f"127.0.0.1:{scr.control_port}")
    assert wait(lambda: core.screens.get(addr, {}).get("online"))
    st = core.screens[addr]
    assert st["name"] == "Табло сектор 1" and st["view"]["surname"] == "СУЧКОВА"

    def control_msgs():
        out = []
        while not scr.inbox.empty():
            m = scr.inbox.get_nowait()
            if m.get("type") == "_control":
                out.append(m)
        return out

    core.show(addr, "winner")
    got = []
    assert wait(lambda: got.extend(control_msgs()) or any(m.get("widget") == "winner" for m in got))
    core.set_collector(addr, "ws://127.0.0.1:8101")
    assert wait(lambda: scr.url == "ws://127.0.0.1:8101")
    scr.status = {"view": {"mode": "winner"}, "connected": True}
    assert wait(lambda: core.screens[addr].get("view", {}).get("mode") == "winner")
    assert core.add_manual("bad:port") is None and core.add_manual("10.0.0.5") == "10.0.0.5:8094"


def test_same_screen_on_two_interfaces_is_one():
    lst = discovery.Listener(0)
    msg = {"limit": 1, "role": "screen", "id": "abc", "name": "Табло", "port": 8094}
    import json
    for ip in ("192.168.0.194", "192.168.5.100", "192.168.0.194", "192.168.5.100"):
        lst._on(discovery.decode(json.dumps(msg).encode(), (ip, 1)))
    alive = lst.alive("screen")
    assert len(alive) == 1 and alive[0]["ip"] == "192.168.0.194" and alive[0]["ips"] == ["192.168.0.194", "192.168.5.100"]


def test_controller_sends_media_and_schedule(tmp_path):
    disc = free_udp_port()
    cache = tmp_path / "cache"
    scr = CollectorClient("ws://127.0.0.1:9", control_port=0, discovery_port=disc, cache_dir=cache,
                          info=lambda: {"id": "s2", "name": "Экран", "mode": "full"})
    scr.status = {"view": {"mode": "idle"}, "connected": False}
    scr.start()
    assert wait(lambda: scr.control_port not in (0, None))
    src = tmp_path / "Промо.png"
    src.write_bytes(b"\x89PNG" + b"0" * 2000)
    core = ControlCore(discovery_port=disc, media_dir=tmp_path / "media", media_port=0)
    core.start_media_server()
    core.start_thread()
    name = core.add_media(str(src))
    assert name == "Промо.png" and core.media_files() == ["Промо.png"]
    addr = core.add_manual(f"127.0.0.1:{scr.control_port}")
    assert wait(lambda: core.screens.get(addr, {}).get("online"))
    core.send_media(addr, name)
    got = []

    def drain():
        while not scr.inbox.empty():
            m = scr.inbox.get_nowait()
            if m.get("type") == "_control":
                got.append(m)
        return got
    assert wait(lambda: any(m.get("widget") == "media" and m.get("text") == name for m in drain()), 8)
    assert (cache / name).read_bytes() == src.read_bytes()
    core.set_group(addr, "Сектора")
    core.set_schedule(addr, [{"at": "12:00", "widget": "text", "text": "Перерыв", "name": ""}])
    assert wait(lambda: any(m.get("cmd") == "schedule" for m in drain())
                and any(m.get("cmd") == "group" and m.get("group") == "Сектора" for m in got))


def test_program_and_prefetch_reach_screen(tmp_path):
    disc = free_udp_port()
    cache = tmp_path / "cache"
    md = tmp_path / "media"
    md.mkdir()
    (md / "Спонсор.png").write_bytes(b"\x89PNG" + b"1" * 500)
    scr = CollectorClient("ws://127.0.0.1:9", control_port=0, discovery_port=disc, cache_dir=cache,
                          info=lambda: {"id": "s3", "name": "Большой", "mode": "full"})
    scr.status = {"view": {"mode": "idle"}, "connected": False}
    scr.start()
    assert wait(lambda: scr.control_port not in (0, None))
    core = ControlCore(discovery_port=disc, media_dir=md, media_port=0)
    core.start_media_server()
    core.start_thread()
    addr = core.add_manual(f"127.0.0.1:{scr.control_port}")
    assert wait(lambda: (cache / "Спонсор.png").exists(), 8)          # заранее, без команды показа
    core.set_program(addr, {"what": "slider", "items": ["Спонсор.png"], "sec": 5},
                     [{"what": "summary", "src": "ws://127.0.0.1:8092", "event_no": "5", "round": "1"}], True)
    got = []

    def drain():
        while not scr.inbox.empty():
            m = scr.inbox.get_nowait()
            if m.get("type") == "_control":
                got.append(m)
        return got
    assert wait(lambda: any(m.get("cmd") == "program" and m["queue"][0]["what"] == "summary" for m in drain()))


def test_copied_screen_folder_on_two_pcs_shows_two_screens():
    lst = discovery.Listener(0)
    base = {"role": "screen", "id": "b79ac29f99d5", "name": "LAPTOP · full", "port": 8094}
    lst._on({**base, "host": "PC-1", "ip": "192.168.0.107"})
    lst._on({**base, "host": "PC-2", "ip": "192.168.0.109"})
    lst._on({**base, "host": "PC-2", "ip": "172.19.0.1"})          # тот же ПК через виртуальный адаптер
    lst._on({**base, "host": "PC-1", "ip": "192.168.0.107", "port": 8100})   # второй экран на PC-1
    ips = sorted((m["ip"], m["port"]) for m in lst.alive("screen"))
    assert ips == [("192.168.0.107", 8094), ("192.168.0.107", 8100), ("192.168.0.109", 8094)]


def test_second_screen_on_same_pc_takes_next_port():
    import socket
    from limit_arena.screen.__main__ import free_port
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("0.0.0.0", 0))
    s.listen()
    busy = s.getsockname()[1]
    assert free_port(busy) != busy
    s.close()


def test_collector_address_prefers_real_lan_over_virtual_adapter():
    lst = discovery.Listener(0)
    base = {"role": "collector", "id": "n:8101", "name": "Сектор 1", "port": 8101, "host": "LAPTOP"}
    lst._on({**base, "ip": "172.19.0.1"})          # WSL / Hyper-V — первым
    lst._on({**base, "ip": "192.168.0.111"})
    lst._on({**base, "ip": "172.19.0.1"})
    assert lst.alive("collector")[0]["ip"] == "192.168.0.111"


def test_screen_switched_from_virtual_to_lan_collector_address():
    from limit_arena.control.core import ControlCore
    core = ControlCore(discovery_port=0)
    sent = []
    core.send = lambda addr, msg: sent.append((addr, msg))
    base = {"role": "collector", "id": "n:8101", "name": "Сектор 1", "port": 8101, "host": "LAPTOP"}
    core.listener._on({**base, "ip": "172.19.0.1"})
    core.listener._on({**base, "ip": "192.168.0.111"})
    core.screens["192.168.0.109:8094"] = {"addr": "192.168.0.109:8094", "online": True, "connected": False,
                                          "collector": "ws://172.19.0.1:8101"}
    core._repair_collectors()
    core._repair_collectors()                              # второй раз не дёргает (раз в 30 с)
    assert sent == [("192.168.0.109:8094", {"cmd": "collector", "url": "ws://192.168.0.111:8101"})]


def test_scan_finds_screen_and_collector_when_broadcast_is_blocked(monkeypatch):
    import json as _json
    import websockets
    from limit_arena.net import discovery as d
    from limit_arena.control.core import ControlCore

    async def screen(ws):
        await ws.send(_json.dumps({"type": "screen", "id": "x1", "name": "h-0"}))
        await asyncio.sleep(0.5)

    async def collector(ws):
        await ws.send(_json.dumps({"type": "snapshot", "node": "Сектор 3", "kind": "field", "data": {}}))
        await asyncio.sleep(0.5)

    async def go():
        s1 = await websockets.serve(screen, "127.0.0.1", 0)
        s2 = await websockets.serve(collector, "127.0.0.1", 0)
        p1, p2 = list(s1.sockets)[0].getsockname()[1], list(s2.sockets)[0].getsockname()[1]
        monkeypatch.setattr(d, "local_ipv4", lambda: ["127.0.0.200"])
        monkeypatch.setattr(d, "ip_rank", lambda ip: 0)
        core = ControlCore(discovery_port=0)
        core.SCAN_SCREEN_PORTS, core.SCAN_COLLECTOR_PORTS = (p1,), (p2,)
        await core._scan_once()
        s1.close(); s2.close()
        return core, p1, p2

    core, p1, p2 = asyncio.run(go())
    assert f"127.0.0.1:{p1}" in core._wanted()
    assert any(c["name"] == "Сектор 3" and c["url"] == f"ws://127.0.0.1:{p2}" for c in core.collectors())


def test_media_on_several_screens_starts_at_same_moment():
    from limit_arena.control.core import ControlCore
    core = ControlCore(discovery_port=0)
    sent = []
    core.send = lambda addr, msg: sent.append((addr, msg))
    core.media_dir.mkdir(parents=True, exist_ok=True)
    (core.media_dir / "v.mp4").write_bytes(b"x")
    core.clock_offset = {"a:1": 0.0, "b:1": 5.0}                    # часы экрана b спешат на 5 с
    core.media_together(["a:1", "b:1"], "v.mp4")
    at = {a: m["at"] for a, m in sent}
    assert abs((at["b:1"] - at["a:1"]) - 5.0) < 1e-6 and sent[0][1]["cmd"] == "media"


def test_screen_cards_reorder_is_remembered(tmp_path, monkeypatch):
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtGui import QGuiApplication
    app = QCoreApplication.instance() or QGuiApplication([])
    QSettings.setDefaultFormat(QSettings.IniFormat)
    QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, str(tmp_path))
    from limit_arena.control.app import ControlBridge
    from limit_arena.control.core import ControlCore
    QSettings("LIMIT", "Controller").remove("screen_order")
    core = ControlCore(discovery_port=0)
    for i, a in enumerate(("a:1", "b:1", "c:1")):
        core.screens[a] = {"addr": a, "id": f"id{i}", "name": a, "online": True}
    b = ControlBridge(core)
    b._poll()
    assert [x["addr"] for x in b._screens] == ["a:1", "b:1", "c:1"]
    b.moveScreen("c:1", -1)
    b.moveScreen("c:1", -1)
    assert [x["addr"] for x in b._screens] == ["c:1", "a:1", "b:1"]
    b2 = ControlBridge(core)                       # после перезапуска — тот же порядок
    b2._poll()
    assert [x["addr"] for x in b2._screens] == ["c:1", "a:1", "b:1"]
    QSettings("LIMIT", "Controller").remove("screen_order")
