"""Запуск: python -m limit_arena.collector [параметры]  (в сборке — LimitCollector.exe)."""
from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

from .app import Collector, Config


def home_dir() -> Path:
    # Portable: всё хранится в папке рядом с .exe (ТЗ, п. 1.3).
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path.cwd()


def parse_replay(arg: str) -> tuple[Path, float]:
    """'файл.raw:4' -> (файл.raw, 4.0); двоеточие диска C:\\ не путается со скоростью."""
    head, sep, tail = arg.rpartition(":")
    if sep and head and not tail.startswith("\\"):
        try:
            return Path(head), float(tail)
        except ValueError:
            pass
    return Path(arg), 1.0


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="LimitCollector")
    p.add_argument("--node", default="Сектор 1", help="отображаемое имя узла")
    p.add_argument("--type", dest="kind", choices=["field", "finish"], default="field",
                   help="field — FieldLynx, finish — FinishLynx")
    p.add_argument("--encoding", default="auto", choices=["auto", "utf-16le", "cp1251", "utf-8"])
    p.add_argument("--results-port", type=int, default=1956)
    p.add_argument("--timer-port", type=int, default=1955)
    p.add_argument("--finish-port", type=int, default=2011)
    p.add_argument("--listen", action="store_true", help="обратный режим: ждать подключения Lynx")
    p.add_argument("--ws-port", type=int, default=8092)
    p.add_argument("--keep-days", default="14", help="7 / 14 / 30 / never")
    p.add_argument("--home", type=Path, default=None)
    p.add_argument("--replay", default=None, help="файл.raw|.bin[:скорость]")
    p.add_argument("--loop", action="store_true")
    p.add_argument("--demo", action="store_true")
    a = p.parse_args(argv)

    home = a.home or home_dir()
    (home / "logs").mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s",
                        handlers=[RotatingFileHandler(home / "logs" / "collector.log",
                                                      maxBytes=5_000_000, backupCount=3,
                                                      encoding="utf-8"),
                                  logging.StreamHandler()])
    keep = None if a.keep_days == "never" else int(a.keep_days)
    cfg = Config(home=home, node=a.node, kind=a.kind, encoding=a.encoding,
                 results_port=a.results_port, timer_port=a.timer_port, finish_port=a.finish_port,
                 listen=a.listen,
                 ws_port=a.ws_port, keep_days=keep)
    replay, speed = None, 1.0
    if a.replay:
        replay, speed = parse_replay(a.replay)
    try:
        asyncio.run(Collector(cfg).run(replay=replay, speed=speed, loop=a.loop, demo=a.demo))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
