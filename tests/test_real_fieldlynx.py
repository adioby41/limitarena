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


RES2 = FIX / "2026-12-06_sector1_shot_hj_lj_results.raw"
TIM2 = FIX / "2026-12-06_sector1_shot_hj_lj_timer.raw"


def run(tmp_path, *pairs):
    c = Collector(Config(home=tmp_path, raw=False))
    for ch, path in pairs:
        for chunk in chunks(path):
            c.feed(ch, chunk)
    return c


def test_high_jump_series_by_height(tmp_path):
    c = run(tmp_path, ("results", RES2))
    v = [(r["bib"], r["seq"], r["height"], r["marks"]) for r in c.store.snapshot()["vertical"]]
    # Войткевич: 1.00 O, 1.05 O, 1.10 XXO, 1.15 пропуск, 1.20 O, 1.25 XXX
    assert [x[2:] for x in v if x[0] == "8"] == [
        ("1.00", "O"), ("1.05", "O"), ("1.10", "XXO"), ("1.15", "---"), ("1.20", "O"), ("1.25", "XXX")]
    # Моргунов: 1.00 XXO, 1.05 и 1.10 пропуск, 1.15 O, 1.20 XXX
    assert [x[2:] for x in v if x[0] == "109"] == [
        ("1.00", "XXO"), ("1.05", "---"), ("1.10", "---"), ("1.15", "O"), ("1.20", "XXX")]
    ev = {e["event_no"]: e for e in c.store.snapshot()["events"]}
    assert ev["7"]["subtype"] == "jump_v"
    # высоты не попали в таблицу попыток горизонтальных видов
    assert not [a for a in c.store.snapshot()["attempts"] if a["event_no"] == "7"]


def test_long_jump_wind_arrives_second(tmp_path):
    c = run(tmp_path, ("results", RES2))
    att = {(a["bib"], a["attempt"]): (a["mark"], a["wind"])
           for a in c.store.snapshot()["attempts"] if a["event_no"] == "13"}
    assert att[("78", 2)] == ("6.25", "+3.3")       # сначала NW, затем +3.3
    assert att[("130", 2)] == ("8.00", "+1.9")
    assert att[("330", 3)] == ("X", "")             # NW у заступа -> ветра нет
    assert att[("78", 3)] == ("-", "")
    ev = {e["event_no"]: e for e in c.store.snapshot()["events"]}
    assert ev["13"]["subtype"] == "jump_h" and ev["10"]["subtype"] == "throw"


def test_both_channels_give_same_result(tmp_path):
    a = run(tmp_path / "a", ("results", RES2)).store.snapshot()
    b = run(tmp_path / "b", ("results", RES2), ("timer", TIM2)).store.snapshot()
    key = lambda s: (sorted((x["bib"], x["attempt"], x["mark"]) for x in s["attempts"]),
                     sorted((x["bib"], x["seq"], x["height"], x["marks"]) for x in s["vertical"]))
    assert key(a) == key(b)


TIM3 = FIX / "2026-12-06_sector1_hj_lj_women_timer.raw"
RES3 = FIX / "2026-12-06_sector1_hj_lj_women_results.raw"


def test_real_attempt_timer(tmp_path):
    c = Collector(Config(home=tmp_path, raw=False))
    deltas = []
    for chunk in chunks(TIM3):
        deltas += c.feed("timer", chunk)
    ticks = [d for d in deltas if d["type"] == "timer"]
    assert ticks[0] == {"type": "timer", "text": "1:30", "active": True, "seconds": 90, "total": 90}
    stops = [d for d in ticks if d["text"] == "0"]
    assert stops and all(not d["active"] and d["seconds"] is None for d in stops)
    assert any(d["text"] == "59" and d["seconds"] == 59 for d in ticks)
    # в записи попытки на 1:30 и на 1:00; отсчёт, начавшийся с 1:29, считается от 1:30
    active = [d for d in ticks if d["active"]]
    assert {d["total"] for d in active} == {60, 90}
    assert all(d["total"] >= d["seconds"] for d in active)
    assert c.state.timer_delta()["active"] is False     # запись закончилась остановкой


def test_real_women_long_jump_negative_wind(tmp_path):
    c = run(tmp_path, ("results", RES3))
    att = {(a["bib"], a["attempt"]): (a["mark"], a["wind"])
           for a in c.store.snapshot()["attempts"] if a["event_no"] == "19"}
    assert att == {("294", 1): ("8.20", "+0.3"), ("294", 2): ("X", ""),
                   ("327", 1): ("5.25", "-2.6"), ("327", 2): ("-", "")}


def merged(*pairs):
    """Оба канала записи в одном потоке по настоящему времени — как на секторе."""
    recs = [(t, ch, c) for ch, path in pairs for t, c in read_records(path, absolute=True)]
    return sorted(recs, key=lambda r: r[0])


def test_card_timer_then_result_real_sector(tmp_path):
    c = Collector(Config(home=tmp_path, raw=False))
    cards = []
    for _, ch, data in merged(("results", RES3), ("timer", TIM3)):
        cards += [d for d in c.feed(ch, data) if d["type"] == "card"]

    def seq(name):
        out = []
        for d in cards:
            if d["name"] != name:
                continue
            st = (d["slot"], d["result"], d["wind"], d["height"], d["last_mark"])
            if not out or out[-1] != st:
                out.append(st)
        return out

    # Длина: таймер -> результат на его месте -> ветер дописывается
    sof = seq("Софья Сучкова")
    assert sof[:4] == [("idle", None, None, None, None), ("timer", None, None, None, None),
                       ("result", "8.20", "", None, None), ("result", "8.20", "+0.3", None, None)]
    # Высота: высота видна всегда, таймер рядом, после прыжка — отметка
    pav = seq("Павел Селиверстов")
    assert pav[:3] == [("idle", None, None, "1.00", None), ("timer", None, None, "1.00", None),
                       ("result", None, None, "1.00", "O")]
    assert all(d["height"] for d in cards if d["subtype"] == "jump_v")
    # пока идёт таймер, в карточке есть секунды и полное время для кольца
    t = next(d for d in cards if d["slot"] == "timer")
    assert t["timer"]["active"] and t["timer"]["total"] in (60, 90)
