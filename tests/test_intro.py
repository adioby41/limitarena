"""Представление участников: справка athletes.csv, список забега, Контроллер шлёт PB/SB и фото."""
from limit_arena.control.athletes import Athletes
from limit_arena.control.core import ControlCore
from limit_arena.screen.model import ScreenModel
from limit_arena.screen import tables as T


def _heat_model():
    m = ScreenModel()
    m.kind = "finish"
    lines = [{"lane": str(l), "bib": str(150 + l), "name": n, "team": "Гомельская"}
             for l, n in ((5, "Ольга МИРОНЧИК-ИВАНОВА"), (3, "Анна ЖУК"))]
    m.data = {"heats": [{"event_no": "5", "round": "3", "heat": "1", "kind": "start", "name": "Бег 60 м · Женщины",
                         "wind": "", "official": 0, "lines": lines}], "events": []}
    return m


def test_intro_list_by_lanes():
    lst = T.intro_list(_heat_model(), "5", "3", "1")
    assert [a["order"] for a in lst["athletes"]] == ["3", "5"]
    assert lst["athletes"][1]["surname"] == "МИРОНЧИК-ИВАНОВА" and lst["athletes"][1]["firstname"] == "Ольга"
    assert lst["subtitle"] == "Финал · Забег 1"


def test_athletes_csv_and_start_intro(tmp_path):
    d = tmp_path / "athletes"
    (d / "photos").mkdir(parents=True)
    (d / "athletes.csv").write_text("номер;фамилия;имя;PB;SB;фото\n155;Мирончик-Иванова;Ольга;7.21;7.30;\n"
                                    ";Жук;Анна;7.40;;\n", encoding="utf-8-sig")
    (d / "photos" / "155.jpg").write_bytes(b"\xff\xd8jpg")
    ath = Athletes(d)
    assert ath.find("155")["pb"] == "7.21" and ath.find("", "ЖУК", "Анна")["pb"] == "7.40"
    core = ControlCore(discovery_port=0, media_dir=tmp_path / "media")
    core.athletes = ath
    core.col_models["ws://f:8092"] = _heat_model()
    sent = []
    core.send = lambda addr, msg: sent.append(msg)
    assert core.start_intro("s:1", {"what": "heat", "src": "ws://f:8092", "event_no": "5", "round": "3", "heat": "1"})
    assert any(m.get("cmd") == "fetch" and m["name"] == "photos/155.jpg" for m in sent)
    show = [m for m in sent if m.get("cmd") == "show"][0]["item"]
    assert show["what"] == "intro" and show["step"] == -1
    assert show["extra"]["155"] == {"pb": "7.21", "sb": "7.30", "photo": "photos/155.jpg"}
    assert show["extra"]["153"]["pb"] == "7.40"
