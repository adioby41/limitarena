"""Время победителя по limit_stop_time (2031) и реакция ReacTime в забеге фотофиниша."""
from limit_arena.collector.app import Collector, Config
from limit_arena.collector.reactime import parse_reply
from limit_arena.lynx.finishlynx import HeatHeader, HeatPage, RunLine, RunTime


def col(tmp_path):
    return Collector(Config(home=tmp_path, kind="finish", announce=False))


def line(lane, bib, name, reaction=""):
    return RunLine("", lane, bib, name, "Минская", "", "", "", "", "", "", reaction, "", "", "")


def start_page():
    h = HeatHeader("UNOFFICIAL", "60 м М", "", "30", "1", "2", "030-1-02", "AUTO", "2")
    return HeatPage("start", h, [line("4", "5", "Иванов Иван"), line("5", "6", "Петров Пётр")])


def test_provisional_after_stop_lags(tmp_path):
    c = col(tmp_path)
    st = c.state
    assert st.apply(RunTime("6.5")) and not st.provisional
    st.apply_stop(RunTime("6.5"))
    st.apply(RunTime("6.9"))
    st.apply_stop(RunTime("6.98"))                       # первый луч: limit_stop_time замер
    assert not st.provisional
    d = st.apply(RunTime("7.3"))                         # бегущее ушло на 0,32 — ещё нет
    assert not st.provisional
    d = st.apply(RunTime("7.6"))                         # 0,62 > 0,5 — победитель пересёк
    assert st.provisional == "6.98" and any(x["type"] == "provisional" and x["text"] == "6.98" for x in d)
    assert st.timer_delta()["provisional"] == "6.98"
    d = st.apply(RunTime("-0:05.0"))                     # новый забег
    assert st.provisional == "" and any(x["type"] == "provisional" and x["text"] == "" for x in d)


def test_no_stop_board_no_provisional(tmp_path):
    st = col(tmp_path).state
    for t in ("1.0", "5.0", "9.0"):
        st.apply(RunTime(t))
    assert st.provisional == ""


def test_reaction_into_current_heat(tmp_path):
    c = col(tmp_path)
    c.state.apply(start_page())
    h = parse_reply("\x01RRP\x0230,1,2,60 м М\r\n,5,4,Иванов,Иван,Минская,0.087\r\n,6,5,Петров,Пётр,Минская,0.143\r\n\x04")
    d = c.apply_reaction(h)
    r = next(x for x in d if x["type"] == "reaction")
    assert r["key"] == ["30", "1", "2"] and r["rows"][0]["false_start"] and not r["rows"][1]["false_start"]
    heat = next(x for x in d if x["type"] == "heat")
    assert [l["reaction"] for l in heat["lines"]] == ["0.087", "0.143"]
    snap = c.state.snapshot()
    assert snap["heats"][0]["lines"][0]["reaction"] == "0.087"


def test_reaction_before_heat_kept(tmp_path):
    c = col(tmp_path)
    c.apply_reaction(parse_reply("\x01RRP\x0230,1,2,x\r\n,5,4,Иванов,Иван,Минская,0.150\r\n\x04"))
    d = c.state.apply(start_page())
    assert d[0]["lines"][0]["reaction"] == "0.150"


def test_stop_channel_not_sent_to_portal(tmp_path):
    c = col(tmp_path)
    assert c._portal_ch("stop") is None and "stop" in c.channels
