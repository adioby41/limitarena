"""LIMIT Ключи — генератор ключей для владельца (LimitKeys.exe). Без файла limit_owner.key бесполезен.

  LimitKeys.exe                           — меню
  LimitKeys.exe start 22.12.2026 23.12.2026 "Рождественские старты"
  LimitKeys.exe year 2027                 — ключи на каждую неделю (пн–вс) в файл
"""
from __future__ import annotations

import sys
from datetime import date, datetime, timedelta
from pathlib import Path

from .licence import make, parse

OWNER_FILE = "limit_owner.key"


def home_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path.cwd()


def load_owner(home: Path):
    from cryptography.hazmat.primitives import serialization
    for f in (home / OWNER_FILE, Path.cwd() / OWNER_FILE):
        if f.exists():
            return serialization.load_pem_private_key(f.read_bytes(), password=None)
    raise SystemExit(f"Нет файла {OWNER_FILE} рядом с программой — ключи делать нечем.")


def d(text: str) -> date:
    for fmt in ("%d.%m.%Y", "%d.%m.%y", "%Y-%m-%d"):
        try:
            return datetime.strptime(text.strip(), fmt).date()
        except ValueError:
            pass
    raise ValueError(f"Дата {text!r}: нужно ДД.ММ.ГГГГ")


def start_key(owner, start: date, end: date, label: str) -> str:
    if end < start:
        raise ValueError("Дата окончания раньше начала")
    code = make(owner, start, end, label)
    parse(code)                                   # тот ли открытый ключ в программах
    return code


def year_keys(owner, year: int) -> list[tuple[int, date, date, str]]:
    """Недели года пн–вс: первая — та, где есть 1 января."""
    mon = date(year, 1, 1) - timedelta(days=date(year, 1, 1).weekday())
    out, n = [], 1
    while mon.year <= year:
        sun = mon + timedelta(days=6)
        out.append((n, mon, sun, make(owner, mon, sun, f"Неделя {n} {year}")))
        mon, n = mon + timedelta(days=7), n + 1
    return out


def save(home: Path, name: str, text: str) -> Path:
    (home / "keys").mkdir(exist_ok=True)
    p = home / "keys" / name
    p.write_text(text, encoding="utf-8-sig")
    return p


def safe(name: str) -> str:
    return "".join(c if c.isalnum() or c in " ._-" else "_" for c in name).strip() or "ключ"


def do_start(home, owner, a, b, label) -> None:
    s, e = d(a), d(b)
    code = start_key(owner, s, e, label)
    p = save(home, f"{s:%Y-%m-%d} {safe(label)}.txt",
             f"LIMIT Арена — ключ «{label}», действует {s:%d.%m.%Y}–{e:%d.%m.%Y}\n\n{code}\n")
    print(f"\n{code}\n\nСохранено: {p}")


def do_year(home, owner, year: int) -> None:
    rows = year_keys(owner, year)
    lines = [f"LIMIT Арена — ключи на {year} год, по неделям (пн–вс). Хранить у себя.", ""]
    for n, s, e, code in rows:
        lines += [f"Неделя {n}: {s:%d.%m.%Y}–{e:%d.%m.%Y}", code, ""]
    p = save(home, f"LIMIT ключи {year}.txt", "\n".join(lines))
    print(f"Недель: {len(rows)}. Сохранено: {p}")


def main(argv: list[str] | None = None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    home = home_dir()
    owner = load_owner(home)
    if argv[:1] == ["start"] and len(argv) >= 4:
        return do_start(home, owner, argv[1], argv[2], " ".join(argv[3:]))
    if argv[:1] == ["year"] and len(argv) == 2:
        return do_year(home, owner, int(argv[1]))
    while True:
        print("\nLIMIT Ключи\n 1 — ключ на старт (даты и название)\n 2 — ключи по неделям на год\n 0 — выход")
        ch = input("> ").strip()
        try:
            if ch == "1":
                do_start(home, owner, input("С (ДД.ММ.ГГГГ): "), input("По (ДД.ММ.ГГГГ): "), input("Название: "))
            elif ch == "2":
                do_year(home, owner, int(input("Год: ")))
            elif ch in ("0", ""):
                return
        except ValueError as e:
            print(f"Ошибка: {e}")


if __name__ == "__main__":
    main()
