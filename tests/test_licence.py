"""Ключ LIMIT Арены: подпись владельца, даты, часы назад, раздача экранам и Сборщикам."""
from datetime import date

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization as ser

from limit_arena import licence
from limit_arena.licence import BadKey, Guard, make, parse

OWNER = Ed25519PrivateKey.generate()
PUB = OWNER.public_key().public_bytes(ser.Encoding.Raw, ser.PublicFormat.Raw)


def test_key_roundtrip_and_tamper():
    code = make(OWNER, date(2026, 12, 22), date(2026, 12, 23), "Рождественские старты")
    lic = parse(f"вот ключ:\n{code.lower()}\n", PUB)
    assert (lic.start, lic.end, lic.label) == (date(2026, 12, 22), date(2026, 12, 23), "Рождественские старты")
    body = code.replace("-", "")
    forged = make(Ed25519PrivateKey.generate(), date(2026, 1, 1), date(2030, 1, 1), "чужой")
    with pytest.raises(BadKey):
        parse(forged, PUB)
    with pytest.raises(BadKey):
        parse(code[:-10], PUB)
    with pytest.raises(BadKey):
        parse("пароль", PUB)
    assert body


def test_guard_dates_and_clock_back(tmp_path):
    g = Guard(tmp_path, PUB)
    assert not g.check(date(2026, 12, 22)) and g.error == "Нет ключа"
    code = make(OWNER, date(2026, 12, 21), date(2026, 12, 27), "Неделя 52")
    assert not g.apply(code, today=date(2026, 12, 28))          # уже закончился — не сохраняется
    assert not (tmp_path / "limit.key").exists()
    assert g.apply(code, today=date(2026, 12, 23))
    g2 = Guard(tmp_path, PUB)                                     # перезапуск: ключ из файла
    assert g2.check(date(2026, 12, 24))
    assert not g2.check(date(2026, 12, 22)) and "отстают" in g2.error
    assert not g2.check(date(2026, 12, 28)) and "закончился" in g2.error


def test_real_public_key_is_set():
    assert licence.PUBLIC_KEY != bytes(32) and len(licence.PUBLIC_KEY) == 32


def test_year_keys_cover_every_week(tmp_path, monkeypatch):
    from limit_arena import keys
    monkeypatch.setattr(licence, "PUBLIC_KEY", PUB)
    rows = keys.year_keys(OWNER, 2027)
    assert rows[0][1] == date(2026, 12, 28) and rows[-1][2] >= date(2027, 12, 31)
    assert all(b - a == (rows[0][2] - rows[0][1]) for _, a, b, _ in rows)
    assert parse(rows[10][3]).label == "Неделя 11 2027"
    assert keys.start_key(OWNER, date(2027, 3, 11), date(2027, 3, 15), "Матчевая встреча")


def test_controller_hands_key_to_locked_screen_and_collector():
    import asyncio
    import json
    import websockets
    from limit_arena.control.core import ControlCore

    got = {}

    async def screen(ws):
        await ws.send(json.dumps({"type": "screen", "locked": True}))
        got["screen"] = json.loads(await asyncio.wait_for(ws.recv(), 3))

    async def collector(ws):
        await ws.send(json.dumps({"type": "locked", "node": "Сектор 1"}))
        got["collector"] = json.loads(await asyncio.wait_for(ws.recv(), 3))

    async def go():
        core = ControlCore(discovery_port=0)
        core.licence_code = "LIMIT-KEY"
        s1 = await websockets.serve(screen, "127.0.0.1", 0)
        s2 = await websockets.serve(collector, "127.0.0.1", 0)
        p1, p2 = list(s1.sockets)[0].getsockname()[1], list(s2.sockets)[0].getsockname()[1]
        addr = f"127.0.0.1:{p1}"
        core.manual_screens = {addr} if hasattr(core, "manual_screens") else None
        core._wanted = lambda: {addr: {}}
        t1 = asyncio.ensure_future(core._screen_loop(addr))
        t2 = asyncio.ensure_future(core._collector_loop(f"ws://127.0.0.1:{p2}"))
        for _ in range(50):
            if len(got) == 2:
                break
            await asyncio.sleep(0.1)
        t1.cancel(); t2.cancel()
        s1.close(); s2.close()

    asyncio.run(go())
    assert got["screen"] == {"cmd": "licence", "code": "LIMIT-KEY"}
    assert got["collector"] == {"type": "licence", "code": "LIMIT-KEY"}


def test_locked_controller_sends_nothing_but_key():
    from limit_arena.control.core import ControlCore
    core = ControlCore(discovery_port=0)
    sent = []
    core.loop = type("L", (), {"call_soon_threadsafe": lambda self, f: sent.append(1)})()
    core.locked = True
    core.send("a:1", {"cmd": "show", "widget": "winner"})
    core.send("a:1", {"cmd": "licence", "code": "x"})
    assert sent == [1]


def test_phone_enters_key_when_controller_locked(tmp_path):
    from limit_arena.control.core import ControlCore
    from limit_arena.control.web import WebRemote
    core = ControlCore(discovery_port=0)
    core.locked = True
    w = WebRemote(core, port=0, code="1111")
    w.guard = Guard(tmp_path, PUB)
    assert w.state() == {"locked": True, "reason": ""} or w.state()["locked"]
    assert w.command({"a": "show", "w": "winner"})["ok"] is False
    r = w.command({"a": "key", "code": "LIMIT-AAAA"})
    assert r["ok"] is False and r["error"]
    code = make(OWNER, date.today(), date.today(), "Сегодня")
    assert w.command({"a": "key", "code": code})["ok"] is True
    assert Guard(tmp_path, PUB).check()


def test_queue_status_and_skip():
    from limit_arena.control.core import queue_status
    from limit_arena.screen.program import Program
    q = [{"what": "summary", "title": "Бег 60 · общая"}, {"what": "field", "title": "Высота · итоги"}]
    assert queue_status({"program": {"queue": []}})["state"] == "none"
    assert queue_status({"origin": "queue", "program": {"queue": q, "pos": 0}})["text"] == "Очередь 1/2 · Бег 60 · общая"
    w = queue_status({"origin": "live", "busy": True, "program": {"queue": q, "pos": 1, "wait": "busy"}})
    assert w["state"] == "wait" and "конца вида" in w["text"] and "2/2" in w["text"]
    assert queue_status({"program": {"queue": q, "pos": 0, "paused": True}})["state"] == "pause"
    assert queue_status({"program": {"queue": q, "pos": -1}})["state"] == "done"
    p = Program(items=[{"what": "text", "text": "a"}, {"what": "text", "text": "b"}])
    render = lambda it: {"mode": "text", "text": it.get("text")}
    assert p.current(0, False, render)[0]["text"] == "a"
    p.skip()
    assert p.current(1, False, render)[0]["text"] == "b"
    p.current(2, True, render)
    assert p.state()["wait"] == "busy"
