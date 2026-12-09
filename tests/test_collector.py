import asyncio
import datetime as dt
import json
import os
import time

import websockets

from limit_arena.collector import demo, event_types
from limit_arena.collector.__main__ import parse_replay
from limit_arena.collector.app import Collector, Config
from limit_arena.collector.rawlog import RawWriter, read_records
from limit_arena.collector.store import Store, cleanup_old, day_file, reset, restore


def page(mark, att=1, bib="154", wind="+0.5", official="UNOFFICIAL", name="Прыжок в длину"):
    return demo.results_page(official, name, 12, 1, 1,
                             [("", att, bib, "ДЕМИДИК Д.", "Гродно", mark, wind)]).encode("utf-16le")


def make(tmp_path, **kw):
    return Collector(Config(home=tmp_path, raw=False, **kw))


def test_attempt_written_atomically_and_corrected(tmp_path):
    c = make(tmp_path)
    c.feed("results", page(""))                       # вызов спортсмена
    assert c.store.counts()["attempts"] == 0
    assert c.state.current["bib"] == "154"
    c.feed("results", page("7.10", wind="+2.4"))
    c.feed("results", page("7.18", wind="+1.1"))       # исправление той же попытки
    (a,) = c.store.snapshot()["attempts"]
    assert (a["attempt"], a["mark"], a["wind"]) == (1, "7.18", "+1.1")


def test_subtypes(tmp_path):
    w = event_types.load_words(None)
    assert event_types.by_name("Прыжок с шестом", w) == "jump_v"
    assert event_types.by_name("Тройной прыжок", w) == "jump_h"
    assert event_types.by_name("Метание молота", w) == "throw"
    assert event_types.by_name("Long Jump Men", w) == "jump_h"
    assert event_types.by_marks(["1.00 XO"], [""]) == "jump_v"
    assert event_types.by_marks(["6.25"], ["NW"]) == "throw"       # NW — ветра нет
    assert event_types.parse_vertical("1.05 ---") == ("1.05", "---")
    assert event_types.parse_vertical("1.00") == ("1.00", "")
    c = make(tmp_path)
    c.feed("results", page("7.10", name="Вид 5"))       # неизвестное имя -> по ветру
    assert c.store.snapshot()["events"][0]["subtype"] == "jump_h"
    c.store.set_subtype(("12", "1", "1"), "throw")      # ручное переопределение держится
    c.feed("results", page("7.20", att=2, name="Длина"))
    assert c.store.snapshot()["events"][0]["subtype"] == "throw"


def test_full_demo_counts(tmp_path):
    c = make(tmp_path)
    for s in demo.scenario(fast=True):
        c.feed(s.channel, s.data)
    snap = c.store.snapshot()
    lj = [a for a in snap["attempts"] if a["event_no"] == "12"]
    assert len(lj) == 9
    best = {a["bib"]: a["best"] for a in snap["athletes"] if a["event_no"] == "12"}
    assert best["154"] == "7.82"
    ev = {e["event_no"]: e for e in snap["events"]}
    assert ev["12"]["official"] == 1 and ev["15"]["subtype"] == "throw" and ev["20"]["subtype"] == "jump_v"
    assert c.state.timer == "0"                      # как в FieldLynx: 0 — таймер остановлен


def test_restart_keeps_data(tmp_path):
    c = make(tmp_path)
    c.feed("results", page("7.10"))
    c.store.close()
    c2 = make(tmp_path)
    assert c2.store.counts()["attempts"] == 1


def test_reset_archive_and_restore(tmp_path):
    s = Store(day_file(tmp_path / "data"))
    s.upsert_attempt("12", "1", "154", 1, "7.10", "", False)
    s, saved = reset(s, archive=True)
    assert saved.exists() and s.counts()["attempts"] == 0
    s = restore(s, saved)
    assert s.counts()["attempts"] == 1


def test_cleanup(tmp_path):
    d = tmp_path / "data"
    d.mkdir()
    today = dt.date(2026, 12, 6)
    for day in ("2026-11-01", "2026-11-30", "2026-12-06"):
        (d / f"{day}.sqlite").write_text("x")
    removed = cleanup_old([d], 14, today)
    assert [f.name for f in removed] == ["2026-11-01.sqlite"]
    assert cleanup_old([d], None, today) == []


def test_raw_roundtrip_and_bin(tmp_path):
    w = RawWriter(tmp_path, "Сектор 1", "results")
    w.write(b"abc"); time.sleep(0.01); w.write(b"de")
    w.close()
    recs = list(read_records(w.path))
    assert [r[1] for r in recs] == [b"abc", b"de"] and recs[1][0] > 0
    b = tmp_path / "x.bin"
    b.write_bytes(b"z" * 1000)
    assert b"".join(r[1] for r in read_records(b)) == b"z" * 1000


def test_parse_replay():
    assert parse_replay("rec.raw:4") == (parse_replay("rec.raw")[0], 4.0)
    p, s = parse_replay(r"C:\logs\rec.raw")
    assert s == 1.0 and str(p).endswith("rec.raw")


async def test_end_to_end_network(tmp_path):
    """Фальшивый FieldLynx слушает 1956/1955 -> Сборщик подключается -> экран по WS."""
    steps = list(demo.scenario(fast=True))
    ready = {"results": asyncio.Event(), "timer": asyncio.Event()}
    writers = {}

    async def fake(channel, reader, writer):
        writers[channel] = writer
        ready[channel].set()

    srv_r = await asyncio.start_server(lambda r, w: fake("results", r, w), "127.0.0.1", 0)
    srv_t = await asyncio.start_server(lambda r, w: fake("timer", r, w), "127.0.0.1", 0)
    pr, pt = srv_r.sockets[0].getsockname()[1], srv_t.sockets[0].getsockname()[1]
    cfg = Config(home=tmp_path, raw=True, results_port=pr, timer_port=pt,
                 ws_host="127.0.0.1", ws_port=0, reconnect=0.1)
    col = Collector(cfg)
    ws_srv = await websockets.serve(col._ws_handler, "127.0.0.1", 0)
    wsp = ws_srv.sockets[0].getsockname()[1] if hasattr(ws_srv, "sockets") else list(ws_srv.server.sockets)[0].getsockname()[1]
    tasks = [asyncio.create_task(col._connect_loop("results", pr)),
             asyncio.create_task(col._connect_loop("timer", pt))]
    await asyncio.wait_for(asyncio.gather(ready["results"].wait(), ready["timer"].wait()), 5)

    async with websockets.connect(f"ws://127.0.0.1:{wsp}") as ws:
        first = json.loads(await ws.recv())
        assert first["type"] == "snapshot" and first["data"]["attempts"] == []
        for s in steps:
            w = writers[s.channel]
            data = s.data
            for i in range(0, len(data), 7):             # рваная доставка по TCP
                w.write(data[i:i + 7])
            await w.drain()
        got_attempts = 0
        deadline = time.time() + 5
        while time.time() < deadline and got_attempts < 9:
            msg = json.loads(await asyncio.wait_for(ws.recv(), 5))
            for it in msg.get("items", []):
                if it["type"] == "attempt" and it["key"][0] == "12":
                    got_attempts += 1
        assert got_attempts >= 9
        await ws.send(json.dumps({"type": "snapshot"}))
        while True:
            msg = json.loads(await asyncio.wait_for(ws.recv(), 5))
            if msg["type"] == "snapshot":
                break
        assert len([a for a in msg["data"]["attempts"] if a["event_no"] == "12"]) == 9

    raws = list((tmp_path / "logs" / "raw").glob("*.raw"))
    assert len(raws) == 2                                # сырая запись обоих каналов
    for t in tasks:
        t.cancel()
    ws_srv.close(); srv_r.close(); srv_t.close()


async def test_silent_lynx_warning(tmp_path, caplog):
    """Соединение есть, данных нет — в окне должно появиться предупреждение."""
    held = []

    async def silent(r, w):           # как Lynx, отдающий данные другому клиенту
        held.append(w)
        await asyncio.sleep(10)

    srv = await asyncio.start_server(silent, "127.0.0.1", 0)
    port = srv.sockets[0].getsockname()[1]
    col = Collector(Config(home=tmp_path, raw=False, results_port=port, timer_port=port, reconnect=0.1))
    tasks = [asyncio.create_task(col._connect_loop("results", port)),
             asyncio.create_task(col.watch(every=0.2, silent_after=0.3))]
    with caplog.at_level("INFO", logger="collector"):
        await asyncio.sleep(1.2)
    for t in tasks:
        t.cancel()
    srv.close()
    text = caplog.text
    assert "соединение есть, но данных нет" in text
    assert "results: подключён, 0 байт" in text


async def test_listen_mode_field_and_wait_warning(tmp_path, caplog):
    """FieldLynx в режиме connect: Сборщик слушает, предупреждает, пока никто не подключился."""
    cfg = Config(home=tmp_path, raw=False, listen=True, results_port=0, timer_port=0)
    col = Collector(cfg)
    col.started -= 100
    srv = await col._listen("results", 0)
    port = srv.sockets[0].getsockname()[1]
    w = asyncio.create_task(col.watch(every=0.1, silent_after=0.05))
    with caplog.at_level("INFO", logger="collector"):
        await asyncio.sleep(0.3)
        assert "Lynx ещё не подключился" in caplog.text
        _, writer = await asyncio.open_connection("127.0.0.1", port)
        writer.write(page("7.33"))
        await writer.drain()
        await asyncio.sleep(0.3)
    w.cancel(); writer.close(); srv.close()
    assert col.store.counts()["attempts"] == 1
    assert "Lynx connected" in caplog.text


def test_vertical_series_rules(tmp_path):
    s = Store(day_file(tmp_path / "data"))
    up = lambda h, m: s.upsert_vertical("7", "1", "8", h, m, False)
    assert up("1.00", "X") == 1 and up("1.00", "XO") == 1        # та же высота — обновление
    assert up("1.05", "O") == 2 and up("1.10", "XXX") == 3
    assert up("1.00", "XO") == 1                                  # повтор старой — без изменений
    rows = [(r["seq"], r["height"], r["marks"]) for r in s.db.execute("SELECT * FROM vertical ORDER BY seq")]
    assert rows == [(1, "1.00", "XO"), (2, "1.05", "O"), (3, "1.10", "XXX")]
    assert up("1.05", "X") == 4                                   # после XXX — перепрыжка, новая строка
    s2 = Store(tmp_path / "b.sqlite")
    up2 = lambda h, m: s2.upsert_vertical("7", "1", "8", h, m, False)
    up2("1.00", "XO"); up2("1.05", "O")
    assert up2("1.00", "O") == 1                                  # исправление старой высоты
    assert s2.db.execute("SELECT marks FROM vertical WHERE seq=1").fetchone()[0] == "O"


def test_late_frames_do_not_spoil_data(tmp_path):
    s = Store(day_file(tmp_path / "data"))
    s.upsert_vertical("7", "1", "8", "1.00", "XXO", False)
    assert s.upsert_vertical("7", "1", "8", "1.00", "X", False) == 1   # запоздал промежуточный
    assert s.db.execute("SELECT marks FROM vertical").fetchone()[0] == "XXO"
    s.upsert_attempt("13", "1", "78", 2, "6.25", "+3.3", False)
    s.upsert_attempt("13", "1", "78", 2, "6.25", "", False)            # запоздал кадр с NW
    assert s.db.execute("SELECT wind FROM attempts").fetchone()[0] == "+3.3"
    s.upsert_attempt("13", "1", "78", 2, "6.31", "", False)            # исправлен результат
    assert tuple(s.db.execute("SELECT mark, wind FROM attempts").fetchone()) == ("6.31", "")


def test_clear_test_heat_results(tmp_path):
    """Судья тестово запустил забег и закрыл его в FinishLynx — результаты убираются из Контроллера, старт остаётся."""
    from limit_arena.collector import demo
    from limit_arena.collector.app import Collector, Config
    col = Collector(Config(home=tmp_path, kind="finish", raw=False, announce=False))
    start = [{"lane": 4, "bib": "301", "name": "ПЕТРОВ", "team": "Минск"}]
    col.feed("results", demo.finish_page("Starts", "", "100 м", "", 1, 1, 1, start).encode("utf-16le"))
    col.feed("results", demo.finish_page("Results", "", "100 м", "", 1, 1, 1,
                                         [dict(start[0], place=1, time="10.2")]).encode("utf-16le"))
    kinds = lambda: sorted(h["kind"] for h in col.store.snapshot()["heats"])
    assert kinds() == ["results", "start"]
    assert col.clear_heat(["1", "1", "1"])
    assert kinds() == ["start"]
    col.store.close()
