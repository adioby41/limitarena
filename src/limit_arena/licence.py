"""Ключ LIMIT Арены: программы работают только с действующим ключом владельца (ТЗ п. 12).

Ключ — строка «LIMIT-…»: даты действия (с, по) и название, подписанные закрытым ключом владельца (Ed25519).
В программах только открытый ключ: проверить ключ можно, подделать — нет.
Ключ лежит в limit.key рядом с программой. Контроллер раздаёт свой ключ экранам и Сборщикам по сети.
Часы назад: в limit.seen помнится последний день работы; дата раньше него — ключ не принимается.
"""
from __future__ import annotations

import base64
import re
import struct
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

# Открытый ключ владельца (Дмитрий, БФЛА). Закрытый — только у владельца, в репозитории его нет.
PUBLIC_KEY = bytes.fromhex("942eb89f88741423db643c803b6c77837be502770516d19c477060007932537f")

EPOCH = date(2024, 1, 1)
MAGIC = b"L1"
PREFIX = "LIMIT-"
KEY_FILE = "limit.key"
SEEN_FILE = "limit.seen"


class BadKey(ValueError):
    pass


@dataclass(frozen=True)
class Licence:
    start: date
    end: date
    label: str
    code: str

    def text(self) -> str:
        return f"{self.label} · {self.start:%d.%m.%Y}–{self.end:%d.%m.%Y}"


def _b32(data: bytes) -> str:
    s = base64.b32encode(data).decode().rstrip("=")
    return PREFIX + "-".join(s[i:i + 8] for i in range(0, len(s), 8))


def make(private_key, start: date, end: date, label: str) -> str:
    """Ключ на даты start..end (включительно). private_key — Ed25519PrivateKey владельца."""
    lab = label.strip().encode("utf-8")[:60]
    payload = MAGIC + struct.pack(">HH", (start - EPOCH).days, (end - EPOCH).days) + lab
    return _b32(payload + private_key.sign(payload))


def parse(code: str, public_key: bytes | None = None) -> Licence:
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    m = re.search(r"LIMIT-[A-Z2-7\-\s]+", (code or "").upper())
    if not m:
        raise BadKey("Это не ключ LIMIT Арены")
    body = re.sub(r"[^A-Z2-7]", "", m.group(0)[len(PREFIX):])
    try:
        raw = base64.b32decode(body + "=" * (-len(body) % 8))
    except ValueError:
        raise BadKey("Ключ скопирован не полностью")
    if len(raw) < 6 + 64 or not raw.startswith(MAGIC):
        raise BadKey("Ключ скопирован не полностью")
    payload, sig = raw[:-64], raw[-64:]
    try:
        Ed25519PublicKey.from_public_bytes(public_key or PUBLIC_KEY).verify(sig, payload)
    except (InvalidSignature, ValueError):
        raise BadKey("Ключ не подходит")
    a, b = struct.unpack(">HH", payload[2:6])
    return Licence(EPOCH + timedelta(days=a), EPOCH + timedelta(days=b),
                   payload[6:].decode("utf-8", "replace"), _b32(raw))


class Guard:
    """Ключ этой программы: прочитать, проверить на сегодня, сохранить новый."""

    def __init__(self, home: Path, public_key: bytes | None = None) -> None:
        self.home = Path(home)
        self.public_key = public_key
        self.lic: Licence | None = None
        self.error = ""
        self.file_error = ""
        try:
            self.lic = parse((self.home / KEY_FILE).read_text(encoding="utf-8-sig", errors="replace"), public_key)
        except OSError:
            self.lic = None
        except BadKey as e:                  # файл есть, но ключ в нём не годится — сказать почему
            self.lic, self.file_error = None, f"В {KEY_FILE}: {e}"

    def _seen(self) -> date | None:
        try:
            return date.fromisoformat((self.home / SEEN_FILE).read_text().strip())
        except (OSError, ValueError):
            return None

    def check(self, today: date | None = None) -> bool:
        today = today or date.today()
        if self.lic is None:
            self.error = self.file_error or "Нет ключа"
            return False
        seen = self._seen()
        if seen and today < seen:
            self.error = f"Часы компьютера отстают: сегодня {today:%d.%m.%Y}, а работали уже {seen:%d.%m.%Y}"
            return False
        if today < self.lic.start:
            self.error = f"Ключ начнёт действовать {self.lic.start:%d.%m.%Y}"
            return False
        if today > self.lic.end:
            self.error = f"Ключ закончился {self.lic.end:%d.%m.%Y}"
            return False
        self.error = ""
        if seen != today:
            try:
                (self.home / SEEN_FILE).write_text(today.isoformat())
            except OSError:
                pass
        return True

    @property
    def ok(self) -> bool:
        return self.check()

    @property
    def code(self) -> str:
        return self.lic.code if self.lic else ""

    def apply(self, code: str, today: date | None = None) -> bool:
        """Новый ключ: сохраняется, только если подходит на сегодня."""
        try:
            lic = parse(code, self.public_key)
        except BadKey as e:
            self.error = str(e)
            return False
        old, self.lic = self.lic, lic
        if not self.check(today):
            self.lic = old
            return False
        try:
            (self.home / KEY_FILE).write_text(lic.code + "\n", encoding="utf-8")
        except OSError:
            pass
        return True

    def status(self) -> str:
        if self.check():
            return f"Ключ: {self.lic.text()}"
        return self.error
