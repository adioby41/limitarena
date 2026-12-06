import random

from limit_arena.collector import demo
from limit_arena.lynx.fieldlynx import FieldLynxAssembler, ResultsPage, TimerTick
from limit_arena.lynx.stream import Command, Frame, LynxStreamParser, detect_encoding


def all_bytes(enc="utf-16le"):
    return b"".join(s.data for s in demo.scenario(enc=enc, fast=True) if s.channel == "results")


def parse(data: bytes, chunk: int | None = None, enc="auto"):
    p, a, out = LynxStreamParser(enc), FieldLynxAssembler(), []
    if chunk is None:
        out += a.push(p.feed(data))
    else:
        for i in range(0, len(data), chunk):
            out += a.push(p.feed(data[i:i + chunk]))
    out += a.push(p.flush())
    return out


def pages(items):
    return [i for i in items if isinstance(i, ResultsPage)]


def test_detect_encoding():
    assert detect_encoding("\x01R\x02x".encode("utf-16le")) == "utf-16le"
    assert detect_encoding("Command=Trigger".encode("utf-16le")) == "utf-16le"
    assert detect_encoding("\x01R\x02Длина".encode("cp1251")) == "cp1251"


def test_header_and_line_mapping():
    txt = demo.results_page("UNOFFICIAL", "Прыжок в длину", 12, 1, 2,
                            [(3, 2, "154", "ДЕМИДИК Дмитрий", "Гродненская", "7.82", "+0.8")])
    (pg,) = pages(parse(txt.encode("utf-16le")))
    h = pg.header
    assert (h.event_no, h.round, h.flight, h.code) == ("12", "1", "2", "012-1-02")
    assert h.event_name == "Прыжок в длину" and not h.is_official
    (ln,) = pg.lines
    assert (ln.place, ln.attempt, ln.bib, ln.name, ln.team, ln.mark, ln.wind) == \
           ("3", "2", "154", "ДЕМИДИК Дмитрий", "Гродненская", "7.82", "+0.8")


def test_multiline_page_and_commands():
    txt = demo.results_page("OFFICIAL", "Ядро", 15, 1, 1,
                            [(1, 3, "87", "А", "Минск", "18.05", ""),
                             (2, 3, "154", "Б", "Брест", "17.95", ""),
                             (3, 3, "212", "В", "Гродно", "16.88", "")])
    items = parse(txt.encode("utf-16le"))
    (pg,) = pages(items)
    assert [l.bib for l in pg.lines] == ["87", "154", "212"]
    assert pg.header.is_official
    cmds = [i for i in items if isinstance(i, Command)]
    assert cmds and all(c.name == "Trigger" for c in cmds)


def test_one_byte_slicing_equals_whole():
    data = all_bytes()
    whole = pages(parse(data))
    sliced = pages(parse(data, chunk=1))
    assert len(whole) > 20
    assert sliced == whole


def test_random_slicing_cp1251():
    data = all_bytes("cp1251")
    whole = pages(parse(data))
    rnd = random.Random(1)
    p, a, out, i = LynxStreamParser(), FieldLynxAssembler(), [], 0
    while i < len(data):
        n = rnd.randint(1, 40)
        out += a.push(p.feed(data[i:i + n]))
        i += n
    assert pages(out) == whole


def test_garbage_does_not_crash_and_recovers():
    good = demo.results_page("UNOFFICIAL", "Длина", 12, 1, 1,
                             [("", 1, "154", "Д", "Г", "7.10", "+0.1")]).encode("utf-16le")
    rnd = random.Random(7)
    for _ in range(200):
        junk = bytes(rnd.randrange(256) for _ in range(rnd.randint(1, 300)))
        p, a = LynxStreamParser("utf-16le"), FieldLynxAssembler()
        a.push(p.feed(junk))
        a.push(p.feed(b"\x00" * (len(junk) % 2)))   # выравнивание UTF-16
        got = pages(a.push(p.feed(good)))
        assert got and got[-1].lines[0].mark == "7.10"


def test_oversized_frame_dropped():
    p = LynxStreamParser("utf-16le")
    p.feed(("\x01R\x02" + "x" * 300_000).encode("utf-16le"))
    assert p.dropped_frames == 1


def test_timer_frames():
    data = b"".join(demo.timer_frame(t).encode("utf-16le") for t in ("0:42", "0:41"))
    p, a = LynxStreamParser(), FieldLynxAssembler()
    ticks = [i for i in a.push(p.feed(data)) if isinstance(i, TimerTick)]
    assert [t.text for t in ticks] == ["0:42", "0:41"]
