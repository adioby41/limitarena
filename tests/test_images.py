import asyncio
import json
import os
import sqlite3

import pytest

from limit_arena.collector import images as I


def test_parse_names():
    assert I.parse_name("001-1-01.jpg") == ("finish", (1, 1, 1))
    assert I.parse_name("Photo 012-3-02.JPEG") == ("finish", (12, 3, 2))
    assert I.parse_name("015-1-01_121_2.jpg") == ("field", (15, 1, 1, "121", 2))
    assert I.parse_name("015-1-01 121-2.png") == ("field", (15, 1, 1, "121", 2))
    assert I.parse_name("001-1-01.lif") is None
    assert I.parse_name("logo.jpg") is None
    assert I.parse_name("2026 001-1-01.jpg") is None


def test_image_url():
    assert I.image_url("wss://portal.bfla.eu/ws/lynx-ingest/") == "https://portal.bfla.eu/lynx/ingest/image/"
    assert I.image_url("ws://127.0.0.1:9000/ws/lynx-ingest/") == "http://127.0.0.1:9000/lynx/ingest/image/"


def test_folder_setting(tmp_path):
    lynx = tmp_path / "lynx"
    lynx.mkdir()
    assert I.resolve_folder(tmp_path, "finish", None, str(lynx)) == lynx
    assert I.resolve_folder(tmp_path, "finish", None) == lynx            # запомнил
    assert (tmp_path / "images_finish.dir").exists()
    assert I.resolve_folder(tmp_path, "field", 2, "-") is None           # выключено
    assert I.resolve_folder(tmp_path, "field", 2) is None
    assert (tmp_path / "images_field_2.dir").exists()


class Portal:
    def __init__(self):
        self.calls = []
        self.answers = []

    def __call__(self, path, name, key):
        self.calls.append((name, key, path))
        return self.answers.pop(0) if self.answers else (200, {"ok": True, "status": "attached", "target": "забег"})


def make(tmp_path, kind="finish", key="BFLA-T", known=None):
    lynx = tmp_path / "lynx"
    lynx.mkdir(exist_ok=True)
    portal = Portal()
    k = {"v": key}
    s = I.ImageSender(tmp_path, kind, lynx, lambda: k["v"], "wss://x/ws/lynx-ingest/", post=portal,
                      known_events=(lambda: known) if known is not None else None, render=False)
    return s, lynx, portal, k


def run(s, now):
    return asyncio.run(s.step(now))


def test_old_files_skipped_new_once(tmp_path):
    s, lynx, portal, _ = make(tmp_path)
    (lynx / "001-1-01.jpg").write_bytes(b"old")
    s.scan(1000)                                   # первый проход: старое запомнили
    (lynx / "002-1-01.jpg").write_bytes(b"new")
    (lynx / "015-1-01_121_2.jpg").write_bytes(b"veri")   # чужое — кадр VeriLynx
    s.scan(1002)
    assert not run(s, 1002)                        # ещё не стабилен
    s.scan(1004)
    assert run(s, 1004)
    assert not run(s, 1005)
    assert [c[0] for c in portal.calls] == ["002-1-01.jpg"]
    # после перезапуска — ничего повторно
    s2 = I.ImageSender(tmp_path, "finish", lynx, lambda: "BFLA-T", "wss://x/ws/lynx-ingest/", post=portal, render=False)
    s2.scan(1010); s2.scan(1012)
    assert not run(s2, 1012)
    assert len(portal.calls) == 1
    # переписанный снимок с тем же именем уходит снова
    (lynx / "002-1-01.jpg").write_bytes(b"new, edited")
    os.utime(lynx / "002-1-01.jpg", (2000, 2000))
    s2.scan(1020); s2.scan(1022)
    assert run(s2, 1022)
    assert len(portal.calls) == 2
    assert s2.status(1022)["sent"] == 1 or s2.status(1022)["sent"] == 2


def test_retry_and_deadline(tmp_path):
    s, lynx, portal, _ = make(tmp_path)
    s.scan(1000)
    (lynx / "003-1-01.jpg").write_bytes(b"x")
    s.scan(1002); s.scan(1004)
    portal.answers = [(409, {"ok": False, "error": "no_target", "retry": True}), (0, {})]
    assert run(s, 1004)
    assert not run(s, 1010)                        # ждём 10 с
    assert run(s, 1014.1) or run(s, 1015)          # повтор: обрыв сети
    row = s.db.execute("SELECT * FROM files").fetchone()
    assert row["tries"] == 2 and row["status"] == "queued"
    assert not run(s, row["deadline"] + 1)        # после конца дня — не дождался
    assert s.db.execute("SELECT status FROM files").fetchone()[0] == "expired"
    assert s.status(row["deadline"] + 1)["level"] == "red"


def test_bad_image_not_retried_and_no_key_waits(tmp_path):
    s, lynx, portal, key = make(tmp_path, key="")
    s.scan(1000)
    (lynx / "004-1-01.jpg").write_bytes(b"x")
    s.scan(1002); s.scan(1004)
    assert not run(s, 1004)                        # ключа нет — ждёт
    key["v"] = "BFLA-NEW"
    portal.answers = [(400, {"ok": False, "error": "bad_image"})]
    assert run(s, 1006)
    assert portal.calls[0][1] == "BFLA-NEW"
    assert not run(s, 2000)
    assert s.db.execute("SELECT status FROM files").fetchone()[0] == "rejected"


def test_field_takes_only_own_events(tmp_path):
    s, lynx, portal, _ = make(tmp_path, kind="field", known={15})
    s.scan(1000)
    (lynx / "015-1-01_121_2.jpg").write_bytes(b"mine")
    (lynx / "016-1-01_200_1.jpg").write_bytes(b"other sector")
    (lynx / "001-1-01.jpg").write_bytes(b"finish")
    s.scan(1002); s.scan(1004)
    while run(s, 1004):
        pass
    assert [c[0] for c in portal.calls] == ["015-1-01_121_2.jpg"]


def test_store_lookup(tmp_path):
    from limit_arena.collector.store import Store
    st = Store(tmp_path / "d.sqlite")
    st.upsert_event(("15", "1", "1"), "Прыжок тройной Мужчины", "horizontal", False)
    st.upsert_athlete("15", "1", "121", "1", "Сергей Ротач", "СКФУ")
    st.upsert_attempt("15", "1", "121", 2, "X", "", False)
    lines = [{"place": "1", "name": "Виктория Максимова", "team": "ННГУ", "time": "7.73", "reaction": "0.351"},
             {"place": "2", "name": "Виктория Можаева", "team": "РУС", "time": "7.97", "reaction": ""},
             {"place": "", "name": "Нет Места", "team": "", "time": "", "reaction": ""}]
    st.upsert_heat(("1", "1", "1"), "results", "Бег 60 м Женщины", "", True, "", json.dumps(lines))
    look = I.store_lookup(lambda: st.db)
    f = look("field", (15, 1, 1, "121", 2))
    assert f["mark"] == "X" and f["name"] == "Сергей Ротач" and f["attempt"] == 2 and "тройной" in f["event"]
    assert look("field", (15, 1, 1, "121", 3)) is None
    r = look("finish", (1, 1, 1))
    assert r["title"] == "Бег 60 м Женщины, забег 1" and [x["place"] for x in r["rows"]] == [1, 2]
    assert I.store_events(lambda: st.db)() == {15}


def test_render_cards(tmp_path):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6")
    from PySide6.QtGui import QGuiApplication, QImage, QColor
    app = QGuiApplication.instance() or QGuiApplication([])
    from limit_arena.collector.photo_card import render
    src = tmp_path / "001-1-01.jpg"
    img = QImage(1920, 1080, QImage.Format_RGB32)
    img.fill(QColor("#FFFFFF"))
    img.save(str(src), "JPG")
    out = render(src, tmp_path / "out" / "a.jpg", "finish",
                 {"title": "Бег 60 м, забег 1", "rows": [{"place": 1, "name": "Виктория Максимова", "team": "ННГУ",
                                                         "time": "7.73", "reaction": "0.351"}]})
    assert out and out.exists() and QImage(str(out)).size() == img.size()
    o = QImage(str(out))
    assert o.pixelColor(100, 1040).lightness() < 100        # тёмная карточка внизу слева
    out2 = render(src, tmp_path / "out" / "b.jpg", "field",
                  {"name": "Сергей Ротач", "team": "СКФУ", "bib": "877", "event": "Тройной", "attempt": 5, "mark": "X"})
    assert out2 and out2.exists()


def test_lynx_rc_export(tmp_path):
    from limit_arena.collector import lynx_rc as R
    assert R.finish_name(["5", "3", "1"]) == "005-3-01.jpg"
    assert R.field_name(["15", "1", "1"], "121", 2) == "015-1-01_121_2.jpg"
    assert I.parse_name(R.field_name(["15", "1", "1"], "121", 2)) == ("field", (15, 1, 1, "121", 2))
    assert not R.heat_complete([{"place": "1", "name": "A"}, {"place": "", "name": "B", "time": ""}])
    assert R.heat_complete([{"place": "1", "name": "A"}, {"place": "", "name": "B", "time": "DNS"}])
    assert R.heat_complete([{"place": "1", "name": "A"}, {"place": "", "name": "B", "time": "", "status": "DNF"}])

    got = []

    async def main():
        async def handle(r, w):
            line = await r.readline()
            got.append(line.decode())
            w.write(line)                                # FinishLynx сначала повторяет команду
            w.write(b"Reply=Ok;\r\n")
            await w.drain()
            w.close()
        srv = await asyncio.start_server(handle, "127.0.0.1", 0)
        port = srv.sockets[0].getsockname()[1]
        ex = R.LynxExporter("finish", tmp_path / "out", port=port)
        heat = {"type": "heat", "kind": "results", "key": ["5", "3", "1"],
                "lines": [{"place": "1", "bib": "7", "name": "A", "time": "7.39"},
                          {"place": "2", "bib": "8", "name": "B", "time": "7.53"}]}
        ex.observe([heat], now=100)
        await ex.step(now=101)                       # ещё рано
        assert not got
        await ex.step(now=103)
        ex.observe([heat], now=104)                  # тот же забег без изменений — не повторяем
        await ex.step(now=110)
        heat["lines"][1]["time"] = "7.54"           # правка — выгрузить заново
        ex.observe([heat], now=111)
        await ex.step(now=114)
        srv.close()
        return ex

    ex = asyncio.run(main())
    assert len(got) == 2 and got[0] == "Command=ImageExport;File=005-3-01;\r\n"
    assert ex.ok == 2


def test_bad_key_waits_for_new_key(tmp_path):
    s, lynx, portal, key = make(tmp_path)
    s.scan(1000)
    (lynx / "006-1-01.jpg").write_bytes(b"x")
    s.scan(1002); s.scan(1004)
    portal.answers = [(401, {"ok": False, "error": "bad_key", "retry": False})]
    assert run(s, 1004)
    assert not run(s, 5000) and len(portal.calls) == 1       # тот же ключ — не долбим портал
    assert s.status(5000)["bad_key"]
    key["v"] = "BFLA-NEW"
    assert run(s, 5001)
    assert portal.calls[-1][1] == "BFLA-NEW"
    assert s.db.execute("SELECT status FROM files").fetchone()[0] == "attached"


def test_folder_picked_in_window_is_remembered(tmp_path):
    s, lynx, portal, _ = make(tmp_path)
    s.dir_file = I.dir_file(tmp_path, "finish", None)
    other = tmp_path / "other"
    other.mkdir()
    s.set_folder(str(other))
    assert s.folder == other and I.resolve_folder(tmp_path, "finish", None) == other


def test_sprint_and_leaders_trigger():
    from limit_arena.collector import lynx_rc as R
    assert R.event_distance("Бег 60 Мужчины") == 60
    assert R.event_distance("100 Meter Hurdles Women") == 100
    assert R.event_distance("Эстафета 4x400 м Женщины") == 400
    assert R.event_distance("Бег 800 шт Женщины") == 800
    assert R.event_distance("Бег 60 м Юноши U18") == 60
    assert R.is_sprint("Бег 400 м с/б") and not R.is_sprint("Бег 800 шт Женщины") and not R.is_sprint("Boys 3000 Meter")
    assert R.is_sprint("Финиш")                                   # дистанции нет — снимок нужен
    L = lambda *ps: [{"name": f"A{i}", "bib": str(i), "place": p, "time": ""} for i, p in enumerate(ps)]
    assert R.leaders_placed(L("1", "2", "", "", "")) is None
    assert [x["place"] for x in R.leaders_placed(L("1", "2", "3", "", ""))] == ["1", "2", "3"]
    assert [x["place"] for x in R.leaders_placed(L("1", "2"))] == ["1", "2"]


def test_export_on_leaders_not_on_last(tmp_path):
    from limit_arena.collector import lynx_rc as R
    ex = R.LynxExporter("finish", tmp_path)
    lines = [{"name": f"A{i}", "bib": str(i), "place": "", "time": ""} for i in range(8)]
    heat = {"type": "heat", "kind": "results", "key": ["1", "3", "1"], "name": "Бег 60 Мужчины", "lines": lines}
    for i in range(3):
        lines[i]["place"], lines[i]["time"] = str(i + 1), f"7.{i}"
        ex.observe([heat], now=100 + i)
    assert list(ex._due) == ["001-3-01.jpg"]
    due = dict(ex._due)
    for i in range(3, 8):                                             # дальше места — снимок не переснимается
        lines[i]["place"], lines[i]["time"] = str(i + 1), f"8.{i}"
        ex.observe([heat], now=110 + i)
    assert ex._due == due
    long = {"type": "heat", "kind": "results", "key": ["8", "3", "1"], "name": "Бег 800 шт Женщины", "lines": lines}
    ex.observe([long], now=200)
    assert "008-3-01.jpg" not in ex._due
