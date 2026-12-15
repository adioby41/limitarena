"""QML экрана грузится и рисует все режимы без ошибок и предупреждений (без монитора)."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
QtGui = pytest.importorskip("PySide6.QtGui")

from PySide6.QtCore import QCoreApplication, QEventLoop, QTimer  # noqa: E402

from limit_arena.screen.bridge import ScreenView, make_view  # noqa: E402

FIELD = {"mode": "field", "subtype": "jump_h", "eventName": "Прыжок в длину", "bib": "294",
         "name": "Софья Сучкова", "team": "Гродненская", "place": "1", "attempt": 2,
         "slot": "timer", "timerText": "57", "timerSeconds": 57, "timerTotal": 60,
         "timerFrac": 0.95, "timerLow": False, "result": "", "wind": "", "windOver": False,
         "height": "", "lastMark": "", "markLabel": "",
         "series": [{"n": 1, "mark": "8.20", "wind": "+0.3", "windOver": False, "best": True}],
         "best": "8.20", "connected": True, "surname": "МИРОНЧИК-ИВАНОВА", "initial": "С.",
         "flag": "Gr", "flagLabel": "ГРО", "marks": ""}
ROW1 = {"place": "1", "lane": "3", "bib": "217", "name": "Лиза Отскокова", "team": "Брестская",
        "time": "5.15", "delta": "", "status": "", "statusEn": "", "reaction": "", "reactionWarn": False,
        "surname": "ОТСКОКОВА", "initial": "Л.", "flag": "Br", "flagLabel": "БРЕ"}
ROWS = [ROW1] + [dict(ROW1, place=str(i), lane=str(i), time=f"5.{20+i}", surname=f"БЕГУНОВА{i}") for i in range(2, 7)] + \
       [dict(ROW1, place="", lane="8", time="", status="ФС", statusEn="DQ", surname="ПЛАНКИНА", flag="LTU")]
VIEWS = [
    {"mode": "idle", "timeOfDay": "1:22:35", "connected": True},
    FIELD,
    dict(FIELD, slot="result", result="X", wind=""),
    dict(FIELD, subtype="throw", slot="result", result="12.12"),
    dict(FIELD, subtype="jump_v", slot="result", height="1.20", lastMark="O", markLabel="ВЗЯТА", marks="XO",
         heights=[{"height": "1.20", "marks": "XO"}]),
    dict(FIELD, subtype="jump_v", slot="timer", height="1.94", marks="X", timerText="2:45", timerLow=False),
    dict(FIELD, subtype="jump_v", slot="timer", height="1.20", marks="X", timerText="12", timerLow=True, timerFrac=0.2),
    {"mode": "start", "eventName": "Бег 60 Девушки U18", "heatLabel": "Забег 2", "official": False, "wind": "",
     "windOver": False, "clockText": "", "message": "", "connected": True, "rows": ROWS},
    {"mode": "finish", "eventName": "Бег 60 Девушки U18", "heatLabel": "Забег 2", "official": False, "wind": "",
     "windOver": False, "clockText": "", "message": "", "connected": True, "rows": ROWS},
    {"mode": "clock", "eventName": "400 м с/б", "heatLabel": "Забег 1", "clockText": "52.3", "clockStopped": True,
     "rows": [], "official": False, "wind": "", "windOver": False, "message": "", "connected": True},
    {"mode": "clock", "eventName": "100 м", "heatLabel": "Забег 1", "clockText": "10.8", "clockStopped": True,
     "provisional": "10.43", "leaders": [], "rows": [], "official": False, "wind": "", "windOver": False,
     "message": "", "connected": True},
    {"mode": "clock", "eventName": "Бег 800 м", "heatLabel": "Забег 1", "clockText": "1:51.3", "clockStopped": False,
     "provisional": "", "leaders": [{"place": "1", "surname": "", "initial": "", "time": "1:50.00", "provisional": True}],
     "rows": [], "official": False, "wind": "", "windOver": False, "message": "", "connected": True},
    {"mode": "clock", "eventName": "Бег 5000 м", "heatLabel": "Забег 1", "clockText": "14:21.3", "clockStopped": False,
     "provisional": "", "leaders": [dict(ROW1, place="1", time="14:01.20"), dict(ROW1, place="2", surname="ПЕТРОВА", time="14:15.30"),
                                    dict(ROW1, place="3", surname="СИДОРОВА", time="14:20.02")],
     "rows": [], "official": False, "wind": "", "windOver": False, "message": "", "connected": True},
    {"mode": "results", "eventName": "Бег 60", "heatLabel": "Забег 2", "official": True,
     "wind": "+0.6", "windOver": False, "clockText": "", "message": "Награждение", "connected": False,
     "rows": ROWS},
    {"mode": "winner", "eventName": "Прыжок в длину · Женщины", "surname": "СУЧКОВА", "initial": "С.",
     "flag": "Gr", "flagLabel": "ГРО", "result": "6.84", "connected": True},
    {"mode": "top3", "eventName": "Бег 60 · Девушки U18", "connected": True,
     "rows": [{"place": "1", "surname": "ОТСКОКОВА", "result": "7.41"}, {"place": "2", "surname": "МИРОНЧИК-ИВАНОВА", "result": "7.58"},
              {"place": "3", "surname": "ШАГОВА", "result": "7.63"}]},
    {"mode": "text", "text": "Награждение через 10 минут", "connected": True},
    {"mode": "blank", "connected": True},
    {"mode": "countdown", "title": "Бег 100 м · Женщины", "at": 4102444800, "connected": True},
    {"mode": "ruler", "from": 3, "to": 10, "flip": False, "bg": "", "eventName": "Прыжок в длину", "connected": True,
     "marks": [{"kind": "1", "value": 8.0, "mark": "8.00"}, {"kind": "2", "value": 7.5, "mark": "7.50"},
               {"kind": "nr", "value": 8.38, "mark": "8.38"}],
     "current": {"kind": "cur", "value": 7.1, "mark": "7.10", "surname": "ПЕТРОВ", "initial": "И.", "team": "Минская",
                 "place": 3, "attempt": 2, "wind": "-0.4"}},
    {"mode": "ruler", "from": 3, "to": 10, "flip": True, "bg": "", "marks": [], "connected": True},
    {"mode": "intro", "stage": "title", "title": "Бег 60 м · Женщины", "subtitle": "Финал", "count": 8, "runKind": "finish", "connected": True},
    {"mode": "intro", "stage": "athlete", "title": "Бег 60 м · Женщины", "count": 8, "index": 4, "runKind": "finish",
     "order": "4", "bib": "154", "surname": "МИРОНЧИК-ИВАНОВА", "firstname": "Ольга", "team": "Гомельская",
     "pb": "7.21", "sb": "7.30", "connected": True},
    {"mode": "slider", "items": ["logo.png"], "sec": 3, "connected": True},
    {"mode": "table", "connected": True, "title": "Бег 400 м · Мужчины", "subtitle": "Общая таблица",
     "columns": [{"key": "place", "w": 7, "kind": "place"}, {"key": "name", "w": 50, "kind": "name"},
                 {"key": "team", "w": 14, "kind": "team"}, {"key": "a0", "label": "1", "w": 8, "align": "center", "kind": "attempt"},
                 {"key": "result", "w": 15, "align": "right", "kind": "result"}, {"key": "mark", "w": 6, "kind": "mark"}],
     "rows": [{"place": str(i), "surname": "ИВАНОВ", "initial": "П.", "team": "МИН", "a0": "X", "result": "47.10",
               "mark": "Q"} for i in range(1, 14)]},
    {"mode": "chase", "connected": True, "clockText": "14:12.3", "eventName": "Бег 5000 м", "heatLabel": "Забег 1",
     "rows": [{"place": "1", "surname": "БОСКИН", "time": "14:01.20"}, {"place": "2", "surname": "ЛАПУН", "time": "14:15.30"}]},
    {"mode": "media", "media": "logo.png", "mediaKind": "image", "connected": True},
    {"mode": "clock", "eventName": "100 м", "heatLabel": "Забег 1", "clockText": "7.6", "rows": [],
     "official": False, "wind": "", "windOver": False, "message": "", "connected": True},
]


@pytest.fixture(scope="module")
def app():
    return QtGui.QGuiApplication.instance() or QtGui.QGuiApplication([])


def settle(ms=150):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


@pytest.mark.parametrize("layout,size", [("standard", (960, 540)), ("compact", (336, 168)), ("standard", (1920, 1080))])
def test_all_modes_render_without_qml_warnings(app, layout, size):
    sv = ScreenView()
    v = make_view(sv, layout)
    warnings = []
    v.engine().warnings.connect(lambda ws: warnings.extend(w.toString() for w in ws))
    v.resize(*size)
    v.show()
    for view in VIEWS:
        sv.set_data(view)
        settle()
        img = v.grabWindow()
        assert img.width() == size[0] and img.height() == size[1]
    v.close()
    QCoreApplication.processEvents()
    v.deleteLater()                      # удалить окно сейчас, а не при случайной сборке мусора
    QCoreApplication.processEvents()
    assert warnings == []
