"""Запуск: python -m limit_arena.collector [параметры]  (в сборке — LimitCollector.exe)."""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path

from .app import Collector, Config
from .window import set_key_sink, set_status


def home_dir() -> Path:
    from ..winapp import exe_home
    return exe_home()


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
    """Порты сектора N как в Docs\\SETUP.txt: результаты 2000+N, таймер 2020+N (10-15: 2040+N), экраны 8100+N."""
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


def _setup_logging(home: Path) -> None:
    (home / "logs").mkdir(parents=True, exist_ok=True)
    handlers = [RotatingFileHandler(home / "logs" / "collector.log", maxBytes=5_000_000, backupCount=3,
                                    encoding="utf-8")]
    if sys.stderr is not None:                       # без консоли (окно не открывается) — только файл
        handlers.append(logging.StreamHandler())
    root = logging.getLogger()                       # не basicConfig: окно Сборщика уже повесило свой обработчик
    root.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    for h in handlers:
        h.setFormatter(fmt)
        root.addHandler(h)


def lynx_ports() -> dict[int, tuple[str, int, str]]:
    """Порт -> (вид, номер сектора, канал): фотофиниш 2000/2030, секторы 1–15 — как в Docs\\SETUP.txt."""
    out = {2000: ("finish", 0, "results"), 2030: ("finish", 0, "timer"), 1957: ("reaction", 0, "reaction")}
    for n in range(1, 16):
        out[2000 + n] = ("field", n, "results")
        out[(2040 + n) if n >= 10 else (2020 + n)] = ("field", n, "timer")
    return out


async def detect(host: str = "127.0.0.1"):
    """Ждать, кто подключится: FinishLynx (2000/2030) или FieldLynx любого сектора.
    Возвращает (вид, сектор, канал, reader, writer) — подключение не рвётся, Сборщик берёт его себе."""
    got: asyncio.Future = asyncio.get_running_loop().create_future()
    servers = []
    for port, info in lynx_ports().items():
        async def handle(reader, writer, info=info):
            if not got.done():
                got.set_result((*info, reader, writer))
            else:
                writer.close()
        try:
            servers.append(await asyncio.start_server(handle, host, port))
        except OSError:
            pass                                    # порт занят (Сборщик этого сектора уже работает)
    logging.getLogger("collector").info("автопоиск: жду FinishLynx или FieldLynx (портов: %d)", len(servers))
    try:
        return await got
    finally:
        for srv in servers:                          # новые не принимать; принятое подключение остаётся
            srv.close()


IDLE_SEC = 90          # Lynx пропал дольше — Сборщик снова ищет, кто подключится


def auto_main(home: Path, uplink: bool = False) -> None:
    """Двойной щелчок: Сборщик сам понимает, кто подключился — FinishLynx, FieldLynx (и какой сектор) или ReacTime.
    Пропала связь дольше IDLE_SEC — снова ищет (можно пересадить ноутбук на другой сектор).
    uplink — «LIMIT Портал»: только отправка на портал БФЛА, без экранов и без ключа LIMIT."""
    from .app import Collector, Config, saved_name
    from ..licence import Guard
    from .. import __version__
    lg = logging.getLogger("collector")
    lg.info("LIMIT %s v%s · автопоиск FinishLynx / FieldLynx / ReacTime", "Портал" if uplink else "Арена", __version__)
    if not uplink:
        guard = Guard(home)
        probe = Config(home=home, node="Сборщик", kind="field", ws_port=8092)
        if not guard.check() and not wait_licence(guard, probe):
            sys.exit(3)

    async def cycle():
        set_status("Ждёт подключения FinishLynx, FieldLynx или ReacTime…\nВ Lynx: табло limit (network, connect, 127.0.0.1) — см. Docs\\SETUP.txt.")
        kind, n, channel, reader, writer = await detect()
        args = (["--type", "finish", "--node", "Фотофиниш"] if kind == "finish" else
                ["--type", "reaction", "--node", "ReacTime", "--ws-port", "8099"] if kind == "reaction" else sector_args(n))
        a = _parser().parse_args(args)
        node = saved_name(home, a.ws_port) or a.node
        what = {"finish": "FinishLynx", "reaction": "ReacTime"}.get(kind, f"FieldLynx, сектор {n}")
        lg.info("автопоиск: подключился %s", what)
        cfg = Config(home=home, node=node, kind=a.kind, results_port=a.results_port, timer_port=a.timer_port,
                     listen=a.listen, ws_port=(0 if uplink else a.ws_port), sector=(n or None) if kind == "field" else None,
                     uplink=uplink)
        _console_look(a, __version__)
        loop = asyncio.get_running_loop()
        if not uplink and await loop.run_in_executor(None, probe_collector, cfg.ws_port) is not None:
            await loop.run_in_executor(None, ask_quit, cfg.ws_port)   # старый Сборщик этого порта — закрыть
            await asyncio.sleep(2.5)
        col = Collector(cfg)
        attach_portal(col, home)
        set_status(f"{node}: подключён {what}. Работает." + (" Только отправка на портал." if uplink else ""))
        run = asyncio.ensure_future(col.run())
        await asyncio.sleep(0.3)
        asyncio.ensure_future(col.adopt(channel, reader, writer))
        last = time.time()
        while not run.done():
            await asyncio.sleep(3)
            if any(c.connected for c in col.channels.values()):
                last = time.time()
            elif time.time() - last > IDLE_SEC:
                lg.info("автопоиск: Lynx нет %d с — ищу снова", IDLE_SEC)
                set_status("Lynx пропал — ищу снова…")
                run.cancel()
        try:
            await run
        except asyncio.CancelledError:
            pass
        col.store.close()

    while True:
        try:
            asyncio.run(cycle())
        except KeyboardInterrupt:
            return
        except OSError as e:
            lg.error("автопоиск: %s", e)
            time.sleep(5)


def attach_portal(col, home: Path, key: str | None = None, url: str | None = None, off: bool = False,
                  images: str | None = None, rc: str | None = None) -> None:
    """Отправка на портал БФЛА: ключ из --portal-key (запоминается) или portal.key рядом с программой."""
    from . import portal as P
    from .. import __version__
    if off:
        return
    if key:
        P.save_key(home, key)
    key = key or P.load_key(home)
    if url:
        (home / "portal.url").write_text(url.strip() + "\n", encoding="utf-8")
    else:
        try:
            url = (home / "portal.url").read_text(encoding="utf-8").strip()
        except OSError:
            url = ""
    url = url or P.DEFAULT_URL
    chans = col.portal_channels()
    lg = logging.getLogger("collector")
    if col.cfg.kind == "field" and not col.cfg.sector:
        lg.warning("портал: не задан номер сектора (--sector 1..6) — каналы field не отправляются")
    try:
        col.portal = P.PortalLink(home, key, col.cfg.node, chans, url=url, app=f"LimitCollector {__version__}")
    except ValueError as e:
        lg.error("%s", e)
        return
    if key:
        lg.info("портал: %s · ключ %s · каналы %s", url, P.mask(key), ", ".join(f"{c}{':' + str(n) if n else ''}" for c, n in chans) or "нет")
    from .window import set_portal
    set_portal(col.portal)
    attach_images(col, home, images, rc)


def attach_images(col, home: Path, arg: str | None = None, rc: str | None = None) -> None:
    """Снимки фотофиниша / кадры VeriLynx на портал (тем же ключом). ReacTime и сектор без номера — нет."""
    from . import images as I
    lg = logging.getLogger("collector")
    kind = col.cfg.kind
    if col.portal is None or kind not in ("finish", "field") or (kind == "field" and not col.cfg.sector):
        return
    folder = I.resolve_folder(home, kind, col.cfg.sector, arg)
    if folder is None:
        lg.info("снимки: папка выгрузки Lynx не задана (нет C:\\Lynx) — снимки на портал не отправляются")
        return
    if not folder.is_dir():
        lg.warning("снимки: папки %s нет — снимки на портал не отправляются", folder)
        return
    get_db = lambda: col.store.db
    col.images = I.ImageSender(home, kind, folder, lambda: col.portal.key if col.portal else "", col.portal.url,
                               lookup=I.store_lookup(get_db), known_events=I.store_events(get_db))
    col.images.dir_file = I.dir_file(home, kind, col.cfg.sector)
    from .window import set_images
    set_images(col.images)
    # Lynx сам снимки не выгружает — просим его по Remote Control (порт 7100 / 7101)
    from .lynx_rc import LynxExporter, PORTS
    pf = home / (f"lynx_rc_field_{col.cfg.sector}.port" if kind == "field" else "lynx_rc_finish.port")
    if rc is not None:
        pf.write_text(rc.strip() + "\n", encoding="utf-8")
    try:
        v = pf.read_text(encoding="utf-8").strip()
    except OSError:
        v = ""
    if v == "-":
        lg.info("снимки: выгрузку через Remote Control выключили (--lynx-rc -) — жду файлы от Lynx в %s", folder)
        return
    port = int(v) if v.isdigit() else PORTS[kind]
    col.lynx_rc = LynxExporter(kind, folder, port=port)
    lg.info("снимки: прошу %s выгружать снимки (127.0.0.1:%d) в %s",
            "FinishLynx" if kind == "finish" else "VeriLynx", port, folder)


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="LimitCollector")
    p.add_argument("--node", default="Сектор 1", help="отображаемое имя узла")
    p.add_argument("--type", dest="kind", choices=["field", "finish", "reaction"], default="field",
                   help="field — FieldLynx, finish — FinishLynx, reaction — ReacTime")
    p.add_argument("--sector", type=int, default=None, help="номер сектора 1–6 (для портала)")
    p.add_argument("--reaction-port", type=int, default=1957, help="ReacTime шлёт RIF сюда (127.0.0.1)")
    p.add_argument("--portal-key", default=None, help="ключ портала BFLA-…; запоминается в portal.key")
    p.add_argument("--portal-url", default=None, help="адрес приёмника портала (только wss://)")
    p.add_argument("--no-portal", action="store_true", help="не отправлять на портал")
    p.add_argument("--lynx-rc", default=None, help="порт Remote Control Lynx для выгрузки снимков (7100 FinishLynx, 7101 VeriLynx); «-» — не просить")
    p.add_argument("--images", default=None, help="папка выгрузки снимков Lynx (запоминается); «-» — не отправлять снимки")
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
    return p


def main(argv: list[str] | None = None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    if sys.stdout is None or "--window" in argv:     # exe без консоли — своё окно, иначе процесс невидим
        from .window import run_in_window
        from .. import __version__
        argv = [x for x in argv if x != "--window"]
        return run_in_window(lambda: _main(argv), __version__, key=" ".join(argv) or "auto")
    return _main(argv)


def _main(argv: list[str]) -> None:
    if not argv or argv in (["--auto"],):            # двойной щелчок по LimitCollector.exe — автопоиск
        home = home_dir()
        _setup_logging(home)
        return auto_main(home)
    a = _parser().parse_args(argv)
    home = a.home or home_dir()
    _setup_logging(home)
    from .. import __version__
    logging.getLogger("collector").info("LIMIT Арена v%s", __version__)
    _console_look(a, __version__)
    keep = None if a.keep_days == "never" else int(a.keep_days)
    from .app import saved_name
    a.node = saved_name(home, a.ws_port) or a.node       # переименован в Контроллере — его название
    cfg = Config(home=home, node=a.node, kind=a.kind, encoding=a.encoding,
                 results_port=a.results_port, timer_port=a.timer_port, finish_port=a.finish_port, finish_timer_port=a.finish_timer_port,
                 listen=a.listen, sector=a.sector, reaction_port=a.reaction_port,
                 ws_port=a.ws_port, keep_days=keep)
    from ..licence import Guard
    guard = Guard(home)
    if not guard.check() and not wait_licence(guard, cfg):
        sys.exit(3)
    logging.getLogger("collector").info("%s", guard.status())
    set_status(f"{a.node}{' (демо)' if a.demo else ''}: работает. Экраны подключаются к порту {a.ws_port}.")
    replay, speed = None, 1.0
    if a.replay:
        replay, speed = parse_replay(a.replay)
    for attempt in (1, 2):
        col = Collector(cfg)
        attach_portal(col, home, a.portal_key, a.portal_url, a.no_portal, a.images, a.lynx_rc)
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
                ans = input("Закрыть его и запустить этот? [Д/н]: ").strip().lower() if sys.stdin else "д"
            except (EOFError, RuntimeError):
                ans = "д"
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

    if sys.stdin is not None:
        threading.Thread(target=console, daemon=True).start()
    set_status(f"{guard.error}.\nВключите Контроллер с ключом — он передаст сам, или вставьте ключ ниже.", locked=True)

    def from_window(line: str) -> str:
        if guard.apply(line):
            done.set()
            return ""
        return guard.error or "не подошёл"
    set_key_sink(from_window)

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
    finally:
        set_key_sink(None)
        set_status("Ключ есть. Запускаю…", locked=False)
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
