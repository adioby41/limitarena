"""Один Сборщик на компьютер: находит программы по подключению и работает за все сразу."""
import asyncio
import socket

from limit_arena.collector import hub as H
from limit_arena.collector.reactime import REQUEST


def free_ports(n):
    socks, out = [], []
    for _ in range(n):
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        socks.append(s)
        out.append(s.getsockname()[1])
    for s in socks:
        s.close()
    return out


class FakeCol:
    def __init__(self, rid):
        self.rid = rid
        self.adopted = []
        self.reactions = []
        self.portal = None
        self.images = None
        self.channels = {}
        self.store = type("S", (), {"close": lambda self: None})()

    async def run(self):
        await asyncio.Event().wait()

    async def adopt(self, channel, reader, writer):
        self.adopted.append(channel)
        self.channels[channel] = type("C", (), {"connected": True})()

    def apply_reaction(self, heat):
        self.reactions.append(heat)


def test_hub_finds_programs(tmp_path, monkeypatch):
    p_fin, p_fin_t, p_s3, p_s3t, nx, rt = free_ports(6)
    monkeypatch.setattr(H, "lynx_ports", lambda: {p_fin: ("finish", 0, "results"), p_fin_t: ("finish", 0, "timer"),
                                                 p_s3: ("field", 3, "results"), p_s3t: ("field", 3, "timer")})
    monkeypatch.setattr(H, "VERILYNX_PORT", free_ports(1)[0])
    monkeypatch.setattr("limit_arena.collector.window.set_status", lambda *a, **k: None)
    made = {}

    def make(rid, kind, n):
        made[rid] = FakeCol(rid)
        return made[rid]

    async def go():
        hub = H.Hub(tmp_path, make_collector=make, idle=0.6, nx_port=nx, rt_port=rt)
        hub.startlists._fetch = lambda url, key, etag: (404, b"", "")
        task = asyncio.ensure_future(hub.run())
        await asyncio.sleep(0.3)
        _, w1 = await asyncio.open_connection("127.0.0.1", p_fin)          # FinishLynx
        _, w2 = await asyncio.open_connection("127.0.0.1", p_s3t)          # FieldLynx сектор 3, таймер
        await asyncio.sleep(0.6)
        assert set(hub.roles) == {"finish", "field:3"}
        assert made["finish"].adopted == ["results"] and made["field:3"].adopted == ["timer"]
        assert "track" in hub.startlists.feeds and "field" in hub.startlists.feeds
        r, w3 = await asyncio.open_connection("127.0.0.1", rt)            # ReacTime
        assert await asyncio.wait_for(r.readexactly(41), 2) == REQUEST
        w3.write(b"\x01RRP\x0230,1,2,60\r\n,5,4,A,B,C,0.140\r\n\x04")
        await asyncio.sleep(0.2)
        assert made["finish"].reactions and made["finish"].reactions[0].key == (30, 1, 2)
        text = hub.found_text()
        assert "FinishLynx" in text and "сектор 3" in text and "ReacTime" in text
        made["field:3"].channels["timer"].connected = False                  # сектор пропал
        await asyncio.sleep(3.5)
        assert "field:3" not in hub.roles and "finish" in hub.roles
        assert p_s3 in hub._detect                                           # порт сектора снова ждёт
        for w in (w1, w2, w3):
            w.close()
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
    asyncio.run(go())


def test_role_ports():
    assert sorted(H.role_ports("finish", 0)) == [2000, 2030, 2031]
    assert sorted(H.role_ports("field", 11)) == [2011, 2051]
    assert H.role_title("field:4") == "FieldLynx · сектор 4"
