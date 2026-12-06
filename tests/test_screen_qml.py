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
         "best": "8.20", "connected": True}
VIEWS = [
    {"mode": "idle", "timeOfDay": "1:22:35", "connected": True},
    FIELD,
    dict(FIELD, slot="result", result="X", wind=""),
    dict(FIELD, subtype="throw", slot="result", result="12.12"),
    dict(FIELD, subtype="jump_v", slot="result", height="1.20", lastMark="O", markLabel="ВЗЯТА",
         heights=[{"height": "1.20", "marks": "XO"}]),
    {"mode": "results", "eventName": "Бег 60", "heatLabel": "Забег 2", "official": True,
     "wind": "+0.6", "windOver": False, "clockText": "", "message": "Награждение", "connected": False,
     "rows": [{"place": "1", "lane": "3", "bib": "217", "name": "Лиза Отскокова", "team": "Брестская",
               "time": "5.15", "delta": "", "status": "", "reaction": "", "reactionWarn": False},
              {"place": "", "lane": "1", "bib": "215", "name": "Ирина Планкина", "team": "Могилевская",
               "time": "", "delta": "", "status": "ФС", "reaction": "", "reactionWarn": False}]},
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


@pytest.mark.parametrize("layout,size", [("standard", (960, 540)), ("compact", (336, 168))])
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
    assert warnings == []
