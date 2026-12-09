"""Программа вывода: основной экран, очередь, live важнее очереди; таблицы большого экрана."""
from limit_arena.screen.model import ScreenModel
from limit_arena.screen.program import Program
from limit_arena.screen import tables as T


def _render(it):
    if it["what"] == "live":
        return None
    if it["what"] == "field" and it.get("event_no") == "none":
        return None                                   # данных нет — пропуск
    return {"mode": it["what"], "rows": [1] * int(it.get("n", 0)), "id": it.get("text", it["what"])}


def test_queue_then_main_and_live_interrupts():
    p = Program({"what": "slider", "items": ["a.png", "b.png"], "sec": 3},
                [{"what": "text", "text": "A", "sec": 5}, {"what": "field", "event_no": "none"},
                 {"what": "text", "text": "B", "sec": 5}])
    v, o = p.current(0, False, _render)
    assert o == "queue" and v["id"] == "A"
    v, o = p.current(3, True, _render)                 # забег — live, очередь стоит
    assert o == "live" and v is None
    v, o = p.current(4, False, _render)                # А заново целиком
    assert v["id"] == "A"
    v, o = p.current(9.5, False, _render)              # пропустили пустой пункт — B
    assert v["id"] == "B"
    v, o = p.current(15, False, _render)               # очередь кончилась — основной экран
    assert o == "main" and v["mode"] == "slider"


def test_loop_and_pin_and_live_main():
    p = Program({"what": "live"}, [{"what": "text", "text": "A", "sec": 2}, {"what": "text", "text": "B", "sec": 2}], loop=True)
    assert p.current(0, False, _render)[0]["id"] == "A"
    assert p.current(2.5, False, _render)[0]["id"] == "B"
    assert p.current(5, False, _render)[0]["id"] == "A"   # по кругу
    p.pin = {"what": "text", "text": "PIN"}
    assert p.current(6, True, _render)[1] == "pin"         # «показать сейчас» — даже во время забега
    p.pin = None
    p.set(items=[])
    assert p.current(7, False, _render) == (None, "live")


def test_table_duration_by_pages():
    p = Program(None, [{"what": "summary"}])
    assert p._duration({"what": "summary"}, {"mode": "table", "rows": [0] * 25}) == 3 * 8 + 1


def _run_model():
    m = ScreenModel()
    m.kind = "finish"
    m.data = {"heats": [], "events": []}
    times = {1: ["47.10", "47.90", "48.50", "49.00"], 2: ["47.50", "48.00", "48.20", "50.00"]}
    for h, ts in times.items():
        lines = [{"place": str(i + 1), "lane": str(i + 3), "bib": f"{h}{i}", "name": f"Имя{h}{i} ФАМИЛИЯ{h}{i}",
                  "team": "Минская", "time": t} for i, t in enumerate(ts)]
        lines.append({"place": "", "lane": "8", "bib": f"{h}9", "name": f"Сошёл ДНФ{h}", "team": "",
                      "time": "", "status_text": "DNF"})
        m.data["heats"].append({"event_no": "5", "round": "1", "heat": str(h), "kind": "results",
                                "name": "Бег 400 м · Мужчины", "wind": "", "official": 1, "lines": lines})
    return m


def test_round_summary_and_final_lineup():
    m = _run_model()
    s = T.round_summary(m, "5", "1")
    assert [r["result"] for r in s["rows"][:3]] == ["47.10", "47.50", "47.90"]
    assert s["rows"][-1]["result"] == "DNF" and s["rows"][-1]["place"] == ""
    f = T.final_lineup(m, "5", "1", 2, 2)
    got = [(r["surname"], r["mark"]) for r in f["rows"]]
    assert got == [("ФАМИЛИЯ10", "Q"), ("ФАМИЛИЯ20", "Q"), ("ФАМИЛИЯ11", "Q"), ("ФАМИЛИЯ21", "Q"),
                   ("ФАМИЛИЯ22", "q"), ("ФАМИЛИЯ12", "q")]
    assert [c["key"] for c in T.heat_table(m, "5", "1", "2")["columns"]][:2] == ["place", "bib"]   # результаты — без дорожки
    assert T.catalog(m)[0]["heats"] == ["1", "2"]


def test_high_jump_shows_last_nine_heights():
    m = ScreenModel()
    m.kind = "field"
    hts = [f"{1.50 + 0.03 * i:.2f}" for i in range(12)]
    vert = [{"event_no": "7", "round": "3", "bib": "1", "seq": i, "height": h,
             "marks": "XO" if i < 2 else ("O" if i < 11 else "XXX")} for i, h in enumerate(hts)]
    vert += [{"event_no": "7", "round": "3", "bib": "2", "seq": i, "height": h,
              "marks": "O" if i < 1 else "XXX"} for i, h in enumerate(hts[:2])]
    m.data = {"events": [{"event_no": "7", "round": "3", "flight": "1", "name": "Прыжок в высоту", "subtype": "jump_v"}],
              "attempts": [], "vertical": vert,
              "roster": {"7|3": {"1": {"bib": "1", "name": "Анна ЖУК", "team": "Минская"},
                                 "2": {"bib": "2", "name": "Ирина ЛЯХ", "team": "Минская"}}}}
    t = T.field_table(m, "7", "3")
    assert [c["label"] for c in t["columns"] if c.get("kind") == "attempt"] == hts[3:]
    early = t["rows"][1]                       # выбыла на 1.53 — в видимых высотах пусто, есть место и результат
    assert early["place"] == "2" and early["result"] == hts[0] and all(early[f"a{i}"] == "" for i in range(9))


def test_live_pauses_program_until_resume():
    p = Program({"what": "slider", "items": ["a.png"]}, [{"what": "text", "text": "A", "sec": 5}])
    assert p.current(0, False, _render)[1] == "queue"
    p.paused = True                                     # «Live» в Контроллере
    assert p.current(1, False, _render) == (None, "live")
    p.paused = False                                    # «Продолжить»
    assert p.current(2, False, _render)[1] == "queue"
    p.paused = True
    p.set(items=[])                                     # сохранили программу — снова работает
    assert not p.paused and p.current(3, False, _render)[1] == "main"


def test_plan_item_by_time_shows_for_its_seconds_then_queue():
    """План: пункт со временем (таблица, слайдер) — из расписания, на свои секунды, раньше очереди."""
    from limit_arena.screen.program import Program
    from limit_arena.screen.schedule import clean
    sch = clean([{"at": "14:30", "widget": "item", "item": {"what": "slider", "items": ["a.png"], "sec": 5}},
                 {"at": "15:00", "widget": "item", "item": {"what": "nope"}}])
    assert len(sch) == 1 and sch[0]["item"]["what"] == "slider"
    p = Program(items=[{"what": "logo", "sec": 10}])
    render = lambda it: {"mode": it["what"]}
    assert p.current(0, False, render)[0]["mode"] == "logo"
    p.timed.append(sch[0]["item"])
    assert p.current(1, False, render)[0]["mode"] == "slider"
    assert p.current(5.5, False, render)[0]["mode"] == "slider"
    assert p.current(6.5, False, render)[0]["mode"] == "logo" and not p.timed
