"""Снимки экранов LIMIT по реальным записям, без монитора.

python -I tools/render_screens.py OUT_DIR
Нужен QT_QPA_PLATFORM=offscreen (скрипт ставит сам).
"""
import json
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402

from limit_arena.collector.app import Collector, Config  # noqa: E402
from limit_arena.collector.rawlog import read_records  # noqa: E402
from limit_arena.screen.bridge import ScreenView, make_view  # noqa: E402
from limit_arena.screen.model import ScreenModel  # noqa: E402

FIX = ROOT / "tests" / "fixtures" / "lynx"


def moments(kind, pairs, pick):
    """Прогон записи по реальному времени; pick(view) -> имя снимка или None."""
    col = Collector(Config(home=Path(tempfile.mkdtemp()), kind=kind, raw=False))
    m = ScreenModel()
    m.apply(json.loads(col.snapshot_msg()), now=0)
    m.connected = True
    recs = [(t, ch, c) for ch, p in pairs for t, c in read_records(FIX / p, absolute=True)]
    out = {}
    for t, ch, data in sorted(recs, key=lambda r: r[0]):
        items = col.feed(ch, data)
        if items:
            m.apply({"type": "delta", "items": items}, now=t)
        v = m.view(now=t)
        name = pick(v)
        if name and name not in out:
            out[name] = v
    return out, m


def main(out_dir: Path):
    out_dir.mkdir(parents=True, exist_ok=True)
    field_pairs = [("results", "2026-12-06_sector1_hj_lj_women_results.raw"),
                   ("timer", "2026-12-06_sector1_hj_lj_women_timer.raw")]

    def pick_field(v):
        if v["mode"] != "field":
            return None
        if v["subtype"] == "jump_h" and v["slot"] == "timer" and v["timerSeconds"] and v["timerSeconds"] <= 57:
            return "long_jump_timer"
        if v["subtype"] == "jump_h" and v["slot"] == "result" and v["wind"]:
            return "long_jump_result"
        if v["subtype"] == "jump_v" and v["slot"] == "timer" and v["name"] == "Павел Селиверстов" and v["height"] == "1.20":
            return "high_jump_timer"
        if v["subtype"] == "jump_v" and v["slot"] == "result" and v["name"] == "Павел Селиверстов" and v["height"] == "1.20":
            return "high_jump_mark"
        return None

    views, _ = moments("field", field_pairs, pick_field)
    shot_pairs = [("results", "2026-12-06_sector1_shotput_results.raw")]
    v2, _ = moments("field", shot_pairs,
                    lambda v: "shot_put_result" if v["mode"] == "field" and v.get("result") == "12.12" else None)
    views.update(v2)

    # Бег: результаты со статусами (запись двух табло) и чемпионат РБ (официальные)
    _, m = moments("finish", [("results", "2026-12-06_finish_two_boards_results.raw")], lambda v: None)
    views["run_results_statuses"] = m.view(now=10**10)
    col = Collector(Config(home=Path(tempfile.mkdtemp()), kind="finish", raw=False))
    mm = ScreenModel()
    mm.apply(json.loads(col.snapshot_msg()), now=0)
    mm.apply({"type": "delta", "items": col.feed("results", (FIX / "chrb2026_finishlynx_results_stream.bin").read_bytes())}, now=1)
    views["run_results_official"] = mm.view(now=1)
    clock = dict(views["run_results_official"], mode="clock", clockText="38.4")
    views["run_clock"] = clock

    app = QGuiApplication.instance() or QGuiApplication(sys.argv)
    sv = ScreenView()
    jobs = []
    for name, v in views.items():
        jobs.append((name + "_16x9", v, "standard", 960, 540))
        jobs.append((name + "_led336x168", v, "compact", 672, 336))
    win = {}

    def run(i=0):
        try:
            _run(i)
        except Exception as e:          # ошибка внутри Qt не должна вешать скрипт
            print("ERROR:", e)
            app.exit(1)

    def _run(i):
        if i >= len(jobs):
            app.quit()
            return
        name, v, layout, w, h = jobs[i]
        sv.set_data(v)
        if layout not in win:
            win[layout] = make_view(sv, layout)
        q = win[layout]
        q.resize(w, h)
        q.show()

        def grab():
            q.grabWindow().save(str(out_dir / f"{name}.png"))
            run(i + 1)
        QTimer.singleShot(1200, grab)        # анимации кольца и шрифты успевают дойти

    QTimer.singleShot(100, run)
    app.exec()
    print("\n".join(sorted(p.name for p in out_dir.glob("*.png"))))


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "screens"))
