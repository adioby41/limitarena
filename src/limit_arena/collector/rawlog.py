"""Сырая запись потока Lynx в logs/raw/ и её воспроизведение (ТЗ, п. 9.2).

Формат .raw: заголовок b"LARAW1\\n", далее записи <double время, uint32 длина, байты>.
Файлы .bin (сырые байты без меток времени, как в tests/fixtures) тоже читаются:
они отдаются кусками с постоянной скоростью.
"""
from __future__ import annotations

import datetime as dt
import struct
import time
from pathlib import Path
from typing import Iterator

MAGIC = b"LARAW1\n"
_REC = struct.Struct("<dI")


class RawWriter:
    def __init__(self, raw_dir: Path, node: str, channel: str) -> None:
        raw_dir.mkdir(parents=True, exist_ok=True)
        safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in node)
        self.path = raw_dir / f"{dt.date.today():%Y-%m-%d}_{safe}_{channel}.raw"
        new = not self.path.exists()
        self.f = open(self.path, "ab")
        if new:
            self.f.write(MAGIC)

    def write(self, data: bytes) -> None:
        self.f.write(_REC.pack(time.time(), len(data)))
        self.f.write(data)
        self.f.flush()

    def close(self) -> None:
        self.f.close()


def read_records(path: Path, bin_chunk: int = 512, bin_interval: float = 0.05,
                 absolute: bool = False) -> Iterator[tuple[float, bytes]]:
    """(смещение от начала в секундах, байты); absolute=True — время записи
    (нужно, чтобы свести каналы результатов и таймера в один поток)."""
    data = path.read_bytes()
    if not data.startswith(MAGIC):
        t = 0.0
        for i in range(0, len(data), bin_chunk):
            yield t, data[i:i + bin_chunk]
            t += bin_interval
        return
    pos, t0 = len(MAGIC), None
    while pos + _REC.size <= len(data):
        ts, n = _REC.unpack_from(data, pos)
        pos += _REC.size
        chunk = data[pos:pos + n]
        pos += n
        if t0 is None:
            t0 = 0.0 if absolute else ts
        yield ts - t0, chunk


def channel_of(path: Path) -> str:
    name = path.name.lower()
    return "timer" if ("timer" in name or "field.lss" in name or "1955" in name or "2030" in name) else "results"
