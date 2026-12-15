"""Модель экрана на реальных записях 06.12.2026 (сектор и фотофиниш)."""
import json
from pathlib import Path

from limit_arena.collector import demo
from limit_arena.collector.app import Collector, Config
from limit_arena.collector.rawlog import read_records
from limit_arena.screen.model import ScreenModel

FIX = Path(__file__).parent / "fixtures" / "lynx"


def replay(tmp_path, kind, pairs, on_step=None):
    """Каналы по реальному времени -> Сборщик -> модель экрана (как по сети)."""
    col = Collector(Config(home=tmp_path, kind=kind, raw=False))
    m = ScreenModel()
    m.apply(json.loads(col.snapshot_msg()), now=0)
    m.connected = True
    recs = [(t, ch, c) for ch, path in pairs for t, c in read_records(FIX / path, absolute=True)]
    for t, ch, data in sorted(recs, key=lambda r: r[0]):
        items = col.feed(ch, data)
        if items:
            m.apply({"type": "delta", "items": items}, now=t)
        if on_step:
            on_step(t, m)
    return m


def test_field_timer_then_result_on_screen(tmp_path):
    seen = []

    def step(t, m):
        v = m.view(now=t)
        if v["mode"] == "field" and v["name"] == "Софья Сучкова" and v["attempt"] == 1:
            st = (v["slot"], v["timerText"], v["result"], v["wind"])
            if not seen or seen[-1] != st:
                seen.append(st)

    replay(tmp_path, "field", [("results", "2026-12-06_sector1_hj_lj_women_results.raw"),
                               ("timer", "2026-12-06_sector1_hj_lj_women_timer.raw")], step)
    slots = [s[0] for s in seen]
    assert slots.index("timer") < slots.index("result")
    assert ("timer", "1:00", "", "") in seen
    assert seen[-1] == ("result", "", "8.20", "+0.3")


def test_field_high_jump_view(tmp_path):
    views = []

    def step(t, m):
        v = m.view(now=t)
        if v["mode"] == "field" and v["subtype"] == "jump_v":
            views.append(v)

    replay(tmp_path, "field", [("results", "2026-12-06_sector1_hj_lj_women_results.raw"),
                               ("timer", "2026-12-06_sector1_hj_lj_women_timer.raw")], step)
    assert all(v["height"] for v in views)                   # высота всегда на экране
    done = [v for v in views if v["slot"] == "result"]
    assert done and {v["markLabel"] for v in done} <= {"ВЗЯТА", "НЕУДАЧА", "ПРОПУСК"}
    pav = [v for v in views if v["name"] == "Павел Селиверстов"][-1]
    assert [h["height"] for h in pav["heights"]][:3] == ["1.00", "1.05", "1.10"]


def test_finish_statuses_last_and_no_negative_clock(tmp_path):
    modes = []

    def step(t, m):
        v = m.view(now=t)
        modes.append(v["mode"])

    m = replay(tmp_path, "finish", [("results", "2026-12-06_finish_two_boards_results.raw"),
                                    ("timer", "2026-12-06_finish_two_boards_timer.raw")], step)
    assert "clock" not in modes                              # «-7:47.6» не показывается
    v = m.view(now=10**10)
    assert v["mode"] == "results" and v["eventName"] == "Бег 60 · Девушки U18"
    assert [(r["place"], r["bib"], r["status"]) for r in v["rows"]][0] == ("1", "217", "")
    assert [r["status"] for r in v["rows"]][-2:] == ["ДК", "ФС"]
    assert [r["statusEn"] for r in v["rows"]][-2:] == ["DQ", "DQ"]
    assert v["rows"][0]["flag"] == "Br" and v["rows"][0]["surname"] == "ОТСКОКОВА"


def test_finish_clock_runs_then_stops_then_results(tmp_path):
    col = Collector(Config(home=tmp_path, kind="finish", raw=False))
    m = ScreenModel()
    m.apply(json.loads(col.snapshot_msg()), now=0)
    m.connected = True

    def feed(ch, text, t):
        items = col.feed(ch, text.encode("utf-16le"))
        m.apply({"type": "delta", "items": items}, now=t)

    start = [{"lane": 4, "bib": "301", "name": "ПЕТРОВ", "team": "Минск"}]
    feed("results", demo.finish_page("Starts", "ПРЕДВАРИТЕЛЬНЫЕ", "100 м", "", 1, 1, 1, start), 1.0)
    assert m.view(now=1.0)["mode"] == "start"
    feed("timer", demo.finish_time("0.1"), 2.0)
    feed("timer", demo.finish_time("5.3"), 7.2)
    v = m.view(now=7.3)
    assert v["mode"] == "clock" and v["clockText"] == "5.3"
    v = m.view(now=9.0)                                       # кадров нет > 1 с — часы встали
    assert v["mode"] == "clock" and v["clockStopped"] and v["clockText"] == "5.3"   # время держится
    res = [dict(start[0], place=1, time="10.21"), {"lane": 5, "bib": "302", "name": "СИДОРОВ", "place": 2, "time": "10.40"}]
    feed("results", demo.finish_page("Results", "ОФИЦИАЛЬНЫЕ", "100 м", "+1.2", 1, 1, 1, res), 12.0)
    v = m.view(now=12.0)
    assert v["mode"] == "finish" and v["rows"][0]["surname"] == "ПЕТРОВ"   # сначала победитель забега
    v = m.view(now=19.0)
    assert v["mode"] == "finish"                                          # победитель держится 10 с
    v = m.view(now=22.5)
    assert v["mode"] == "results" and v["official"] and v["wind"] == "+1.2"
    assert v["rows"][0]["time"] == "10.21"


def test_championship_last_official(tmp_path):
    col = Collector(Config(home=tmp_path, kind="finish", raw=False))
    m = ScreenModel()
    m.apply(json.loads(col.snapshot_msg()), now=0)
    items = col.feed("results", (FIX / "chrb2026_finishlynx_results_stream.bin").read_bytes())
    m.apply({"type": "delta", "items": items}, now=1)
    assert m.view(now=1)["mode"] == "finish"                     # сначала победитель 10 с
    v = m.view(now=12)
    assert v["mode"] == "results" and v["official"] and v["eventName"] == "Бег 400 шт · Мужчины"
    assert [r["time"] for r in v["rows"][:2]] == ["52.01", "56.00"]


def test_connection_lost_hides_running_clock(tmp_path):
    col = Collector(Config(home=tmp_path, kind="finish", raw=False))
    m = ScreenModel()
    m.apply(json.loads(col.snapshot_msg()), now=0)
    m.connected = True
    m.apply({"type": "delta", "items": col.feed("timer", demo.finish_time("3.4").encode("utf-16le"))}, now=1)
    assert m.view(now=1.2)["mode"] == "clock"
    m.connected = False
    v = m.view(now=1.2)
    assert v["mode"] != "clock" and v["clockText"] == ""


def test_names_and_flags():
    from limit_arena.screen.model import flag_key, split_name
    assert split_name("Дмитрий Карпук") == ("КАРПУК", "Д.")
    assert split_name("Анна Мирончик-Иванова") == ("МИРОНЧИК-ИВАНОВА", "А.")
    assert flag_key("Гродненская-г.Минск") == "Gr"           # первый регион
    assert flag_key("г.Минск") == "Mi" and flag_key("Литва") == "LTU" and flag_key("") == ""


def test_event_title():
    from limit_arena.screen.model import event_title
    assert event_title("Прыжок в высоту Мужчины") == "Прыжок в высоту · Мужчины"
    assert event_title("Бег 60 Девушки U18") == "Бег 60 · Девушки U18"
    assert event_title("100 м") == "100 м"


def test_time_as_lynx_sends_it():
    from limit_arena.screen.model import time_hundredths
    assert time_hundredths("56.441") == "56.441" and time_hundredths("56.444") == "56.444"   # равные по сотым
    assert time_hundredths("1.22") == "1.22" and time_hundredths("8:47.57") == "8:47.57"
    assert time_hundredths("12.9") == "12.90" and time_hundredths("") == ""


def test_camera_file_heat_without_number_is_not_clear(tmp_path):
    """Забег из файла камеры без номера (0-0-0) приходит с кодом 000-0-00, но с названием и строками."""
    col = Collector(Config(home=tmp_path, kind="finish", raw=False))
    m = ScreenModel()
    m.apply(json.loads(col.snapshot_msg()), now=0)
    m.connected = True
    res = [{"lane": 1, "bib": "1507", "name": "Enrique Torres", "team": "Silver Crk", "place": 1, "time": "8:47.57"}]
    page = demo.finish_page("Results", "", "Boys 3000 Meter", "", 0, 0, 0, res)
    m.apply({"type": "delta", "items": col.feed("results", page.encode("utf-16le"))}, now=1)
    v = m.view(now=1)
    assert v["mode"] == "finish" and v["rows"][0]["surname"] == "TORRES"     # оценён только победитель
    empty = demo.finish_page("Results", "", "", "", 0, 0, 0, [])
    m.apply({"type": "delta", "items": col.feed("results", empty.encode("utf-16le"))}, now=2)
    assert m.view(now=2)["mode"] == "idle"                    # настоящая очистка


def test_results_in_progress_show_only_evaluated(tmp_path):
    """Оценён только победитель — карточка победителя; не оценённые в таблицу не попадают."""
    col = Collector(Config(home=tmp_path, kind="finish", raw=False))
    m = ScreenModel()
    m.apply(json.loads(col.snapshot_msg()), now=0)
    m.connected = True
    lines = [{"lane": 6, "bib": "643", "name": "Angela Vaughn", "team": "TEXAS", "place": 1, "time": "12.80"},
             {"lane": 1, "bib": "436", "name": "Yolanda McCray", "team": "", "place": "", "time": ""},
             {"lane": 8, "bib": "53", "name": "Dawn Bowles", "team": "", "place": "", "time": ""}]
    page = demo.finish_page("Results", "", "100 Meter Hurdles Women", "+0.6", 17, 2, 1, lines)
    m.apply({"type": "delta", "items": col.feed("results", page.encode("utf-16le"))}, now=1)
    v = m.view(now=100)
    assert v["mode"] == "finish" and [r["surname"] for r in v["rows"]] == ["VAUGHN"]
    lines[1].update(place=2, time="12.95")
    page = demo.finish_page("Results", "", "100 Meter Hurdles Women", "+0.6", 17, 2, 1, lines)
    m.apply({"type": "delta", "items": col.feed("results", page.encode("utf-16le"))}, now=2)
    v = m.view(now=100)
    assert v["mode"] == "results" and [r["surname"] for r in v["rows"]] == ["VAUGHN", "MCCRAY"]


def test_field_podium_ranks_by_rules_not_stale_places(tmp_path):
    """Место из FieldLynx приходит при вызове и устаревает; итоги считаются по всем попыткам."""
    m = replay(tmp_path, "field", [("results", "2026-12-06_sector1_hj_lj_women_results.raw"),
                                   ("timer", "2026-12-06_sector1_hj_lj_women_timer.raw")])
    ev = next(e for e in m.data["events"] if e["subtype"] == "jump_v")
    rk = m.field_ranking(ev["event_no"], ev["round"], True)
    assert [(r["place"], r["name"].split()[-1], r["best"]) for r in rk][:2] == [(1, "Селиверстов", "1.25"), (2, "Сергеев", "1.10")]


def test_event_distance():
    from limit_arena.screen.model import event_distance
    assert event_distance("Бег 5000 м · Мужчины") == 5000
    assert event_distance("3000 м с/п юниоры U20") == 3000
    assert event_distance("Ходьба 20 км") == 20000
    assert event_distance("Эстафета 4х400") == 400
    assert event_distance("Бег 400 шт") == 400


def _race(tmp_path):
    col = Collector(Config(home=tmp_path, kind="finish", raw=False))
    m = ScreenModel()
    m.apply(json.loads(col.snapshot_msg()), now=0)
    m.connected = True
    st = {"t": 0.0}

    def feed(ch, text, t):
        m.apply({"type": "delta", "items": col.feed(ch, text.encode("utf-16le"))}, now=t)

    def run_to(t):                     # часы Lynx тикают каждые 0.5 с
        while st["t"] + 0.5 <= t:
            st["t"] += 0.5
            feed("timer", demo.finish_time(f"{st['t']:.1f}"), st["t"])
    return m, feed, run_to


def test_long_race_clock_with_leaders_then_winner_then_results(tmp_path):
    """800 м и дальше (решение 15.12.2026): бегущее время крупно, под ним 1–3 места; время встало —
    победитель 10 с, затем результаты."""
    m, feed, run_to = _race(tmp_path)
    run_to(100.0)
    p1 = [{"lane": 1, "bib": "1", "name": "ПЕТРОВ", "place": 1, "time": "14:01.20"}]
    feed("results", demo.finish_page("Results", "ПРЕДВАРИТЕЛЬНЫЕ", "Бег 5000 м", "", 1, 1, 1, p1), 100.2)
    run_to(101.0)
    v = m.view(now=101.0)
    assert v["mode"] == "clock" and v["clockText"] == "101.0" and [r["surname"] for r in v["leaders"]] == ["ПЕТРОВ"]
    p2 = p1 + [{"lane": 2, "bib": "2", "name": "СИДОРОВ", "place": 2, "time": "14:15.30"}]
    feed("results", demo.finish_page("Results", "ПРЕДВАРИТЕЛЬНЫЕ", "Бег 5000 м", "", 1, 1, 1, p2), 115.2)
    run_to(116.0)
    v = m.view(now=116.0)
    assert v["mode"] == "clock" and [r["surname"] for r in v["leaders"]] == ["ПЕТРОВ", "СИДОРОВ"]
    assert m.view(now=118.0)["mode"] == "finish"                        # время встало — победитель
    assert m.view(now=127.5)["mode"] == "results"                       # через 10 с — результаты


def test_long_race_provisional_plate(tmp_path):
    m, feed, run_to = _race(tmp_path)
    feed("results", demo.finish_page("Starts", "", "Бег 800 м", "", 1, 1, 1,
                                     [{"lane": 1, "bib": "1", "name": "ПЕТРОВ", "place": "", "time": ""}]), 0.1)
    run_to(110.0)
    m.apply({"type": "delta", "items": [{"type": "provisional", "text": "1:50.0"}]}, now=110.1)
    v = m.view(now=110.2)
    assert v["mode"] == "clock" and v["leaders"][0]["provisional"] and v["leaders"][0]["time"] == "1:50.00"


def test_sprint_provisional_big_then_winner(tmp_path):
    m, feed, run_to = _race(tmp_path)
    feed("results", demo.finish_page("Starts", "", "Бег 100 м", "", 1, 1, 1,
                                     [{"lane": 4, "bib": "1", "name": "ПЕТРОВ", "place": "", "time": ""}]), 0.1)
    run_to(11.0)
    m.apply({"type": "delta", "items": [{"type": "provisional", "text": "10.4"}]}, now=11.1)
    v = m.view(now=11.2)
    assert v["mode"] == "clock" and v["provisional"] == "10.40" and v["clockStopped"]
    p = [{"lane": 4, "bib": "1", "name": "ПЕТРОВ", "place": 1, "time": "10.41"},
         {"lane": 5, "bib": "2", "name": "СИДОРОВ", "place": 2, "time": "10.55"}]
    feed("results", demo.finish_page("Results", "ПРЕДВАРИТЕЛЬНЫЕ", "Бег 100 м", "", 1, 1, 1, p), 13.0)
    run_to(14.0)
    assert m.view(now=14.0)["mode"] == "finish"
    run_to(24.0)
    assert m.view(now=24.0)["mode"] == "results"


def test_short_race_unchanged(tmp_path):
    m, feed, run_to = _race(tmp_path)
    run_to(110.0)
    p = [{"lane": 1, "bib": "1", "name": "ПЕТРОВ", "place": 1, "time": "47.20"},
         {"lane": 2, "bib": "2", "name": "СИДОРОВ", "place": 2, "time": "48.00"}]
    feed("results", demo.finish_page("Results", "ПРЕДВАРИТЕЛЬНЫЕ", "Бег 400 м", "", 1, 1, 1, p), 110.2)
    run_to(111.0)
    assert m.view(now=111.0)["mode"] == "finish"
    run_to(125.0)
    assert m.view(now=125.0)["mode"] == "results"


def test_finish_clock_started_mid_way_or_corrected_from_picture(tmp_path):
    """Время запущено «с ходу» (не с нуля) или исправлено с картинки на идущих часах — это старт."""
    col = Collector(Config(home=tmp_path, kind="finish", raw=False))
    m = ScreenModel()
    m.apply(json.loads(col.snapshot_msg()), now=0)
    m.connected = True

    def feed(ch, text, t):
        items = col.feed(ch, text.encode("utf-16le"))
        m.apply({"type": "delta", "items": items}, now=t)

    start = [{"lane": 4, "bib": "301", "name": "ПЕТРОВ", "team": "Минск"}]
    res = [dict(start[0], place=1, time="10.21")]
    feed("results", demo.finish_page("Results", "ОФИЦИАЛЬНЫЕ", "100 м", "", 1, 1, 1, res), 1.0)
    t = 30.0
    for i in range(20):                                      # часы идут с 47.0 после паузы — старт
        feed("timer", demo.finish_time(f"{47 + i * 0.1:.1f}"), t + i * 0.1)
    assert m.view(now=t + 2.0)["mode"] == "clock"
    started = m.clock_started_at
    t2 = t + 5.0                                             # исправили старт с картинки: 51.9 -> 3.4
    feed("timer", demo.finish_time("51.9"), t2)
    feed("timer", demo.finish_time("3.4"), t2 + 0.1)
    assert m.clock_started_at > started and m.view(now=t2 + 0.2)["clockText"] == "3.4"
