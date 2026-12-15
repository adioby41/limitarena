"""Мастер «Что настроить?» в окне Сборщика (макет одобрен 15.12.2026).

Сначала выбор программы (плитки со статусом), потом по кнопке — пошаговая настройка: что сделать, где в меню,
значения с кнопкой «Копировать» и отметка, работает ли шаг. Здесь только данные (для окна и памятки) —
так их можно проверить тестами без Qt.
"""
from __future__ import annotations

import html
import time
from dataclasses import dataclass, field

OK, WAIT, WARN = "ok", "wait", "warn"


@dataclass
class Item:
    label: str
    value: str
    copy: bool = True            # кнопка «Копировать»
    folder: str = ""             # «Открыть папку» / «Выбрать…»: вид стартовых (track / verilynx) или "" — нет


@dataclass
class Step:
    title: str
    where: str
    items: list[Item] = field(default_factory=list)
    state: tuple[str, str] | None = None      # (ok|wait|warn, текст)
    action: str = ""                          # особая кнопка: "scripts" — положить скрипты, "portal" — ключ


@dataclass
class Program:
    pid: str
    title: str
    about: str
    icon: str
    state: tuple[str, str]
    steps: list[Step] = field(default_factory=list)


def _ago(ts: float) -> str:
    return time.strftime("%H:%M", time.localtime(ts)) if ts else ""


def _feed_state(sl: dict, kind: str) -> tuple[str, str]:
    f = (sl or {}).get(kind)
    if not f:
        return WAIT, "ещё не нужны"
    if f.get("busy"):
        return WARN, "файл занят Lynx — повторяю"
    if f.get("heats"):
        return OK, f"{_ago(f.get('at', 0))} · забегов {f['heats']}" if f.get("at") else f"забегов {f['heats']}"
    return (WARN, f["error"]) if f.get("error") else (WAIT, "жду портал")


def field_ports(n: int) -> tuple[int, int]:
    return 2000 + n, (2040 + n if n >= 10 else 2020 + n)


def build(hub=None, sector: int = 1, portal: dict | None = None) -> list[Program]:
    """Все программы и шаги. hub — Hub (статусы), sector — номер сектора для портов FieldLynx."""
    roles = getattr(hub, "roles", {}) if hub is not None else {}
    sl = hub.startlists.status() if hub is not None else {}
    folders = {k: ", ".join(v.get("folders") or []) for k, v in sl.items()}

    def chan(rid: str, name: str) -> bool:
        r = roles.get(rid)
        c = getattr(getattr(r, "col", None), "channels", {}).get(name) if r else None
        return bool(c and c.connected)

    def chan_state(rid, name, off="не подключено"):
        return (OK, "идут данные") if chan(rid, name) else (WAIT, off)

    progs: list[Program] = []

    # ---------- FinishLynx ----------
    fin = "finish" in roles
    fin_rc = bool(getattr(hub, "finish_rc", False))
    progs.append(Program("finish", "FinishLynx", "Фотофиниш: результаты, время, снимки", "flag",
                         (OK, "подключён") if fin else (WAIT, "не найден"), [
        Step("Скрипт табло", "Кнопка кладёт limit_arena_finish.lss в папку FinishLynx (где FinishLynx.exe)",
             [], None, "scripts"),
        Step("Табло результатов «limit»", "File → Options → Табло → «Новое»",
             [Item("Сценарий", "limit_arena_finish.lss"), Item("Порт", "Network (connect)", False),
              Item("IP : порт", "127.0.0.1 : 2000"), Item("Кодировка", "Юникод", False),
              Item("Время работы / Результаты", "Выкл. / Авто", False)], chan_state("finish", "results")),
        Step("Бегущее время «limit_time»", "То же окно, второе табло",
             [Item("Сценарий", "limit_arena_finish.lss"), Item("IP : порт", "127.0.0.1 : 2030"),
              Item("Время работы / Результаты", "Нормально / Выкл.", False)], chan_state("finish", "timer")),
        Step("Время по первому лучу «limit_stop_time»", "Третье табло: время останавливается на первом луче",
             [Item("Сценарий", "limit_arena_finish.lss"), Item("IP : порт", "127.0.0.1 : 2031"),
              Item("Время работы", "остановка по первому лучу", False), Item("Результаты", "Выкл.", False)],
             chan_state("finish", "stop", "не найдено — время победителя не будет")),
        Step("Снимки фотофиниша", "File → Options → Общие → Remote Control; Image → Options → JPEG Quality 100",
             [Item("Режим", "Network (listen)", False), Item("Порт", "7100")],
             (OK, "отвечает") if fin_rc else (WAIT, "не отвечает")),
        Step("Стартовые с портала", "Ничего нажимать не нужно: FinishLynx перечитывает lynx.evt сам",
             [Item("Входной каталог", folders.get("track") or "C:\\Lynx", False, "track")],
             _feed_state(sl, "track")),
        Step("Буфер порта", "Ctrl+Shift и File → Options → Scoreboards", [Item("PortBuffer", "32768")]),
    ]))

    # ---------- FieldLynx ----------
    rp, tp = field_ports(sector)
    rid = f"field:{sector}"
    sec_on = rid in roles
    nx = getattr(hub, "nx", None)
    nx_seen = bool(nx and nx.last_seen and time.time() - nx.last_seen < 6 * 3600)
    any_field = any(r.startswith("field:") for r in roles)
    progs.append(Program("field", f"FieldLynx · сектор {sector}", "Сектор: результаты, таймер, стартовые", "ruler",
                         (OK, "подключён") if sec_on else (WARN, "только стартовые") if nx_seen
                         else (OK, "другой сектор") if any_field else (WAIT, "не найден"), [
        Step("Скрипты табло", "Кнопка кладёт limit_arena_results.lss и limit_arena_field.lss в папку FieldLynx",
             [], None, "scripts"),
        Step("Табло результатов", "Options → Табло → «Новое»",
             [Item("Скрипт", "limit_arena_results.lss"), Item("Режим", "Network (connect)", False),
              Item("IP : порт", f"127.0.0.1 : {rp}"), Item("Кодировка", "Юникод", False)],
             chan_state(rid, "results")),
        Step("Табло таймера", "Второе табло, Settings… → Output Athlete Timer",
             [Item("Скрипт", "limit_arena_field.lss"), Item("IP : порт", f"127.0.0.1 : {tp}")],
             chan_state(rid, "timer")),
        Step("Стартовые (вместо NetExchange)", "Options → База данных. NetExchange не запускать",
             [Item("Serial", "Network (connect)", False), Item("IP : порт", "127.0.0.1 : 1950"),
              Item("Кодировка", "Юникод", False),
              Item("Загрузить", "«Загрузить вид» → «Загрузить расписание» → выбрать виды → Ок", False)],
             (WARN, "порт 1950 занят — выключите NetExchange") if nx and nx.busy else
             (OK, f"FieldLynx обращался {_ago(nx.last_seen)} · видов {len(nx.heats)}") if nx_seen else
             _feed_state(sl, "field") if "field" in sl else (WAIT, "FieldLynx ещё не обращался")),
    ]))

    # ---------- VeriLynx ----------
    ver = bool(getattr(hub, "verilynx", False))
    progs.append(Program("verilynx", "VeriLynx", "Заступ: кадры попыток", "video",
                         (OK, "найден") if ver else (WAIT, "не найден"), [
        Step("Кадры заступа", "File → Ctrl+Shift+Options → RemoteControl, затем перезапустить VeriLynx",
             [Item("SerialPort", "-2,0.0.0.0,7101")], (OK, "отвечает") if ver else (WAIT, "не отвечает")),
        Step("Стартовые с портала", "Только прыжки с заступом. VeriLynx перечитывает lynx.evt сам",
             [Item("Входной каталог", folders.get("verilynx") or "C:\\Lynx", False, "verilynx")],
             _feed_state(sl, "verilynx") if ver else (WAIT, "после того как VeriLynx найден")),
    ]))

    # ---------- ReacTime ----------
    rt = getattr(hub, "rt", None)
    rt_on = bool(rt and rt.connected)
    progs.append(Program("reactime", "ReacTime", "Реакция и фальстарт", "run",
                         (OK, "подключён") if rt_on else (WAIT, "не найден"), [
        Step("Реакция в Сборщик", "File → Options → Database",
             [Item("FinishLynx RIF Port", "Network (connect)", False), Item("IP : порт", "127.0.0.1 : 1998")],
             (OK, f"подключён · забег {rt.status()['heat']}" if rt.heat else "подключён") if rt_on
             else (WARN, "порт 1998 занят") if rt and rt.busy else (WAIT, "не подключён")),
        Step("Стартовые с портала", "Database → Input Directory (тот же файл бега, что у FinishLynx)",
             [Item("Data Source", "Files · Unicode", False),
              Item("Input Directory", folders.get("track") or "C:\\Lynx", False, "track")],
             _feed_state(sl, "track")),
    ]))

    # ---------- Портал ----------
    st = portal or {}
    level = {"green": OK, "yellow": WARN, "red": WARN}.get(st.get("level", ""), WAIT)
    progs.append(Program("portal", "Портал", "Ключ соревнования", "world",
                         (level, st.get("text") or "нет ключа"), [
        Step("Ключ соревнования", "Портал → соревнование → настройки → «Ключ для Сборщика»",
             [Item("Ключ", st.get("key") or "не введён", False)], (level, st.get("text") or "нет ключа"), "portal"),
    ]))
    return progs


def memo_html(progs: list[Program], version: str = "") -> str:
    """Памятка для печати: все программы и шаги одной страницей."""
    e = html.escape
    out = ["<!DOCTYPE html><html lang='ru'><head><meta charset='utf-8'><title>LIMIT Сборщик — настройка программ</title>",
           "<style>body{font:14px/1.5 'Segoe UI',Arial,sans-serif;margin:24px;color:#111}h1{font-size:20px}"
           "h2{font-size:16px;margin:22px 0 6px;border-bottom:1px solid #ccc;padding-bottom:4px}"
           "ol{margin:0;padding-left:22px}li{margin:6px 0}.w{color:#555;font-size:12px}"
           "table{border-collapse:collapse;margin-top:3px}td{padding:1px 10px 1px 0;font-size:13px}"
           "code{font:13px Consolas,monospace;background:#f1f1f1;padding:1px 5px;border-radius:4px}"
           "@media print{body{margin:10mm}}</style></head><body>",
           f"<h1>LIMIT Сборщик — что где настроить{(' · v' + e(version)) if version else ''}</h1>"]
    for p in progs:
        out.append(f"<h2>{e(p.title)} <span class='w'>— {e(p.about)}</span></h2><ol>")
        for s in p.steps:
            out.append(f"<li><b>{e(s.title)}</b><div class='w'>{e(s.where)}</div>")
            if s.items:
                out.append("<table>" + "".join(f"<tr><td>{e(i.label)}</td><td><code>{e(i.value)}</code></td></tr>"
                                               for i in s.items) + "</table>")
            out.append("</li>")
        out.append("</ol>")
    out.append("</body></html>")
    return "".join(out)
