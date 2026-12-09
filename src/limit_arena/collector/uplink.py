"""«LIMIT Портал» — мини-Сборщик: принимает FinishLynx / FieldLynx / ReacTime и отправляет только на портал БФЛА.
Экранам и Контроллеру ничего не отдаёт, поэтому ключ LIMIT не нужен — нужен только ключ портала соревнования.

LimitPortal.exe                          автопоиск: кто подключится — FinishLynx, FieldLynx (сектор) или ReacTime
LimitPortal.exe --portal-key BFLA-12-…   запомнить ключ портала
LimitPortal.exe --demo --type finish     демо без Lynx (проверка связи с порталом)
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    p = argparse.ArgumentParser(prog="LimitPortal")
    p.add_argument("--home", type=Path, default=None)
    p.add_argument("--portal-key", default=None)
    p.add_argument("--portal-url", default=None)
    p.add_argument("--demo", action="store_true")
    p.add_argument("--type", dest="kind", choices=["finish", "field"], default="finish")
    p.add_argument("--sector", type=int, default=1)
    p.add_argument("--window", action="store_true")
    a = p.parse_args(argv)
    from .__main__ import _setup_logging, attach_portal, auto_main, home_dir
    from . import portal as P
    from .. import __version__
    home = a.home or home_dir()

    def work():
        _setup_logging(home)
        if a.portal_key:
            P.save_key(home, a.portal_key)
        if a.portal_url:
            (home / "portal.url").write_text(a.portal_url.strip() + "\n", encoding="utf-8")
        if not a.demo:
            return auto_main(home, uplink=True)
        from .app import Collector, Config
        from .window import set_status
        cfg = Config(home=home, node="Демо " + ("фотофиниш" if a.kind == "finish" else f"сектор {a.sector}"),
                     kind=a.kind, ws_port=0, uplink=True, sector=a.sector if a.kind == "field" else None)
        col = Collector(cfg)
        attach_portal(col, home)
        set_status(f"{cfg.node}: демо-поток отправляется на портал.")
        asyncio.run(col.run(demo=True))

    if sys.stdout is None or a.window:
        from .window import run_in_window
        return run_in_window(work, __version__, title="LIMIT Портал", key=" ".join(argv) or "auto")
    work()


if __name__ == "__main__":
    main()
