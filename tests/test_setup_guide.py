"""Мастер «Что настроить?»: данные шагов и окно (offscreen)."""
import os

from limit_arena.collector import hub as H
from limit_arena.collector import setup_guide as G


def test_build_without_hub():
    progs = G.build(None, sector=12)
    assert [p.pid for p in progs] == ["finish", "field", "verilynx", "reactime", "portal"]
    field = progs[1]
    vals = [i.value for s in field.steps for i in s.items]
    assert "127.0.0.1 : 2012" in vals and "127.0.0.1 : 2052" in vals and "127.0.0.1 : 1950" in vals
    fin = [i.value for s in progs[0].steps for i in s.items]
    assert "127.0.0.1 : 2031" in fin and "7100" in fin
    assert any(i.value == "127.0.0.1 : 1998" for s in progs[3].steps for i in s.items)


def test_states_from_hub(tmp_path):
    hub = H.Hub(tmp_path, make_collector=lambda *a: None)
    hub.verilynx = True
    hub.rt.connected = True
    progs = {p.pid: p for p in G.build(hub, 1)}
    assert progs["verilynx"].state[0] == G.OK and progs["reactime"].state[0] == G.OK
    assert progs["finish"].state[0] == G.WAIT


def test_memo_and_copy():
    html = G.memo_html(G.build(None, 3), "1.0.8")
    assert "limit_arena_finish.lss" in html and "2003" in html and "v1.0.8" in html
    from limit_arena.collector.setup_window import copy_text
    assert copy_text("127.0.0.1 : 2000") == "2000" and copy_text("limit_arena_finish.lss") == "limit_arena_finish.lss"


def test_dialog_builds(tmp_path):
    """В отдельном процессе: в общем прогоне уже есть QGuiApplication (тесты QML), виджетам нужен QApplication."""
    import subprocess
    import sys
    code = """
import os, sys
from pathlib import Path
os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PySide6.QtWidgets import QApplication
app = QApplication([])
from limit_arena.collector import hub as H
from limit_arena.collector.setup_window import SetupDialog
tmp = Path(sys.argv[1])
hub = H.Hub(tmp, make_collector=lambda *a: None)
d = SetupDialog(None, tmp, lambda: hub, lambda: None, "1.0.8")
assert d.stack.currentIndex() == 0 and d.pick.layout().count() == 5
d.open_program("field")
assert d.stack.currentIndex() == 1 and d.title.text().startswith("FieldLynx")
d.sector.setValue(11)
assert d.title.text() == "FieldLynx · сектор 11", d.title.text()
d.show_pick()
assert d.stack.currentIndex() == 0
print("OK")
"""
    env = dict(os.environ, PYTHONPATH=str(__import__("pathlib").Path(__file__).parents[1] / "src"))
    r = subprocess.run([sys.executable, "-c", code, str(tmp_path)], capture_output=True, text=True, timeout=60, env=env)
    assert "OK" in r.stdout, r.stderr[-2000:]
