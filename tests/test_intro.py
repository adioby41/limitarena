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


def test_athletes_by_event_and_portal_zip(tmp_path):
    import zipfile
    from limit_arena.control.athletes import Athletes
    d = tmp_path / "athletes"
    d.mkdir()
    zf = tmp_path / "athletes.zip"
    with zipfile.ZipFile(zf, "w") as z:
        z.writestr("athletes.csv", "номер;фамилия;имя;вид;PB;SB;команда;фото\r\n"
                                   "155;Жук;Анна;3;7.21;7.30;Минская;155.jpg\r\n"
                                   "155;Жук;Анна;12;6.40;;Минская;155.jpg\r\n".encode("utf-8-sig"))
        z.writestr("photos/155.jpg", b"jpg")
        z.writestr("../evil.txt", b"x")
    a = Athletes(d)
    msg = a.import_file(zf)
    assert "Спортсменов: 1" in msg and "видов: 2" in msg and "фото: 1" in msg
    assert not (tmp_path / "evil.txt").exists()
    assert a.find("155", event=3)["pb"] == "7.21"
    assert a.find("155", event=12)["pb"] == "6.40"
    other = a.find("155", event=99)
    assert other["surname"] == "Жук" and other["pb"] == ""
    assert a.photo(a.find("155", event=3), "155").name == "155.jpg"
    # zip, положенный в папку руками, распаковывается при запуске
    d2 = tmp_path / "a2"
    d2.mkdir()
    (d2 / "athletes.zip").write_bytes(zf.read_bytes())
    assert Athletes(d2).find("155", event=3)["sb"] == "7.30"
