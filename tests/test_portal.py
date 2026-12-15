"""Отправка на портал БФЛА: очередь на диске, порядок seq, ack, обрыв связи, ошибки ключа."""
import asyncio
import base64
import json
import logging
import time

import pytest

from limit_arena.collector import portal as P
from limit_arena.collector.app import Collector, Config

KEY = "BFLA-12-abcdefghijklmnopqrstuvwxyz012345"


class FakePortal:
    """Приёмник /ws/lynx-ingest/: welcome с last, ack на каждый кусок, защита от повторов по seq."""

    def __init__(self, error=None, last=None):
        self.error, self.last = error, dict(last or {})
        self.got: dict[str, list[int]] = {}
        self.data: dict[str, bytes] = {}
        self.auth = []
        self.hellos = []
        self.conns = []

    async def handler(self, ws):
        self.conns.append(ws)
        self.auth.append(ws.request.headers.get("Authorization"))
        hello = json.loads(await ws.recv())
        self.hellos.append(hello)
        if self.error:
            await ws.send(json.dumps({"t": "error", "code": self.error}))
            await ws.close()
            return
        await ws.send(json.dumps({"t": "welcome", "competition": "Тест", "last": self.last}))
        async for raw in ws:
            m = json.loads(raw)
            k = f"{m['ch']}:{m['nb']}" if m.get("nb") else m["ch"]
            if m["seq"] <= self.last.get(k, 0):
                continue                                   # повтор — не принимаем второй раз
            self.got.setdefault(k, []).append(m["seq"])
            self.data[k] = self.data.get(k, b"") + base64.b64decode(m["b64"])
            self.last[k] = m["seq"]
            await ws.send(json.dumps({"t": "ack", "ch": m["ch"], "nb": m.get("nb"), "seq": m["seq"]}))

    async def start(self):
        from websockets.asyncio.server import serve
        self.srv = await serve(self.handler, "127.0.0.1", 0)
        self.port = list(self.srv.sockets)[0].getsockname()[1]
        return f"ws://127.0.0.1:{self.port}/ws/lynx-ingest/"

    async def drop_all(self):
        for ws in list(self.conns):
            await ws.close()


def link(tmp_path, url, channels=(("field", 1), ("field_board", 1)), key=KEY):
    if key:
        P.save_confirm(tmp_path, key)                # ключ подтверждён сегодня (Контроллер «ОК»)
    return P.PortalLink(tmp_path, key, "Сектор 1", list(channels), url=url, insecure_for_tests=True)


async def until(cond, sec=5.0):
    t = time.time()
    while not cond():
        if time.time() - t > sec:
            raise AssertionError("не дождались")
        await asyncio.sleep(0.02)


def test_only_wss(tmp_path):
    with pytest.raises(ValueError):
        P.PortalLink(tmp_path, KEY, "x", [("finish", None)], url="ws://portal.bfla.eu/ws/lynx-ingest/")


def test_outbox_seq_survives_restart_and_splits_64k(tmp_path):
    ob = P.Outbox(tmp_path / "o.db")
    assert ob.add("field", 1, b"a" * (P.CHUNK * 2 + 10), time.time()) == [1, 2, 3]
    ob.ack("field", 1, 3)
    ob.close()
    ob = P.Outbox(tmp_path / "o.db")
    assert ob.add("field", 1, b"b", time.time()) == [4]          # seq не сбрасывается
    assert ob.add("finish", None, b"c", time.time()) == [1]      # каналы независимы


def test_sends_in_order_with_auth_and_acks(tmp_path):
    async def go():
        fp = FakePortal()
        url = await fp.start()
        L = link(tmp_path, url)
        task = asyncio.ensure_future(L.run())
        for i in range(30):
            L.enqueue("field", 1, f"chunk{i};".encode())
        await until(lambda: fp.got.get("field:1") and len(fp.got["field:1"]) == 30)
        await until(lambda: L.outbox.count() == 0)
        task.cancel()
        assert fp.got["field:1"] == list(range(1, 31))
        assert fp.auth[0] == f"Bearer {KEY}"
        assert fp.hellos[0]["channels"] == [{"ch": "field", "nb": 1}, {"ch": "field_board", "nb": 1}]
        assert fp.data["field:1"] == b"".join(f"chunk{i};".encode() for i in range(30))
        assert L.status()["state"] == "live"
    asyncio.run(go())


def test_outage_resumes_without_gaps_or_repeats_board_stale_dropped(tmp_path):
    async def go():
        fp = FakePortal()
        url = await fp.start()
        L = link(tmp_path, url)
        task = asyncio.ensure_future(L.run())
        L.enqueue("field", 1, b"r1")
        await until(lambda: fp.got.get("field:1") == [1])
        fp.srv.close()                                       # портал недоступен
        await fp.drop_all()
        await fp.srv.wait_closed()
        await until(lambda: L.state != "live")
        for i in range(2, 6):
            L.enqueue("field", 1, f"r{i}".encode())
        L.enqueue("field_board", 1, b"old timer", at=time.time() - 60)     # табло устарело
        assert L.status()["queue"] >= 5
        from websockets.asyncio.server import serve
        fp.srv = await serve(fp.handler, "127.0.0.1", fp.port)            # связь вернулась
        await until(lambda: fp.got.get("field:1") == [1, 2, 3, 4, 5], sec=10)
        await until(lambda: L.outbox.count() == 0)
        task.cancel()
        assert "field_board:1" not in fp.got                 # старое табло не «проигрывается»
        assert fp.data["field:1"] == b"r1r2r3r4r5"
    asyncio.run(go())


def test_restart_continues_after_portal_last(tmp_path):
    async def go():
        fp = FakePortal(last={"field:1": 2})
        url = await fp.start()
        L = link(tmp_path, url)
        for i in range(1, 5):
            L.enqueue("field", 1, f"x{i}".encode())          # 1..4 в очереди, портал уже принял 1..2
        task = asyncio.ensure_future(L.run())
        await until(lambda: L.outbox.count() == 0)
        task.cancel()
        assert fp.got["field:1"] == [3, 4]
    asyncio.run(go())


def test_bad_key_stops_and_queues(tmp_path, caplog):
    async def go():
        fp = FakePortal(error="bad_key")
        url = await fp.start()
        L = link(tmp_path, url)
        task = asyncio.ensure_future(L.run())
        L.enqueue("field", 1, b"keep me")
        await until(lambda: L.state == "error")
        await asyncio.sleep(2.5)
        task.cancel()
        assert len(fp.hellos) == 1                           # не переподключается
        st = L.status()
        assert st["text"] == "Ключ портала не подходит" and st["level"] == "red" and st["queue"] == 1
    caplog.set_level(logging.INFO)
    asyncio.run(go())
    assert KEY not in caplog.text and KEY[:8] in P.mask(KEY)


def test_collector_feeds_portal_channels(tmp_path):
    col = Collector(Config(home=tmp_path, kind="finish", raw=False, announce=False))
    col.portal = link(tmp_path, "ws://127.0.0.1:1/", channels=col.portal_channels())
    col.feed("results", b"hello")
    col.feed("timer", b"12.3")
    assert col.portal.outbox.pending("finish", None, 0, 10)[0][2] == b"hello"
    assert col.portal.outbox.pending("finish_board", None, 0, 10)[0][2] == b"12.3"
    col.store.close()


def test_field_without_sector_sends_nothing(tmp_path):
    col = Collector(Config(home=tmp_path, kind="field", raw=False, announce=False))
    assert col.portal_channels() == []
    col.store.close()
    col = Collector(Config(home=tmp_path / "r", kind="reaction", raw=False, announce=False))
    col.portal = link(tmp_path / "r", "ws://127.0.0.1:1/", channels=col.portal_channels())
    assert col.feed("reaction", b"RIF;1;0.143") == []
    assert col.portal.outbox.count() == 1
    col.store.close()


def test_controller_hands_portal_key_to_collector(tmp_path):
    """Ключ вводится один раз в Контроллере — Сборщик получает его при подключении и запоминает."""
    async def go():
        from limit_arena.control.core import ControlCore
        col = Collector(Config(home=tmp_path, kind="finish", raw=False, announce=False, ws_port=0))
        col.portal = P.PortalLink(tmp_path, "", "Фотофиниш", col.portal_channels(), url="ws://127.0.0.1:1/",
                                  insecure_for_tests=True)
        import websockets
        srv = await websockets.serve(col._ws_handler, "127.0.0.1", 0)
        port = list(srv.sockets)[0].getsockname()[1]
        core = ControlCore(discovery_port=0)
        core.loop = asyncio.get_running_loop()
        core.portal_key = KEY                                     # открыли Контроллер со старым ключом
        core.manual_collectors.add(f"ws://127.0.0.1:{port}")
        core._sync_collectors()
        await asyncio.sleep(0.5)
        assert col.portal.key == ""                               # до «ОК» ключ не раздаётся
        core.set_portal_key(KEY, confirmed=True)                  # «ОК — работаем с ним»
        await until(lambda: col.portal.key == KEY)
        assert P.load_key(tmp_path) == KEY and col.portal.confirmed
        core.set_portal_key("BFLA-12-second")
        await until(lambda: col.portal.key == "BFLA-12-second")
        for t in core._col_tasks.values():
            t.cancel()
        srv.close()
        col.store.close()
    asyncio.run(go())


def test_collectors_share_key_without_controller(tmp_path, monkeypatch):
    """Нет Контроллера: ключ ввели в одном Сборщике — второй берёт его сам по объявлению в сети."""
    async def go():
        import websockets
        a_home, b_home = tmp_path / "a", tmp_path / "b"
        a = Collector(Config(home=a_home, kind="finish", raw=False, announce=False))
        P.save_key(a_home, KEY)
        a.portal = P.PortalLink(a_home, KEY, "Фотофиниш", a.portal_channels(), url="ws://127.0.0.1:1/", insecure_for_tests=True)
        srv = await websockets.serve(a._ws_handler, "127.0.0.1", 0)
        port = list(srv.sockets)[0].getsockname()[1]
        b = Collector(Config(home=b_home, kind="field", sector=2, raw=False, announce=False))
        b.portal = P.PortalLink(b_home, "", "Сектор 2", b.portal_channels(), url="ws://127.0.0.1:1/", insecure_for_tests=True)

        class FakeListener:
            async def start(self): pass
            def close(self): pass
            def alive(self, role):
                return [{"id": "a:1", "name": "Фотофиниш", "ip": "127.0.0.1", "port": port,
                         "pk": P.fingerprint(KEY), "pkt": a.portal.key_at}]
        import limit_arena.net.discovery as D
        monkeypatch.setattr(D, "Listener", FakeListener)
        t = asyncio.ensure_future(b._portal_peers(every=0.1))
        await until(lambda: b.portal.key == KEY)
        t.cancel()
        srv.close()
        assert P.load_key(b_home) == KEY
        a.store.close(); b.store.close()
    asyncio.run(go())


def test_uplink_gives_screens_nothing(tmp_path):
    """«LIMIT Портал»: экраны и Контроллер от него данных не получают (поэтому без ключа LIMIT)."""
    async def go():
        import websockets
        col = Collector(Config(home=tmp_path, kind="finish", raw=False, announce=False, uplink=True))
        P.save_key(tmp_path, KEY)
        col.portal = P.PortalLink(tmp_path, KEY, "Фотофиниш", col.portal_channels(), url="ws://127.0.0.1:1/",
                                  insecure_for_tests=True)
        srv = await websockets.serve(col._ws_handler, "127.0.0.1", 0)
        port = list(srv.sockets)[0].getsockname()[1]
        async with websockets.connect(f"ws://127.0.0.1:{port}") as ws:
            await ws.send(json.dumps({"type": "snapshot"}))
            with pytest.raises(asyncio.TimeoutError):
                await asyncio.wait_for(ws.recv(), 0.5)          # ни снимка, ни данных
            await ws.send(json.dumps({"type": "portal_key_req"}))
            r = json.loads(await asyncio.wait_for(ws.recv(), 2))
            assert r["type"] == "portal_key"
        col.feed("results", b"x")
        assert col.clients == set() and col.portal.outbox.count() == 1
        srv.close()
        col.store.close()
    asyncio.run(go())


def test_channel_busy_shows_red_and_retries(tmp_path):
    """Второй ноутбук с тем же каналом: портал отвечает channel_busy — красное сообщение, данные копятся, повтор."""
    async def go():
        fp = FakePortal(error="channel_busy")
        orig = fp.handler

        async def handler(ws):
            fp.error_extra = True
            fp.conns.append(ws)
            fp.hellos.append(json.loads(await ws.recv()))
            await ws.send(json.dumps({"t": "error", "code": "channel_busy", "ch": "field", "nb": 1, "by": "Ноутбук А"}))
            await ws.close()
        fp.handler = handler
        url = await fp.start()
        L = link(tmp_path, url)
        P.RETRY["channel_busy"] = 0.3
        task = asyncio.ensure_future(L.run())
        L.enqueue("field", 1, b"keep")
        await until(lambda: len(fp.hellos) >= 2)            # повторяет попытку
        task.cancel()
        st = L.status()
        assert st["level"] == "red" and "Сектор 1 уже передаёт другой ноутбук («Ноутбук А»)" in st["text"]
        assert st["queue"] == 1
        P.RETRY["channel_busy"] = 30.0
    asyncio.run(go())


def test_queue_counts_only_this_run_channels(tmp_path):
    from limit_arena.collector.portal import Outbox
    ob = Outbox(tmp_path / "o.db")
    ob.add("field", 1, b"x", 1.0)
    ob.add("field_board", 1, b"y", 1.0)
    ob.add("finish", None, b"z", 1.0)
    assert ob.count() == 3
    assert ob.count(channels=[("finish", None), ("finish_board", None)]) == 1
    assert ob.count(channels=[("field", 1), ("field_board", 1)]) == 2


def test_new_key_reconnects_with_new_authorization(tmp_path):
    """Портал читает ключ только при подключении: новый ключ — закрыть соединение и войти заново."""
    import asyncio, json
    import websockets
    from limit_arena.collector import portal as P
    seen = []

    async def main():
        async def handler(ws):
            seen.append(ws.request.headers.get("Authorization"))
            await ws.recv()
            await ws.send(json.dumps({"t": "welcome", "competition": "c", "last": {}}))
            async for _ in ws:
                pass
        srv = await websockets.serve(handler, "127.0.0.1", 0)
        port = srv.sockets[0].getsockname()[1]
        P.save_confirm(tmp_path, "BFLA-TEST-old")
        link = P.PortalLink(tmp_path, "BFLA-TEST-old", "n", [("finish", None)],
                            url=f"ws://127.0.0.1:{port}/ws/lynx-ingest/", insecure_for_tests=True)
        task = asyncio.ensure_future(link.run())
        for _ in range(50):
            await asyncio.sleep(0.05)
            if link.state == "live":
                break
        link.set_key("BFLA-41-newkeynewkeynewkey", confirmed=True)
        for _ in range(60):
            await asyncio.sleep(0.05)
            if len(seen) >= 2 and link.state == "live":
                break
        task.cancel()
        srv.close()

    asyncio.run(main())
    assert seen[0] == "Bearer BFLA-TEST-old"
    assert seen[-1] == "Bearer BFLA-41-newkeynewkeynewkey"


def test_unconfirmed_key_waits_and_queues(tmp_path):
    """Старый ключ в Контроллере: без подтверждения сегодня ничего не уходит, данные ждут в очереди."""
    async def go():
        srv = FakePortal()
        url = await srv.start()
        P.save_confirm(tmp_path, "BFLA-1-other")                  # подтверждён другой ключ
        lk = P.PortalLink(tmp_path, KEY, "Сектор 1", [("field", 1)], url=url, insecure_for_tests=True)
        task = asyncio.ensure_future(lk.run())
        lk.enqueue("field", 1, b"abc")
        await asyncio.sleep(0.4)
        assert lk.state == "wait" and not srv.conns and "подтверждения" in lk.status()["text"]
        lk.confirm()
        await until(lambda: lk.state == "live")
        task.cancel()
    asyncio.run(go())


def test_confirm_is_for_today_only(tmp_path, monkeypatch):
    P.save_confirm(tmp_path, KEY)
    assert P.is_confirmed(tmp_path, KEY) and not P.is_confirmed(tmp_path, "BFLA-2-x")
    monkeypatch.setattr(P, "today", lambda: "2099-01-01")
    assert not P.is_confirmed(tmp_path, KEY)
