import asyncio
import json
import time

import websockets

from limit_arena.collector import demo
from limit_arena.collector.app import Collector, Config
from limit_arena.lynx.finishlynx import FinishLynxAssembler, HeatPage, Message, RunTime
from limit_arena.lynx.stream import LynxStreamParser


def stream(enc="utf-16le"):
    return b"".join(s.data for s in demo.scenario_finish(enc=enc, fast=True))


def parse(data, chunk=None):
    p, a, out = LynxStreamParser(), FinishLynxAssembler(), []
    step = chunk or len(data)
    for i in range(0, len(data), step):
        out += a.push(p.feed(data[i:i + step]))
    return out + a.push(p.flush())


def test_header_lines_and_layout():
    items = parse(stream())
    heats = [i for i in items if isinstance(i, HeatPage)]
    start, first_res, official = heats[0], heats[1], heats[-2]
    assert start.kind == "start" and len(start.lines) == 4
    assert start.lines[0].lane == "4" and start.lines[0].bib == "301" and start.lines[0].time == ""
    h = official.header
    assert official.kind == "results" and h.is_official
    assert (h.event_no, h.round, h.heat, h.code, h.wind, h.start_type) == ("1", "3", "1", "001-3-01", "+1.2", "AUTO")
    assert [l.time for l in official.lines] == ["10.21", "10.34", "10.38", "10.52"]
    assert official.lines[0].reaction == "0.142"
    assert len(first_res.lines) == 1
    assert heats[-1].is_clear
    msgs = [i for i in items if isinstance(i, Message)]
    assert msgs[0].lines == ["Награждение через 10 минут"]
    times = [i.text for i in items if isinstance(i, RunTime)]
    assert times[0] == "0.0" and times[-1] == "10.21"


def test_byte_slicing_both_encodings():
    for enc in ("utf-16le", "cp1251"):
        data = stream(enc)
        whole = [i for i in parse(data) if isinstance(i, HeatPage)]
        assert [i for i in parse(data, chunk=1) if isinstance(i, HeatPage)] == whole


def test_state_store_clear_and_stop(tmp_path):
    c = Collector(Config(home=tmp_path, kind="finish", raw=False))
    deltas = []
    for s in demo.scenario_finish(fast=True):
        deltas += c.feed("results", s.data)
    snap = c.store.snapshot()
    kinds = {(h["kind"]) for h in snap["heats"]}
    assert kinds == {"start", "results"}
    res = next(h for h in snap["heats"] if h["kind"] == "results")
    assert res["official"] == 1 and len(res["lines"]) == 4 and res["lines"][0]["name"] == "ПЕТРОВ Максим"
    assert snap["events"][0]["subtype"] == "run"
    assert any(d["type"] == "timer" and d["stopped"] for d in deltas)
    assert deltas[-1]["type"] == "clear" and c.state.current is None
    assert not any(d["type"] == "command" and d["name"] == "Trigger" for d in deltas)


async def test_finishlynx_connects_to_collector(tmp_path):
    """FinishLynx — клиент: он сам подключается к Сборщику на 127.0.0.1:2011."""
    cfg = Config(home=tmp_path, kind="finish", raw=True, finish_port=0, ws_host="127.0.0.1", ws_port=0)
    col = Collector(cfg)
    srv = await col._listen("results", 0)
    port = srv.sockets[0].getsockname()[1]
    ws_srv = await websockets.serve(col._ws_handler, "127.0.0.1", 0)
    wsp = list(ws_srv.sockets)[0].getsockname()[1]
    async with websockets.connect(f"ws://127.0.0.1:{wsp}") as ws:
        assert json.loads(await ws.recv())["type"] == "snapshot"
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        data = stream()
        for i in range(0, len(data), 13):
            writer.write(data[i:i + 13])
        await writer.drain()
        official = None
        deadline = time.time() + 5
        while time.time() < deadline and official is None:
            msg = json.loads(await asyncio.wait_for(ws.recv(), 5))
            for it in msg.get("items", []):
                if it["type"] == "heat" and it["official"]:
                    official = it
        assert official and len(official["lines"]) == 4
        writer.close()
    srv.close(); ws_srv.close()
    assert list((tmp_path / "logs" / "raw").glob("*.raw"))


async def test_finish_two_scoreboards_results_and_time(tmp_path):
    """Табло limit (результаты, время выключено) + limit_time (только бегущее время)."""
    col = Collector(Config(home=tmp_path, kind="finish", raw=True))
    srv_r = await col._listen("results", 0)
    srv_t = await col._listen("timer", 0)
    pr, pt = srv_r.sockets[0].getsockname()[1], srv_t.sockets[0].getsockname()[1]
    _, wr = await asyncio.open_connection("127.0.0.1", pr)
    _, wt = await asyncio.open_connection("127.0.0.1", pt)
    start = [{"lane": 4, "bib": "301", "name": "ПЕТРОВ", "team": "Минск"}]
    wr.write(demo.finish_page("Starts", "ПРЕДВАРИТЕЛЬНЫЕ", "100 м", "", 1, 1, 1, start).encode("utf-16le"))
    for t in ("0.0", "4.2", "9.9"):
        wt.write(demo.finish_time(t).encode("utf-16le"))
    wt.write(demo.finish_time("10.21", stopped=True).encode("utf-16le"))
    await wr.drain(); await wt.drain()
    await asyncio.sleep(0.3)
    assert col.state.current == {"key": ["1", "1", "1"], "kind": "start"}
    assert col.state.timer == "10.21" and col.state.timer_stopped
    raws = sorted(p.name for p in (tmp_path / "logs" / "raw").glob("*.raw"))
    assert len(raws) == 2 and any("timer" in r for r in raws)
    wr.close(); wt.close(); srv_r.close(); srv_t.close()
