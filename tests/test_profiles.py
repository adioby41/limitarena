"""Мероприятия (профили): у каждого своя база Сборщика; Контроллер переключает Сборщики и экраны."""
import asyncio
import threading
from pathlib import Path

import websockets

from limit_arena.collector.app import Collector, Config
from limit_arena.control.core import ControlCore
from limit_arena.screen.client import CollectorClient
from test_control import free_udp_port, wait

FIX = Path(__file__).parent / "fixtures" / "lynx"


def _heats(col):
    return len(col.state.snapshot()["heats"])


def test_collector_profile_keeps_own_database(tmp_path):
    col = Collector(Config(home=tmp_path, kind="finish", raw=False, announce=False))
    col.feed("results", (FIX / "chrb2026_finishlynx_results_stream.bin").read_bytes())
    day = _heats(col)
    assert day > 0
    assert col.set_profile("Чемпионат РБ 2026 · Минск")
    assert _heats(col) == 0 and col.store.path.parent.name == "profiles"
    col.feed("results", (FIX / "chrb2026_finishlynx_results_stream.bin").read_bytes())
    col.set_profile("")
    assert _heats(col) == day
    col.set_profile("Чемпионат РБ 2026 · Минск")
    assert _heats(col) == day                                     # вернулись — всё на месте
    again = Collector(Config(home=tmp_path, kind="finish", raw=False, announce=False))
    assert again.profile == "Чемпионат РБ 2026 · Минск"           # после перезапуска — то же мероприятие


def test_controller_switches_collector_and_screen(tmp_path):
    col = Collector(Config(home=tmp_path / "c", kind="field", raw=False, announce=False))
    port = {}
    loop = asyncio.new_event_loop()

    async def start():
        srv = await websockets.serve(col._ws_handler, "127.0.0.1", 0)
        port["p"] = list(srv.sockets)[0].getsockname()[1]

    def serve():
        asyncio.set_event_loop(loop)
        loop.create_task(start())
        loop.run_forever()
    th = threading.Thread(target=serve, daemon=True)
    th.start()
    try:
        _switch(tmp_path, col, port)
    finally:
        loop.call_soon_threadsafe(loop.stop)
        th.join(3)
        col.store.close()


def _switch(tmp_path, col, port):
    assert wait(lambda: "p" in port)
    url = f"ws://127.0.0.1:{port['p']}"

    disc = free_udp_port()
    scr = CollectorClient(url, control_port=0, discovery_port=disc, cache_dir=tmp_path / "cache",
                          info=lambda: {"id": "p1", "name": "Экран"})
    scr.status = {"view": {"mode": "idle"}}
    scr.start()
    assert wait(lambda: scr.control_port not in (0, None))

    core = ControlCore(discovery_port=disc, media_dir=tmp_path / "media", media_port=0)
    core.load_profiles(tmp_path / "profiles.json")
    core.manual_collectors.add(url)
    core.start_thread()
    addr = core.add_manual(f"127.0.0.1:{scr.control_port}")
    assert wait(lambda: core.screens.get(addr, {}).get("online") and url in core._col_ws)
    core.set_profile("Матчевая встреча 2027")
    assert wait(lambda: col.profile == "Матчевая встреча 2027")
    got = []

    def drain():
        while not scr.inbox.empty():
            m = scr.inbox.get_nowait()
            if m.get("type") == "_control":
                got.append(m)
        return got
    assert wait(lambda: any(m.get("cmd") == "profile" and m["name"] == "Матчевая встреча 2027" for m in drain()))
    assert core.media_dir.name == "Матчевая встреча 2027"
    assert "Матчевая встреча 2027" in (tmp_path / "profiles.json").read_text(encoding="utf-8")
