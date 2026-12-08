"""Запуск: python -m limit_arena.collector [параметры]  (в сборке — LimitCollector.exe)."""
from __future__ import annotations

import argparse
import asyncio
import json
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


def _console_look(a, version: str) -> None:
    """Windows: заголовок и иконка «L» у окна консоли Сборщика (иконка берётся из самого exe).
    В классической консоли (conhost) видна на панели задач; в Windows Terminal — только заголовок."""
    import sys
    if sys.platform != "win32":
        return
    try:
        import ctypes
        node = getattr(a, "node", "") or "Сборщик"
        ctypes.windll.kernel32.SetConsoleTitleW(f"LIMIT Сборщик · {node} · v{version}")
        hwnd = ctypes.windll.kernel32.GetConsoleWindow()
        if not hwnd or not getattr(sys, "frozen", False):
            return
        shell32, user32 = ctypes.windll.shell32, ctypes.windll.user32
        big, small = ctypes.c_void_p(), ctypes.c_void_p()
        if shell32.ExtractIconExW(sys.executable, 0, ctypes.byref(big), ctypes.byref(small), 1):
            WM_SETICON = 0x0080
            user32.SendMessageW(hwnd, WM_SETICON, 1, big)      # ICON_BIG — панель задач, Alt+Tab
            user32.SendMessageW(hwnd, WM_SETICON, 0, small)    # ICON_SMALL — заголовок окна
    except Exception:                                         # оформление — не повод падать
        pass


def sector_args(n: int) -> list[str]:
    """Порты сектора N как в НАСТРОЙКА.txt: результаты 2000+N, таймер 2020+N (10-15: 2040+N), экраны 8100+N."""
    tp = 2040 + n if n >= 10 else 2020 + n
    return ["--type", "field", "--node", f"Сектор {n}", "--listen", "--results-port", str(2000 + n),
            "--timer-port", str(tp), "--ws-port", str(8100 + n)]


def choose(home: Path, ask=input) -> list[str]:
    """Запуск без параметров (двойной щелчок): что собирать — фотофиниш или сектор и какой.
    Выбор запоминается: Enter — как в прошлый раз."""
    f = home / "collector_choice.json"
    try:
        last = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        last = {}
    last_txt = "Фотофиниш" if last.get("kind") == "finish" else (f"Сектор {last['n']}" if last.get("n") else "")
    print("\nLIMIT Арена — Сборщик. Что собираем?")
    print("  1 — Фотофиниш (FinishLynx)")
    print("  2 — Сектор (FieldLynx)")
    if last_txt:
        print(f"  Enter — как в прошлый раз: {last_txt}")
    while True:
        ch = ask("> ").strip()
        if not ch and last_txt:
            choice = last
            break
        if ch == "1":
            choice = {"kind": "finish"}
            break
        if ch == "2":
            while True:
                n = ask("Номер сектора (1-15): ").strip()
                if n.isdigit() and 1 <= int(n) <= 15:
                    choice = {"kind": "field", "n": int(n)}
                    break
                print("Нужно число от 1 до 15.")
            break
        print("Введите 1 или 2.")
    try:
        f.write_text(json.dumps(choice), encoding="utf-8")
    except OSError:
        pass
    if choice.get("kind") == "finish":
        print("\nСборщик фотофиниша. Ждёт подключения FinishLynx.")
        print("В FinishLynx ДВА новых табло, скрипт limit_arena_finish.lss, network (connect), 127.0.0.1, Юникод:")
        print("  limit       порт 2000   Время работы: Выкл.       Результаты: Авто")
        print("  limit_time  порт 2030   Время работы: Нормально   Результаты: Выкл.")
        print("Не закрывайте это окно во время соревнований.\n")
        return ["--type", "finish", "--node", "Фотофиниш"]
    n = int(choice["n"])
    args = sector_args(n)
    print(f"\nСборщик, Сектор {n}. Ждёт подключения FieldLynx.")
    print("В FieldLynx два НОВЫХ табло, режим network (connect), IP 127.0.0.1:")
    print(f"  результаты  limit_arena_results.lss  порт {args[6]}")
    print(f"  таймер      limit_arena_field.lss    порт {args[8]}")
    print(f"Экраны подключаются к порту {args[10]} (Контроллер находит Сборщик сам).")
    print("Не закрывайте это окно во время соревнований.\n")
    return args


def main(argv: list[str] | None = None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    if not argv:                                   # двойной щелчок по LimitCollector.exe — выбор
        argv = choose(home_dir())
    p = argparse.ArgumentParser(prog="LimitCollector")
    p.add_argument("--node", default="Сектор 1", help="отображаемое имя узла")
    p.add_argument("--type", dest="kind", choices=["field", "finish"], default="field",
                   help="field — FieldLynx, finish — FinishLynx")
    p.add_argument("--encoding", default="auto", choices=["auto", "utf-16le", "cp1251", "utf-8"])
    p.add_argument("--results-port", type=int, default=1956)
    p.add_argument("--timer-port", type=int, default=1955)
    p.add_argument("--finish-port", type=int, default=2000)
    p.add_argument("--finish-timer-port", type=int, default=2030)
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
    from .. import __version__
    logging.getLogger("collector").info("LIMIT Арена v%s", __version__)
    _console_look(a, __version__)
    keep = None if a.keep_days == "never" else int(a.keep_days)
    from .app import saved_name
    a.node = saved_name(home, a.ws_port) or a.node       # переименован в Контроллере — его название
    cfg = Config(home=home, node=a.node, kind=a.kind, encoding=a.encoding,
                 results_port=a.results_port, timer_port=a.timer_port, finish_port=a.finish_port, finish_timer_port=a.finish_timer_port,
                 listen=a.listen,
                 ws_port=a.ws_port, keep_days=keep)
    from ..licence import Guard
    guard = Guard(home)
    if not guard.check() and not wait_licence(guard, cfg):
        sys.exit(3)
    logging.getLogger("collector").info("%s", guard.status())
    replay, speed = None, 1.0
    if a.replay:
        replay, speed = parse_replay(a.replay)
    for attempt in (1, 2):
        col = Collector(cfg)
        try:
            asyncio.run(col.run(replay=replay, speed=speed, loop=a.loop, demo=a.demo))
            return
        except KeyboardInterrupt:
            return
        except OSError as e:
            if not is_port_busy(e):
                raise
            col.store.close()
            logging.getLogger("collector").error("port busy: %s", e)
            other = probe_collector(cfg.ws_port) if attempt == 1 else None
            if other is None:
                print(port_busy_text(e))
                sys.exit(2)
            # на этом компьютере уже работает Сборщик (окно свёрнуто или спрятано) — предложить закрыть его
            print("\n" + "=" * 60)
            print(f"На этом компьютере уже работает Сборщик «{other}»")
            print("(его окно может быть свёрнуто или за другими окнами).")
            try:
                ans = input("Закрыть его и запустить этот? [Д/н]: ").strip().lower()
            except EOFError:
                ans = "н"
            if ans not in ("", "д", "да", "y", "yes", "l"):
                sys.exit(2)
            ask_quit(cfg.ws_port)
            import time
            time.sleep(2.5)
            print("Старый Сборщик закрыт, запускаю этот…\n")


def wait_licence(guard, cfg) -> bool:
    """Нет действующего ключа: Сборщик ничего не принимает от Lynx. Ждёт ключ от Контроллера по сети
    (он раздаёт свой) или вставку ключа здесь, в окне."""
    import threading
    port, node = cfg.ws_port, cfg.node
    try:
        nid = (cfg.home / "node_id").read_text(encoding="utf-8").strip()
    except OSError:
        nid = "new"
    print("\n" + "=" * 60)
    print(f"LIMIT Арена: {guard.error}.")
    print("Включите Контроллер с действующим ключом — он передаст ключ сам,")
    print("или вставьте ключ сюда (правая кнопка мыши) и нажмите Enter.")
    print("=" * 60)
    done = threading.Event()

    def console():
        while not done.is_set():
            try:
                line = input("Ключ: ")
            except (EOFError, KeyboardInterrupt):
                return
            if guard.apply(line):
                done.set()
            else:
                print(f"Не подошёл: {guard.error}")

    threading.Thread(target=console, daemon=True).start()

    async def handler(ws):
        async def remind():                     # раз в 3 с: экран мог получить ключ уже после подключения
            while not done.is_set():
                await ws.send(json.dumps({"type": "locked", "node": node, "reason": guard.error}, ensure_ascii=False))
                await asyncio.sleep(3)
        r = asyncio.ensure_future(remind())
        try:
            async for raw in ws:
                try:
                    msg = json.loads(raw)
                except ValueError:
                    continue
                if msg.get("type") == "licence" and guard.apply(str(msg.get("code", ""))):
                    print("Ключ получен от Контроллера.")
                    done.set()
                elif msg.get("type") == "quit":
                    done.set()
                    guard.lic = None
        except Exception:
            pass
        finally:
            r.cancel()

    async def go():
        import websockets
        from ..net.discovery import announce_forever
        async with websockets.serve(handler, "0.0.0.0", port):
            ann = asyncio.ensure_future(announce_forever(lambda: {
                "role": "collector", "id": f"{nid}:{port}", "name": node, "kind": cfg.kind, "port": port,
                "screens": 0, "profile": "", "version": "", "locked": True}))
            while not done.is_set():
                await asyncio.sleep(0.3)
            ann.cancel()

    try:
        asyncio.run(go())
    except KeyboardInterrupt:
        return False
    except OSError as e:
        if is_port_busy(e):
            print(port_busy_text(e))
            sys.exit(2)
        print(str(e))
        return False
    return guard.check()


def probe_collector(port: int) -> str | None:
    """Кто занимает порт экранов: Сборщик LIMIT (вернуть его имя) или чужая программа (None)."""
    async def go():
        import websockets
        async with websockets.connect(f"ws://127.0.0.1:{port}", open_timeout=2) as ws:
            msg = json.loads(await asyncio.wait_for(ws.recv(), 2))
            return msg.get("node") or "Сборщик" if msg.get("type") == "snapshot" else None
    try:
        return asyncio.run(go())
    except Exception:
        return None


def ask_quit(port: int) -> None:
    async def go():
        import websockets
        async with websockets.connect(f"ws://127.0.0.1:{port}", open_timeout=2) as ws:
            await ws.recv()
            await ws.send(json.dumps({"type": "quit"}))
            await asyncio.sleep(0.3)
    try:
        asyncio.run(go())
    except Exception:
        pass


def is_port_busy(e: OSError) -> bool:
    return e.errno in (98, 10048) or getattr(e, "winerror", None) == 10048 or "10048" in str(e)


def port_busy_text(e: OSError) -> str:
    port = next((p for p in ("8092", "2000", "2030", "2011", "1956", "1955") if p in str(e)), "")
    return (
        "\n" + "=" * 60 + "\n"
        f"ОШИБКА: порт {port} уже занят на этом компьютере.\n\n"
        "Скорее всего, уже открыт другой Сборщик LIMIT Арена\n"
        "(например, окно «Демо»). Закройте его и запустите снова.\n\n"
        "Если окон нет — откройте Диспетчер задач и завершите\n"
        "LimitCollector.exe.\n" + "=" * 60 + "\n")


if __name__ == "__main__":
    main()
