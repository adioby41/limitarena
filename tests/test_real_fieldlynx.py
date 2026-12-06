"""Сверка с настоящей записью FieldLynx: толкание ядра, Сектор 1, 06.12.2026."""
from pathlib import Path

from limit_arena.collector.app import Collector, Config
from limit_arena.collector.rawlog import read_records
from limit_arena.lynx.fieldlynx import FieldLynxAssembler, ResultsPage
from limit_arena.lynx.stream import LynxStreamParser

FIX = Path(__file__).parent / "fixtures" / "lynx"
RES = FIX / "2026-12-06_sector1_shotput_results.raw"
TIM = FIX / "2026-12-06_sector1_shotput_timer.raw"


def chunks(path):
    return [c for _, c in read_records(path)]


def pages(path, mode, chunk=None):
    p, a, out = LynxStreamParser(), FieldLynxAssembler(mode), []
    data = b"".join(chunks(path))
    parts = chunks(path) if chunk is None else [data[i:i + chunk] for i in range(0, len(data), chunk)]
    for c in parts:
        out += [i for i in a.push(p.feed(c)) if isinstance(i, ResultsPage)]
    return out


def test_every_page_is_emitted_without_delay():
    # 8 кадров R = 8 страниц; ни одна не ждёт следующего спортсмена
    ps = pages(RES, "trailer")
    assert len(ps) == 8
    marks = [(l.bib, l.attempt, l.mark) for p in ps for l in p.lines]
    assert ("18", "4", "12.12") in marks and ("116", "4", "X") in marks and ("323", "5", "-") in marks
    h = ps[0].header
    assert (h.event_name, h.event_no, h.round, h.flight, h.code, h.units) == \
           ("Толкание ядра Мужчины", "10", "3", "1", "010-3-01", "Metric")


def test_result_appears_in_same_chunk_it_arrives():
    """Отметка 12.12 должна выйти из сборщика, как только пришёл её кадр и конец страницы."""
    p, a = LynxStreamParser(), FieldLynxAssembler("trailer")
    seen_at = None
    for i, c in enumerate(chunks(RES)):
        for it in a.push(p.feed(c)):
            if isinstance(it, ResultsPage) and it.lines[0].mark == "12.12" and seen_at is None:
                seen_at = i
    called_next = next(i for i, c in enumerate(chunks(RES)) if "Мирончик".encode("utf-16le") in c)
    assert seen_at is not None and seen_at < called_next


def test_one_byte_slicing_real_data():
    assert pages(RES, "trailer", chunk=1) == pages(RES, "trailer")
    assert pages(TIM, "frame", chunk=1) == pages(TIM, "frame")


def test_collector_on_real_data(tmp_path):
    c = Collector(Config(home=tmp_path, raw=False))
    for ch, path in (("results", RES), ("timer", TIM)):
        for chunk in chunks(path):
            c.feed(ch, chunk)
    snap = c.store.snapshot()
    ev = snap["events"][0]
    assert ev["subtype"] == "throw" and ev["name"] == "Толкание ядра Мужчины"
    att = {(a["bib"], a["attempt"]): a["mark"] for a in snap["attempts"]}
    assert att == {("116", 4): "X", ("18", 4): "12.12", ("323", 5): "-", ("14", 5): "25.25"}
    names = {a["bib"]: (a["name"], a["team"], a["place"]) for a in snap["athletes"]}
    assert names["18"] == ("Дмитрий Карпук", "Брестская", "1")
    assert c.state.current["bib"] == "14"      # последний вызванный — Желенговский
