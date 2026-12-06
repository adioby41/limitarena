"""Окно Контроллера грузится и рисует экраны без предупреждений QML (без монитора)."""
import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")
QtGui = pytest.importorskip("PySide6.QtGui")

from PySide6.QtCore import QEventLoop, QTimer  # noqa: E402

from limit_arena.control.app import ControlBridge, make_window  # noqa: E402
from limit_arena.control.core import ControlCore  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QtGui.QGuiApplication.instance() or QtGui.QGuiApplication([])


def settle(ms=300):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def test_control_window_renders(app, tmp_path):
    core = ControlCore(discovery_port=0)
    core.screens = {
        "10.0.0.2:8094": {"addr": "10.0.0.2:8094", "name": "Табло сектор 1", "online": True, "connected": True,
                          "collector": "ws://10.0.0.1:8101", "node": "Сектор 1", "override": "",
                          "view": {"mode": "field", "subtype": "jump_v", "eventName": "Прыжок в высоту · Мужчины",
                                   "surname": "СЕЛИВЕРСТОВ", "place": "1", "slot": "timer", "timerText": "57",
                                   "timerFrac": 0.9, "height": "1.20", "marks": "X", "connected": True}},
        "10.0.0.3:8094": {"addr": "10.0.0.3:8094", "name": "Большой экран", "online": False,
                          "collector": "ws://10.0.0.1:8092", "view": {"mode": "idle"}},
    }
    core.version = 1
    bridge = ControlBridge(core)
    win = make_window(bridge)
    warnings = []
    win.engine().warnings.connect(lambda ws: warnings.extend(w.toString() for w in ws))
    win.show()
    settle(800)
    img = win.grabWindow()
    assert img.width() > 0 and len(bridge.get_screens()) == 2
    # без ключа: заслонка «Нужен ключ», команды экранам не уходят
    from PySide6.QtCore import QObject
    from limit_arena.licence import Guard
    gate = win.rootObject().findChild(QObject, "keyGate")
    assert gate.property("visible") is False
    bridge.set_guard(Guard(tmp_path))
    settle(300)
    assert gate.property("visible") is True and core.locked
    assert bridge.applyKey("LIMIT-AAAA") != ""
    if os.environ.get("LIMIT_SHOT"):
        win.grabWindow().save(os.environ["LIMIT_SHOT"])
    win.close()
    assert warnings == []
