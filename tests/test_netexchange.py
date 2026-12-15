"""Сборщик вместо NetExchange: ответы побайтно как у настоящего NetExchange 3.25 (запись 15.12.2026)."""
import asyncio
import json
from pathlib import Path

from limit_arena.collector import netexchange as N

REC = json.loads((Path(__file__).parent / "fixtures" / "netexchange_2026-12-15.json").read_text(encoding="utf-8"))


def wire(m):
    return (N.SOH + m["header"] + N.STX + m["body"] + N.ETX + m["trailer"] + N.EOT).encode("utf-16-le")


def evt_from_record() -> str:
    """lynx.evt, который читал NetExchange: строки видов из списка, стартовый вида 7 целиком."""
    lines = []
    full = next(m["body"] for m in REC if m["conn"] == 2 and m["header"].startswith("SRP"))
    for m in REC:
        if m["conn"] == 1 and m["header"].startswith("SRP") and m["body"]:
            if m["body"].startswith("7,3,1"):
                lines.append(full)
            else:
                lines.append(m["body"])
    return "".join(lines)


def answers(nx, conn):
    dec = N.Decoder()
    sent = []
    for m in [m for m in REC if m["conn"] == conn and m["dir"] == "FL->NX"]:
        for msg in dec.feed(wire(m)):
            r = nx.reply(msg)
            if r is not None:
                sent.append(dec.encode(*r))
    return sent


def recorded(conn):
    return [wire(m) for m in REC if m["conn"] == conn and m["dir"] == "NX->FL"]


def test_schedule_list_bytes_identical():
    nx = N.NetExchange()
    nx.set_text(evt_from_record())
    assert answers(nx, 1) == recorded(1)
    assert nx.version == "FieldLynx Version: 1.92"


def test_start_list_bytes_identical():
    nx = N.NetExchange()
    nx.set_text(evt_from_record())
    assert answers(nx, 2) == recorded(2)


def test_results_checksum_and_ok():
    nx = N.NetExchange()
    got = []
    nx.on_results = got.append
    for conn in (3, 4):
        assert answers(nx, conn) == recorded(conn)
    for m in REC:
        if m["header"] == "RFF":
            assert m["trailer"] == "CHK=" + N.checksum(m["header"], m["body"])
    r = got[-1]
    assert r.key == (27, 3, 1) and r.rows[0][4] == "Красовский" and "10.10" in r.rows[0]


def test_split_packets_and_missing_kind():
    nx = N.NetExchange()
    nx.set_text(evt_from_record())
    dec = N.Decoder()
    data = wire({"header": "SRQ,PSZ=13", "body": "8,3,1", "trailer": ""})
    msgs = dec.feed(data[:5]) + dec.feed(data[5:])
    assert len(msgs) == 1 and nx.reply(msgs[0]) == ("SRP", "")


def test_tcp_server_roundtrip():
    async def go():
        nx = N.NetExchange(host="127.0.0.1", port=0)
        nx.set_text(evt_from_record())
        nx._server = await asyncio.start_server(nx.handle, "127.0.0.1", 0)
        port = nx._server.sockets[0].getsockname()[1]
        r, w = await asyncio.open_connection("127.0.0.1", port)
        w.write(wire({"header": "HFL", "body": "FieldLynx Version: 1.92", "trailer": ""}))
        got = await asyncio.wait_for(r.read(100), 2)
        w.close()
        nx.close()
        return got
    assert asyncio.run(go()) == recorded(1)[0]


def test_parse_evt_ignores_comments_and_orders():
    heats = N.parse_evt("10,3,1,B,TJ1,1\r\n,1,1,A,B,C\r\n;x\r\n2,3,1,A,LJ1,1\r\n")
    assert [h.key for h in heats] == [(2, 3, 1), (10, 3, 1)] and heats[1].athletes == [",1,1,A,B,C"]
