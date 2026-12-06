"""Демо-поток FieldLynx (--demo) байт в байт по limit_arena_*.lss.

Генерирует то, что FieldLynx выдал бы на порты 1956 (результаты) и
1955 (таймер) в кодировке Unicode (UTF-16LE).
Вертикальные отметки (O / XO / XXX) — УСЛОВНЫЙ формат до сверки с .bin.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterator

SOH, STX, ETX, EOT, SEP = "\x01", "\x02", "\x03", "\x04", "\x05"


def _trigger_lines(mark: str) -> str:
    # Повторяет смысл строк Command=Trigger из limit_arena_results.lss.
    blank = not mark.strip()
    return ("Command=Trigger;Name=T0;Action=Off;\n"
            "Command=Trigger;Name=M0;Action=On;\n"
            f"Command=Trigger;Name=T{'0' if blank else '23'};Action=On;\n"
            f"Command=Trigger;Name=M{'0' if blank else '23'};Action=Off;\n")


def results_page(official: str, name: str, ev: int, rnd: int, flight: int,
                 lines: list[tuple]) -> str:
    """lines: (place, attempt, bib, name, team, mark, wind)."""
    code = f"{ev:03d}-{rnd}-{flight:02d}"
    head = SOH + "R" + STX + SEP.join([official, name, "", str(ev), str(rnd),
                                       str(flight), code, ""]) + SEP
    out = head
    for place, att, bib, nm, team, mark, wind in lines:
        out += SEP.join([str(place), str(att), str(bib), nm, team, mark, wind, ""]) + SEP
        out += ETX + EOT + "\n" + _trigger_lines(mark)
    if not lines:
        out += ETX + EOT
    out += ETX + EOT                         # трейлер
    return out


def timer_frame(text: str) -> str:
    return SOH + "T" + STX + f"{text:<15.15}" + ETX + EOT


@dataclass
class Step:
    delay: float
    channel: str       # results | timer
    data: bytes


ATHLETES = [
    ("154", "ДЕМИДИК Дмитрий", "Гродненская"),
    ("212", "КОВАЛЕНКО Иван", "Минск"),
    ("87", "СИДОРОВ Пётр", "Брестская"),
]


def scenario(enc: str = "utf-16le", fast: bool = False) -> Iterator[Step]:
    k = 0.02 if fast else 1.0

    def res(text: str, delay: float = 1.0) -> Step:
        return Step(delay * k, "results", text.encode(enc))

    def tick(text: str) -> Step:
        return Step(0.1 * k, "timer", timer_frame(text).encode(enc))

    # Прыжок в длину, 3 попытки
    lj = {"154": ["7.42", "X", "7.82"], "212": ["7.10", "7.55", "-"], "87": ["6.95", "7.01", "7.20"]}
    winds = ["+0.4", "+1.1", "+2.3"]
    best: dict[str, str] = {}
    for att in range(1, 4):
        for i, (bib, nm, team) in enumerate(ATHLETES):
            yield res(results_page("UNOFFICIAL", "Прыжок в длину", 12, 1, 1,
                                   [("", att, bib, nm, team, "", "")]))
            # как в записи FieldLynx: "1:00", затем "59", "58"…; "0" — таймер остановлен
            yield tick("1:00")
            for s in range(59, 49, -1):
                yield tick(str(s))
            yield tick("0")
            mark = lj[bib][att - 1]
            wind = winds[(att + i) % 3] if mark not in ("X", "-") else ""
            if mark not in ("X", "-") and mark > best.get(bib, ""):
                best[bib] = mark
            yield res(results_page("UNOFFICIAL", "Прыжок в длину", 12, 1, 1,
                                   [(i + 1, att, bib, nm, team, mark, "NW")]))   # ветер ещё не введён
            if wind:
                yield res(results_page("UNOFFICIAL", "Прыжок в длину", 12, 1, 1,
                                       [(i + 1, att, bib, nm, team, mark, wind)]))
        order = sorted(ATHLETES, key=lambda a: best.get(a[0], ""), reverse=True)
        yield res(results_page("UNOFFICIAL", "Прыжок в длину", 12, 1, 1,
                               [(p + 1, att, b, n, t, best.get(b, ""), "")
                                for p, (b, n, t) in enumerate(order)]))
    yield res(results_page("OFFICIAL", "Прыжок в длину", 12, 1, 1,
                           [(p + 1, 3, b, n, t, best.get(b, ""), "")
                            for p, (b, n, t) in enumerate(
                                sorted(ATHLETES, key=lambda a: best.get(a[0], ""), reverse=True))]))

    # Толкание ядра, 2 попытки, без ветра
    sp = {"154": ["17.20", "18.05"], "212": ["16.88", "X"], "87": ["17.95", "17.40"]}
    for att in range(1, 3):
        for bib, nm, team in ATHLETES:
            yield res(results_page("UNOFFICIAL", "Толкание ядра", 15, 1, 1,
                                   [("", att, bib, nm, team, sp[bib][att - 1], "")]))

    # Прыжок в высоту — формат как в записи FieldLynx 06.12.2026:
    # "2.00" — вызов на высоту, "2.00 XO" — серия, "2.05 ---" — пропуск высоты
    hj = [("154", "2.00", ["X", "XO"]), ("212", "2.00", ["O"]), ("87", "2.00", ["X", "XX", "XXX"]),
          ("212", "2.05", ["---"]), ("154", "2.05", ["O"])]
    for bib, height, series in hj:
        nm, team = next((n, t) for b, n, t in ATHLETES if b == bib)
        for att, marks in enumerate(series, start=1):
            yield res(results_page("UNOFFICIAL", "Прыжок в высоту", 20, 1, 1,
                                   [("", att, bib, nm, team, height, "")]))
            yield res(results_page("UNOFFICIAL", "Прыжок в высоту", 20, 1, 1,
                                   [("", att, bib, nm, team, f"{height} {marks}", "")]))


# ---------------- FinishLynx (ResulTV.lss) ----------------

def finish_page(layout: str, official: str, name: str, wind: str, ev: int, rnd: int, heat: int,
                lines: list[dict], start_type: str = "AUTO", code: str | None = None) -> str:
    """layout: 'Starts' | 'Results'. lines: словари с полями RunLine (недостающие — пусто)."""
    window = 1 if layout == "Starts" else 2
    code = code or f"{ev:03d}-{rnd}-{heat:02d}"
    out = f"Command=LayoutDraw;Name={layout};Window={window};Clear=1;\n"
    out += SOH + "R" + STX + SEP.join([official, name, wind, str(ev), str(rnd), str(heat),
                                       code, start_type, str(len(lines))]) + SEP
    order = ["place", "lane", "bib", "name", "team", "time", "delta", "cum_split", "last_split",
             "laps_to_go", "license", "reaction", "speed", "pace", "best_split"]
    for ln in lines:
        out += SEP.join(str(ln.get(k, "")) for k in order) + SEP
    out += ETX + EOT
    return out


def finish_time(text: str, stopped: bool = False) -> str:
    out = SOH + "T" + STX + f"{text:>15.15}" + ETX + EOT
    if stopped:
        out += "Command=Trigger;Name=F1;Action=On;\n"
    return out


RUNNERS = [
    (4, "301", "ПЕТРОВ Максим", "Минск", "10.21", "0.142"),
    (5, "318", "ИВАНОВ Артём", "Гродненская", "10.34", "0.131"),
    (3, "327", "КОЗЛОВ Денис", "Брестская", "10.38", "0.155"),
    (6, "340", "ОРЛОВ Илья", "Минская", "10.52", "0.168"),
]


def scenario_finish(enc: str = "utf-16le", fast: bool = False) -> Iterator[Step]:
    k = 0.02 if fast else 1.0

    def out(text: str, delay: float = 1.0) -> Step:
        return Step(delay * k, "results", text.encode(enc))

    yield out("Command=LayoutDraw;Clear=2;\n", 0.5)
    start = [{"lane": l, "bib": b, "name": n, "team": t} for l, b, n, t, _, _ in RUNNERS]
    yield out(finish_page("Starts", "UNOFFICIAL", "100 м Мужчины", "", 1, 3, 1, start), 2)
    for tenth in range(0, 104, 4):                       # бегущее время ~10 кадров/с
        yield out(finish_time(f"{tenth // 10}.{tenth % 10}"), 0.1 * 4)
    yield out(finish_time("10.21", stopped=True), 0.2)
    done: list[dict] = []
    for i, (l, b, n, t, tm, rt) in enumerate(RUNNERS):  # каждый кадр — весь забег
        done.append({"place": i + 1, "lane": l, "bib": b, "name": n, "team": t, "time": tm,
                     "reaction": rt})
        yield out(finish_page("Results", "UNOFFICIAL", "100 м Мужчины", "+1.2", 1, 3, 1,
                              list(done)), 0.6)
    yield out(finish_page("Results", "OFFICIAL", "100 м Мужчины", "+1.2", 1, 3, 1, done), 3)
    yield out(SOH + "M" + STX + "Награждение через 10 минут" + SEP + ETX + EOT, 2)
    yield out(finish_page("Results", "UNOFFICIAL", "", "", 0, 0, 0, [], code="000-0-00"), 3)
