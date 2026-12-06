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


CHRB = Path(__file__).parent / "fixtures" / "lynx" / "chrb2026_finishlynx_results_stream.bin"
BOARD = Path(__file__).parent / "fixtures" / "lynx" / "chrb2026_finishlynx_board_tables.bin"


def feed_bin(tmp_path, path, chunk=None):
    c = Collector(Config(home=tmp_path, kind="finish", raw=False))
    data = path.read_bytes()
    step = chunk or len(data)
    deltas = []
    for i in range(0, len(data), step):
        deltas += c.feed("results", data[i:i + step])
    return c, deltas


def test_championship_stream_russian_finishlynx(tmp_path):
    """Запись ЧРБ 2026 (портал): русская версия FinishLynx через ResulTV.lss."""
    c, deltas = feed_bin(tmp_path, CHRB)
    heats = [d for d in deltas if d["type"] == "heat"]
    assert len(heats) == 26
    first = heats[0]
    assert first["kind"] == "start" and first["name"] == "Бег 60 Женщины" and len(first["lines"]) == 8
    assert first["lines"][0]["name"] == "Евгения Кисель" and first["wind"] == ""   # ВЕТЕР НЕ ИЗМЕРЯЛСЯ
    off = [h for h in heats if h["official"]]
    assert off and all(h["wind_raw"] for h in off)
    assert {h["wind"] for h in heats} <= {"", "+0.6"}
    last = heats[-1]
    assert last["official"] and last["name"] == "Бег 400 шт Мужчины"
    assert [l["time"] for l in last["lines"][:3]] == ["52.01", "56.00", "56.441"]


def test_championship_stream_one_byte_slicing(tmp_path):
    _, whole = feed_bin(tmp_path / "a", CHRB)
    _, sliced = feed_bin(tmp_path / "b", CHRB, chunk=1)
    strip = lambda ds: [d for d in ds if d["type"] == "heat"]
    assert strip(whole) == strip(sliced)


def test_board_tables_clear_and_results(tmp_path):
    c, deltas = feed_bin(tmp_path, BOARD)
    assert deltas[0]["type"] in ("command", "clear")
    assert any(d["type"] == "clear" for d in deltas)               # 000-0-00
    res = [d for d in deltas if d["type"] == "heat" and d["kind"] == "results"]
    assert res and res[0]["wind"] in ("", "+1.2")


REC3 = Path(__file__).parent / "fixtures" / "lynx" / "2026-12-06_finish_startlists_results.raw"


def test_live_startlists_and_results_06_12(tmp_path):
    c = Collector(Config(home=tmp_path, kind="finish", raw=False))
    deltas = []
    for _, chunk in read_records(REC3):
        deltas += c.feed("results", chunk)
    heats = [(d["kind"], d["name"], d["wind"], len(d["lines"])) for d in deltas if d["type"] == "heat"]
    assert heats == [("start", "Бег 60 Девушки U18", "", 8),
                     ("start", "100 Meter Hurdles Women", "+0.6", 8),
                     ("results", "Бег 400 шт Мужчины", "", 4)]
    res = [d for d in deltas if d["type"] == "heat"][-1]
    assert [l["time"] for l in res["lines"]] == ["52.01", "56.00", "56.441", "56.444"]
    assert not [d for d in deltas if d["type"] == "timer"]          # время суток не стало секундомером
    snap = c.store.snapshot()
    assert {(h["event_no"], h["kind"]) for h in snap["heats"]} == {("5", "start"), ("17", "start"), ("1", "results")}


TB_RES = Path(__file__).parent / "fixtures" / "lynx" / "2026-12-06_finish_two_boards_results.raw"
TB_TIM = Path(__file__).parent / "fixtures" / "lynx" / "2026-12-06_finish_two_boards_timer.raw"


def test_two_boards_statuses_and_clock(tmp_path):
    """Два табло LIMIT (результаты 2000, время 2030), запись 06.12.2026, по реальному времени."""
    recs = [(t, "results", c) for t, c in read_records(TB_RES, absolute=True)]
    recs += [(t, "timer", c) for t, c in read_records(TB_TIM, absolute=True)]
    c = Collector(Config(home=tmp_path, kind="finish", raw=False))
    deltas = []
    for _, ch, data in sorted(recs, key=lambda r: r[0]):
        deltas += c.feed(ch, data)
    res = [d for d in deltas if d["type"] == "heat" and d["kind"] == "results"][-1]
    rows = [(l["place"], l["status"], l["status_text"], l["bib"], l["time"]) for l in res["lines"]]
    assert rows[0] == ("1", "", "", "217", "5.15")
    assert ("", "DQ", "ДК", "216", "") in rows and ("", "FS", "ФС", "215", "") in rows
    timers = [d for d in deltas if d["type"] == "timer"]
    assert len(timers) == 174
    assert timers[0]["text"] == "-7:47.6" and timers[0]["seconds"] == -467.6 and timers[0]["pre_start"]
    assert all(d["pre_start"] for d in timers)          # весь отрезок — до времени старта
    assert sum(1 for d in deltas if d["type"] == "time_of_day") == 90
