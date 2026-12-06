"""Пульт с телефона: код доступа, состояние, команды."""
import json
import urllib.request
import urllib.error

from limit_arena.control.core import ControlCore
from limit_arena.control.web import WebRemote


def _get(url):
    with urllib.request.urlopen(url, timeout=3) as r:
        return r.status, r.read()


def test_web_remote_code_state_and_command(tmp_path):
    core = ControlCore(discovery_port=0, media_dir=tmp_path / "m")
    core.screens = {"10.0.0.2:8094": {"addr": "10.0.0.2:8094", "name": "Большой", "online": True, "group": "Главные",
                                      "view": {"mode": "results", "eventName": "Бег 400 м"}}}
    sent = []
    core.send = lambda addr, msg: sent.append((addr, msg))
    w = WebRemote(core, port=0, code="1234")
    assert w.start()
    base = f"http://127.0.0.1:{w.port}"
    st, html = _get(base + "/")
    assert st == 200 and "ПУЛЬТ" in html.decode("utf-8")
    try:
        _get(base + "/api/state?k=0000")
        assert False
    except urllib.error.HTTPError as e:
        assert e.code == 403
    st, body = _get(base + "/api/state?k=1234")
    s = json.loads(body)
    assert s["screens"][0]["now"] == "Результаты · Бег 400 м" and s["groups"] == ["Главные"]
    req = urllib.request.Request(base + "/api/cmd?k=1234", data=json.dumps({"a": "show", "w": "top3", "t": "group:Главные"}).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=3) as r:
        assert json.loads(r.read())["ok"]
    assert sent == [("10.0.0.2:8094", {"cmd": "show", "widget": "top3", "text": ""})]
    # на экране идёт вид — команда на «Все экраны» сначала спрашивает
    core.screens["10.0.0.2:8094"]["busy"] = True
    sent.clear()

    def post(body):
        rq = urllib.request.Request(base + "/api/cmd?k=1234", data=json.dumps(body).encode(),
                                    headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(rq, timeout=3) as r:
            return json.loads(r.read())
    r = post({"a": "show", "w": "logo", "t": "group:"})
    assert not r["ok"] and r["confirm"] == ["Большой — Бег 400 м"] and sent == []
    assert post({"a": "show", "w": "logo", "t": "group:", "skip": True})["ok"] and sent == []
    assert post({"a": "show", "w": "logo", "t": "group:", "force": True})["ok"] and len(sent) == 1
    assert post({"a": "show", "w": "live", "t": "group:"})["ok"]                    # Live — без вопросов
    assert post({"a": "show", "w": "logo", "t": "10.0.0.2:8094"})["ok"]            # один экран — осознанно


def test_qr_and_shot(tmp_path):
    core = ControlCore(discovery_port=0, media_dir=tmp_path / "m")
    w = WebRemote(core, port=0, code="4321")
    assert w.start()
    assert w.link.endswith("/?k=4321") and w.qr_png(tmp_path / "qr.png")
    assert (tmp_path / "qr.png").read_bytes()[:4] == b"\x89PNG"
    w.shots["a:1"] = b"\xff\xd8jpeg"
    st, body = _get(f"http://127.0.0.1:{w.port}/api/shot?k=4321&a=a:1")
    assert st == 200 and body.startswith(b"\xff\xd8")
