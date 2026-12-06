"""Журнал соревнования и PDF-отчёт: старт/финиш забега, длительность, технические виды."""
from pathlib import Path

from limit_arena.collector import demo
from limit_arena.collector.app import Collector, Config
from limit_arena.collector.rawlog import read_records
from limit_arena.control.report import build_pdf, summarize

FIX = Path(__file__).parent / "fixtures" / "lynx"
T0 = 1_796_000_000.0


def _race(col, heat, start_at, run_sec, name="60 м", ev=5):
    st = [{"lane": 4, "bib": f"{heat}01", "name": "ПЕТРОВ", "team": "Минск"},
          {"lane": 5, "bib": f"{heat}02", "name": "СИДОРОВ", "team": "Брест"}]
    col.feed("results", demo.finish_page("Starts", "", name, "", ev, 1, heat, st).encode("utf-16le"), now=start_at - 60)
    t = 0.0
    while t <= run_sec:
        col.feed("timer", demo.finish_time(f"{t:.1f}").encode("utf-16le"), now=start_at + t)
        col.journal.tick(start_at + t)
        t += 0.5
    col.journal.tick(start_at + run_sec + 5)
    res = [dict(st[0], place=1, time="7.01"), dict(st[1], place=2, time="7.20")]
    col.feed("results", demo.finish_page("Results", "", name, "+0.3", ev, 1, heat, res).encode("utf-16le"),
             now=start_at + run_sec + 20)
    col.feed("results", demo.finish_page("Results", "ОФИЦИАЛЬНЫЕ", name, "+0.3", ev, 1, heat, res).encode("utf-16le"),
             now=start_at + run_sec + 120)


def test_journal_races_and_report(tmp_path):
    col = Collector(Config(home=tmp_path / "f", kind="finish", raw=False, announce=False))
    _race(col, 1, T0, 8)
    _race(col, 2, T0 + 300, 8)
    kinds = [e["kind"] for e in col.store.journal()]
    assert kinds.count("race_start") == 2 and kinds.count("race_stop") == 2 and kinds.count("official") == 2
    fcol = Collector(Config(home=tmp_path / "s", kind="field", raw=False, announce=False))
    for t, data in read_records(FIX / "2026-12-06_sector1_shot_hj_lj_results.raw", absolute=True):
        fcol.feed("results", data, now=t)
    js = [{"node": "Фотофиниш", "kind": "finish", "entries": col.store.journal(), "events": []},
          {"node": "Сектор 1", "kind": "field", "entries": fcol.store.journal(),
           "events": fcol.store.snapshot()["events"]}]
    s = summarize(js, "Тест")
    r1, r2 = s["races"]
    assert r1["heat"] == "1" and abs(r1["stop"] - r1["start"] - 8) < 1 and r1["race"] == 8.0
    assert abs(r2["gap"] - (300 - 8)) < 1                          # пауза между забегами
    assert s["race_events"][0]["heats"] == 2
    assert any(f["attempts"] > 0 and f["athletes"] > 0 for f in s["fields"])
    pdf = build_pdf(s, tmp_path / "r.pdf")
    assert pdf.read_bytes()[:4] == b"%PDF"


def test_journal_survives_restart_without_duplicates(tmp_path):
    col = Collector(Config(home=tmp_path, kind="finish", raw=False, announce=False))
    _race(col, 1, T0, 5)
    n = len(col.store.journal())
    again = Collector(Config(home=tmp_path, kind="finish", raw=False, announce=False))
    res = [{"lane": 4, "bib": "101", "name": "ПЕТРОВ", "place": 1, "time": "7.01"}]
    again.feed("results", demo.finish_page("Results", "ОФИЦИАЛЬНЫЕ", "60 м", "", 5, 1, 1, res).encode("utf-16le"))
    assert len(again.store.journal()) == n
