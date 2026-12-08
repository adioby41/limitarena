"""Рекомендации оператору: круг попыток, высота, забеги — на реальной записи сектора и на модели."""
import json
from pathlib import Path

from limit_arena.collector.app import Collector, Config
from limit_arena.collector.rawlog import read_records
from limit_arena.control.recommend import scan
from limit_arena.screen.model import ScreenModel

FIX = Path(__file__).parent / "fixtures" / "lynx"


def test_sector_recording_gives_height_and_attempt_recs(tmp_path):
    col = Collector(Config(home=tmp_path, kind="field", raw=False, announce=False))
    m = ScreenModel()
    m.apply(json.loads(col.snapshot_msg()), now=0)
    seen, got = set(), []
    for t, data in read_records(FIX / "2026-12-06_sector1_shot_hj_lj_results.raw", absolute=True):
        items = col.feed("results", data)
        if items:
            m.apply({"type": "delta", "items": items}, now=t)
            got += scan("ws://x:8101", "Сектор 1", m, seen)
    texts = [r["text"] for r in got]
    assert not any("высота" in x or "1-я" in x or "2-я" in x for x in texts)   # только главное
    assert all(r["item"]["what"] == "field" and r["item"]["src"] == "ws://x:8101" for r in got)
    assert len(texts) == len(set(r["id"] for r in got))              # без повторов


def _field(n_ath, rounds):
    m = ScreenModel()
    m.kind = "field"
    att = [{"event_no": "10", "round": "3", "bib": str(b), "attempt": k, "mark": "15.00", "wind": ""}
           for k in range(1, rounds + 1) for b in range(n_ath) if k <= 3 or b < 8]
    m.data = {"events": [{"event_no": "10", "round": "3", "flight": "1", "name": "Толкание ядра · Мужчины",
                          "subtype": "throw"}], "attempts": att, "vertical": []}
    return m


def test_only_after_third_attempt_and_end():
    seen = set()
    assert scan("u", "С", _field(12, 1), seen) == []              # 1-я, 2-я — без рекомендаций
    r = scan("u", "С", _field(12, 3), seen)
    assert len(r) == 1 and "восьмёрка" in r[0]["text"]
    assert scan("u", "С", _field(12, 5), seen) == []
    r = scan("u", "С", _field(12, 6), seen)
    assert len(r) == 1 and "вид окончен" in r[0]["text"]


def test_finish_all_heats_done():
    m = ScreenModel()
    m.kind = "finish"
    m.data = {"heats": [{"event_no": "5", "round": "1", "heat": str(h), "kind": k, "name": "Бег 400 м",
                         "official": 1, "lines": []} for h in (1, 2) for k in ("start", "results")]}
    whats = [x["item"]["what"] for x in scan("u", "Ф", m, set())]
    assert whats == ["summary"]                                   # по забегам — не надо, только итог вида
    m.data["heats"] = [h for h in m.data["heats"] if h["heat"] == "1"]   # один забег (финал)
    r = scan("u", "Ф", m, set())
    assert [x["item"]["what"] for x in r] == ["heat"] and "вид окончен" in r[0]["text"]


def test_newer_round_replaces_older_and_no_duplicates():
    from limit_arena.control.core import ControlCore
    core = ControlCore(discovery_port=0)
    core.collectors = lambda: [{"url": "ws://a:8101", "name": "Сектор 1"}, {"url": "ws://b:8101", "name": "Сектор 1"}]
    for url in ("ws://a:8101", "ws://b:8101"):                    # тот же Сборщик по двум адресам
        core._recommend(url, _field(12, 3))
    assert [r["text"] for r in core.recs] == ["Толкание ядра · Мужчины: закончилась 3-я попытка — восьмёрка в финал"]
    core._recommend("ws://a:8101", _field(12, 6))
    assert [r["text"] for r in core.recs] == ["Толкание ядра · Мужчины: вид окончен — итоги"]
    core._recommend("ws://b:8101", _field(12, 6))
    assert len(core.recs) == 1


def test_high_jump_all_out_across_heights_ends_event():
    m = ScreenModel()
    m.kind = "field"
    rows = [("1", "1.70", "O"), ("1", "1.75", "O"), ("1", "1.80", "XXX"),
            ("2", "1.50", "O"), ("2", "1.55", "XX-"), ("2", "1.60", "X")]     # три подряд через пропуск
    m.data = {"events": [{"event_no": "7", "round": "3", "flight": "1", "name": "Прыжок в высоту · Мужчины",
                          "subtype": "jump_v"}], "attempts": [],
              "vertical": [{"event_no": "7", "round": "3", "bib": b, "seq": i, "height": h, "marks": mk}
                           for i, (b, h, mk) in enumerate(rows)]}
    texts = [r["text"] for r in scan("u", "С", m, set())]
    assert texts == ["Прыжок в высоту · Мужчины: вид окончен — итоги"]
    m.data["vertical"][2]["marks"] = "X"                                   # лидер ещё прыгает 1.80
    texts = [r["text"] for r in scan("u", "С", m, set())]
    assert not any("окончен" in t or "1.80" in t for t in texts)
