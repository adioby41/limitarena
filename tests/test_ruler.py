"""Линейка вдоль ямы: лидер, 2 и 3 места, рекорд РБ и последняя попытка на шкале."""
import json
import tempfile
from pathlib import Path

from limit_arena.collector.app import Collector, Config
from limit_arena.collector.rawlog import read_records
from limit_arena.screen.model import ScreenModel
from limit_arena.screen.tables import ruler_view

RAW = Path(__file__).parent / "fixtures" / "lynx" / "2026-12-06_sector1_shot_hj_lj_results.raw"


def test_ruler_from_long_jump_stream():
    col = Collector(Config(home=Path(tempfile.mkdtemp()), kind="field", raw=False, announce=False))
    m = ScreenModel()
    m.apply(json.loads(col.snapshot_msg()), now=0)
    seen = []
    for t, c in read_records(RAW, absolute=True):
        it = col.feed("results", c)
        if it:
            m.apply({"type": "delta", "items": it}, now=t)
            v = ruler_view(m)
            assert v["mode"] == "ruler" and (v["from"], v["to"]) == (5.0, 9.0)   # шкала стоит, не прыгает
            if v["marks"]:
                seen.append(v)
    assert seen, "длина в записи есть — на линейке появились метки"
    last = seen[-1]
    assert last["marks"][0]["kind"] == "1" and last["eventName"].startswith("Прыжок в длину")
    assert "name" not in last["marks"][0]                  # у мест фамилий нет — только результат
    v3 = ruler_view(m, {}, {"from": 4, "to": 8.5, "from3": 12, "to3": 17})
    assert (v3["from"], v3["to"]) == (4.0, 8.5)            # длина — своя шкала, тройной — своя
    ev = next(e for e in m.data["events"] if e.get("subtype") == "jump_h")["event_no"]
    v = ruler_view(m, {str(ev): {"mark": "8.38", "label": "Рекорд РБ"}}, {"from": "2,5", "to": 10.5, "flip": True})
    assert any(x["kind"] == "nr" and x["value"] == 8.38 for x in v["marks"])
    assert v["flip"] is True and v["to"] == 10.5


def test_ruler_empty_scale_outside_horizontal_jumps():
    v = ruler_view(ScreenModel(), {}, {"from": 4, "to": 9})
    assert v["marks"] == [] and (v["from"], v["to"]) == (4.0, 9.0)
    assert (ruler_view(ScreenModel())["from"], ruler_view(ScreenModel())["to"]) == (5.0, 9.0)


def test_records_csv_loaded(tmp_path):
    from limit_arena.control.athletes import Athletes
    (tmp_path / "records.csv").write_text("вид;рекорд;кто;подпись\r\n12;8.38;Корнелюк;Рекорд РБ\r\n", encoding="utf-8-sig")
    a = Athletes(tmp_path)
    assert a.records == {"12": {"mark": "8.38", "who": "Корнелюк", "label": "Рекорд РБ"}}


def test_flags_off_removes_team_badges_everywhere():
    from limit_arena.screen.app import _no_flags
    v = {"mode": "field", "flag": "Br", "flagLabel": "БРЕ", "rows": [{"flag": "Mn", "flagLabel": "МИН", "name": "А"}]}
    out = _no_flags(v)
    assert out["flag"] == "" and out["flagLabel"] == "" and out["rows"][0] == {"flag": "", "flagLabel": "", "name": "А"}


def test_countdown_override_and_auto_return():
    import json
    from limit_arena.screen.model import ScreenModel
    m = ScreenModel()
    m.command("countdown", json.dumps({"title": "Бег 100 м", "at": 1000.0}), now=900)
    v = m._override_view({"connected": True}, 950)
    assert v["mode"] == "countdown" and v["at"] == 1000.0 and v["title"] == "Бег 100 м"
    assert m._override_view({}, 1005)["mode"] == "countdown"      # «СТАРТ» 10 с
    assert m._override_view({}, 1011) is None                       # и снова live


def test_new_results_after_winner_time_show_table_not_winner_again():
    import json, tempfile
    from pathlib import Path
    from limit_arena.collector.app import Collector, Config
    from limit_arena.screen.model import ScreenModel, WINNER_SEC
    col = Collector(Config(home=Path(tempfile.mkdtemp()), kind="finish", raw=False, announce=False))
    m = ScreenModel()
    m.apply(json.loads(col.snapshot_msg()), now=0)
    m.clock_started_at = 1.0
    def heat(lines, now):
        m.apply({"type": "delta", "items": [{"type": "heat", "key": ["17", "2", "1"], "kind": "results",
                 "name": "100 м с/б · Женщины", "wind": "+0.6", "official": 0, "lines": lines}]}, now=now)
    l1 = [{"place": "1", "lane": "6", "bib": "643", "name": "Angela Vaughn", "team": "U", "time": "13.07"}]
    heat(l1, 10)
    assert m.view(now=11)["mode"] == "finish"                       # победитель
    assert m.view(now=10 + WINNER_SEC + 1)["mode"] in ("results", "finish")
    l2 = l1 + [{"place": "2", "lane": "7", "bib": "391", "name": "Tonya Lawson", "team": "U", "time": "13.15"}]
    heat(l2, 10 + WINNER_SEC + 2)                                    # дописали второе место
    assert m.view(now=10 + WINNER_SEC + 3)["mode"] == "results"     # таблица, не победитель
