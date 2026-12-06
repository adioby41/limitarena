"""Сверка с настоящей записью FinishLynx, 06.12.2026: время суток, «Инициализировать», сообщение."""
from pathlib import Path

from limit_arena.collector import demo
from limit_arena.collector.app import Collector, Config
from limit_arena.collector.rawlog import read_records
from limit_arena.lynx.finishlynx import FinishLynxAssembler, RunTime, TimeOfDay
from limit_arena.lynx.stream import LynxStreamParser

REC = Path(__file__).parent / "fixtures" / "lynx" / "2026-12-06_finish_timeofday_message.raw"
SCRIPTS = Path(__file__).parent.parent / "lynx_scripts"


def test_time_of_day_is_not_race_time(tmp_path):
    c = Collector(Config(home=tmp_path, kind="finish", raw=False))
    deltas = []
    for _, chunk in read_records(REC):
        deltas += c.feed("results", chunk)
    tod = [d for d in deltas if d["type"] == "time_of_day"]
    assert len(tod) == 239 and tod[0]["text"] == "1:05:44"
    assert not [d for d in deltas if d["type"] == "timer"]          # секундомер забега не тронут
    assert [d["lines"] for d in deltas if d["type"] == "message"] == [["выфсыф"]]
    assert sum(1 for d in deltas if d["type"] == "command" and d["name"] == "LayoutDraw") == 2


def test_running_time_still_running_time():
    p, a = LynxStreamParser(), FinishLynxAssembler()
    data = "".join(demo.finish_time(t) for t in ("9.8", "1:02.3", "10.21")).encode("utf-16le")
    items = a.push(p.feed(data))
    assert all(isinstance(i, RunTime) for i in items) and len(items) == 3


def test_limit_script_sends_time_of_day_as_D():
    lss = (SCRIPTS / "limit_arena_finish.lss").read_text(encoding="latin-1")
    assert "\\01D\\02%15.15s\\B4\\I4" in lss
    p, a = LynxStreamParser(), FinishLynxAssembler()
    frame = ("\x01D\x02" + f"{'13:05:44':>15}" + "\x03\x04").encode("utf-16le")
    assert isinstance(a.push(p.feed(frame))[0], TimeOfDay)
