"""Реакция ReacTime через «FinishLynx RIF Port»: запрос побайтно как у FinishLynx, ответ — как в записи 15.12.2026."""
import asyncio
from pathlib import Path

from limit_arena.collector import reactime as R

FIX = Path(__file__).parent / "fixtures"
REPLY = (FIX / "reactime_reply_2026-12-15.bin").read_bytes()


def test_request_is_finishlynx_bytes():
    assert R.REQUEST == (FIX / "reactime_request_2026-12-15.bin").read_bytes()


def test_parse_reply():
    h = R.parse_reply(R.decode_reply(REPLY))
    assert h.key == (29, 3, 1) and h.name == "100 Meter Hurdles Women"
    assert len(h.rows) == 8
    r = h.rows[0]
    assert (r.bib, r.lane, r.last, r.first, r.team, r.reaction) == ("230", "1", "Merriman", "Donica", "Ohio State", "0.423")
    assert not any(x.false_start for x in h.rows)
    assert h.rif().startswith("29,3,1,100 Meter Hurdles Women\r\n,230,1,Merriman")


def test_false_start_and_unicode():
    body = "\x01RRP\x0230,1,2,60 м\r\n,5,4,Иванов,Иван,Минская,0.087\r\n,6,5,Петров,Пётр,Брестская,\r\n\x04"
    h = R.parse_reply(R.decode_reply(body.encode("utf-16-le")))
    assert h.rows[0].false_start and not h.rows[1].false_start and h.rows[1].reaction == ""


def test_change_detection():
    link = R.ReacTimeLink()
    got = []
    link.on_heat = got.append
    h = R.parse_reply(R.decode_reply(REPLY))
    assert link.accept(h) and not link.accept(R.parse_reply(R.decode_reply(REPLY)))
    assert len(got) == 1


def test_polls_over_tcp():
    async def go():
        link = R.ReacTimeLink(host="127.0.0.1", port=0, every=0.05)
        got = []
        link.on_heat = got.append
        link._server = await asyncio.start_server(link.handle, "127.0.0.1", 0)
        port = link._server.sockets[0].getsockname()[1]
        r, w = await asyncio.open_connection("127.0.0.1", port)       # это «ReacTime»
        asks = 0
        for _ in range(3):
            req = await asyncio.wait_for(r.readexactly(41), 2)
            assert req == R.REQUEST
            asks += 1
            for i in range(0, len(REPLY), 30):                          # ответ кусками, как в записи
                w.write(REPLY[i:i + 30])
            await w.drain()
        await asyncio.sleep(0.1)
        w.close()
        await asyncio.sleep(0.1)
        link.close()
        return asks, got, link.connected
    asks, got, connected = asyncio.run(go())
    assert asks == 3 and len(got) == 1 and got[0].key == (29, 3, 1) and not connected
