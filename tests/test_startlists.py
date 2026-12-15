import asyncio

from limit_arena.collector import startlists as S

EVT = ("29,3,1,100 Meter Hurdles Women,,,,,,,\r\n,230,1,Merriman,Donica,Ohio State\r\n"
       "30,1,1,60 м М,,,,,,,\r\n,12,4,Иванов,Иван,Минская\r\n").encode("utf-16")


class Portal:
    def __init__(self):
        self.files = {"track": EVT, "field": EVT, "verilynx": EVT}
        self.calls = []
        self.code = None

    def __call__(self, url, key, etag):
        self.calls.append((url, key, etag))
        if self.code is not None:
            return self.code, b"", ""
        kind = url.split("kind=")[1]
        data = self.files[kind]
        tag = '"' + str(hash(data)) + '"'
        if etag == tag:
            return 304, b"", tag
        return 200, data, tag


def run(sl, now):
    asyncio.run(sl.step(now))


def test_url():
    assert S.evt_url("wss://portal.bfla.eu/ws/lynx-ingest/") == "https://portal.bfla.eu/lynx/ingest/evt/"


def test_writes_lynx_evt_and_bak(tmp_path):
    p = Portal()
    lynx = tmp_path / "Lynx"
    sl = S.StartLists(tmp_path, lambda: "BFLA-1-k", "wss://x/ws/lynx-ingest/", fetch=p)
    sl.want("track", lynx)
    run(sl, 100)
    assert (lynx / "lynx.evt").read_bytes() == EVT
    assert sl.feeds["track"].heats == 2
    assert p.calls[0][0].endswith("?kind=track") and p.calls[0][1] == "BFLA-1-k"
    run(sl, 110)                                         # раньше 30 с — портал не спрашиваем
    assert len(p.calls) == 1
    run(sl, 131)                                         # 304 — файл не трогаем
    assert p.calls[-1][2] and not (lynx / "lynx.evt.bak").exists()
    p.files["track"] = EVT + ",13,5,Петров,Пётр,Брестская\r\n".encode("utf-16-le")
    run(sl, 162)
    assert (lynx / "lynx.evt.bak").read_bytes() == EVT
    assert (lynx / "lynx.evt").read_bytes() == p.files["track"]


def test_empty_file_not_written(tmp_path):
    p = Portal()
    p.files["track"] = "".encode("utf-16")
    lynx = tmp_path / "Lynx"
    sl = S.StartLists(tmp_path, lambda: "k", "wss://x/ws/lynx-ingest/", fetch=p)
    sl.want("track", lynx)
    run(sl, 100)
    assert not (lynx / "lynx.evt").exists()
    assert "пустой" in sl.feeds["track"].error


def test_busy_file_retried(tmp_path, monkeypatch):
    p = Portal()
    lynx = tmp_path / "Lynx"
    sl = S.StartLists(tmp_path, lambda: "k", "wss://x/ws/lynx-ingest/", fetch=p)
    sl.want("track", lynx)
    real = S.write_atomic
    busy = {"n": 1}

    def flaky(folder, data, name=S.FILE):
        if busy["n"]:
            busy["n"] -= 1
            raise PermissionError("занят")
        real(folder, data, name)
    monkeypatch.setattr(S, "write_atomic", flaky)
    run(sl, 100)
    assert not (lynx / "lynx.evt").exists() and sl.feeds["track"].pending
    run(sl, 105)                                         # повтор без запроса к порталу
    assert (lynx / "lynx.evt").exists() and len(p.calls) == 1


def test_field_goes_to_listener_not_disk(tmp_path):
    p = Portal()
    got = []
    sl = S.StartLists(tmp_path, lambda: "k", "wss://x/ws/lynx-ingest/", fetch=p)
    sl.want("field", on_text=got.append)
    run(sl, 100)
    assert got and "100 Meter Hurdles Women" in got[-1]
    assert not list(tmp_path.glob("**/lynx.evt"))


def test_cache_survives_restart_and_dropped_on_new_key(tmp_path):
    p = Portal()
    key = {"k": "BFLA-1-a"}
    sl = S.StartLists(tmp_path, lambda: key["k"], "wss://x/ws/lynx-ingest/", fetch=p)
    sl.want("field")
    run(sl, 100)
    sl2 = S.StartLists(tmp_path, lambda: key["k"], "wss://x/ws/lynx-ingest/", fetch=Portal())
    got = []
    sl2.want("field", on_text=got.append)                # без интернета — из кеша
    assert got and sl2.feeds["field"].heats == 2
    key["k"] = "BFLA-2-b"
    p2 = Portal()
    p2.code = 0
    sl2._fetch = p2
    run(sl2, 200)
    assert sl2.feeds["field"].heats == 0 and got[-1] == ""


def test_errors_shown(tmp_path):
    p = Portal()
    sl = S.StartLists(tmp_path, lambda: "k", "wss://x/ws/lynx-ingest/", fetch=p)
    sl.want("track", tmp_path / "L")
    for code, word in ((401, "ключ"), (404, "стартовых"), (0, "связи"), (403, "не сегодня")):
        p.code = code
        sl.feeds["track"].checked = 0
        run(sl, 1000)
        assert word in sl.feeds["track"].error
