"""Подпись на снимке для портала: фотофиниш — карточка тройки, сектор — карточка попытки.

Рисуется QPainter'ом в QImage (можно не в главном потоке). Оригинал Lynx не трогаем:
готовый JPEG пишется в data/photos/. Если Qt нет или данных о забеге ещё нет — снимок
уходит как есть (render возвращает None).
"""
from __future__ import annotations

import logging
import threading
from pathlib import Path

log = logging.getLogger("collector")

ASSETS = Path(__file__).resolve().parent.parent / "screen" / "assets"
DARK = "#16181D"
LINE = "#2A2E36"
TEXT = "#F2F2F2"
MUTED = "#A0A6AE"
ACCENT = "#C8F032"                      # фирменный цвет LIMIT
RED = "#E5484D"
GREEN = "#2FB760"
MEDALS = {1: "#F2C230", 2: "#C9CED6", 3: "#D9955B"}
_fonts: dict = {}
_lock = threading.Lock()


def person(name: str | None) -> tuple[str, str]:
    """Lynx шлёт «Имя Фамилия» -> («ФАМИЛИЯ», «Имя»)."""
    p = (name or "").split()
    if not p:
        return "", ""
    if len(p) == 1:
        return p[0].upper(), ""
    return p[-1].upper(), " ".join(p[:-1])


def _qt_ready() -> bool:
    try:
        from PySide6.QtGui import QGuiApplication
    except Exception:
        return False
    return QGuiApplication.instance() is not None


def _families() -> tuple[str, str]:
    with _lock:
        if not _fonts:
            from PySide6.QtGui import QFontDatabase
            for k, f in (("bold", "Oswald-Bold.ttf"), ("text", "DejaVuSans.ttf"), ("textb", "DejaVuSans-Bold.ttf")):
                i = QFontDatabase.addApplicationFont(str(ASSETS / "fonts" / f))
                fam = QFontDatabase.applicationFontFamilies(i) if i >= 0 else []
                _fonts[k] = fam[0] if fam else "Arial"
        return _fonts["bold"], _fonts["text"]


def _font(family: str, px: float, bold: bool = False):
    from PySide6.QtGui import QFont
    f = QFont(family)
    f.setPixelSize(max(8, int(px)))
    f.setBold(bold)
    return f


def _elide(p, text: str, width: float) -> str:
    from PySide6.QtCore import Qt
    return p.fontMetrics().elidedText(text, Qt.ElideRight, int(width))


def _logo(p, img_w: int, img_h: int, u: float) -> None:
    from PySide6.QtGui import QImage
    from PySide6.QtCore import QRectF
    logo = QImage(str(ASSETS / "logo.png"))
    if logo.isNull():
        return
    from PySide6.QtGui import QColor
    h = 56 * u
    w = h * logo.width() / max(1, logo.height())
    m, pad = 24 * u, 14 * u
    # логотип на тёмной плашке: на светлом снимке (белая дорожка) без неё он сливается
    c = QColor(DARK)
    c.setAlpha(235)
    p.setPen(QColor(0, 0, 0, 0))
    p.setBrush(c)
    p.drawRoundedRect(QRectF(img_w - w - m - 2 * pad, img_h - h - m - 2 * pad, w + 2 * pad, h + 2 * pad), 12 * u, 12 * u)
    p.drawImage(QRectF(img_w - w - m - pad, img_h - h - m - pad, w, h), logo)


def _card(p, x: float, y: float, w: float, h: float, u: float, stripe: str = ACCENT) -> None:
    from PySide6.QtGui import QColor
    from PySide6.QtCore import QRectF
    p.setPen(QColor(0, 0, 0, 0))
    c = QColor(DARK)
    c.setAlpha(235)
    p.setBrush(c)
    p.drawRoundedRect(QRectF(x, y, w, h), 12 * u, 12 * u)
    p.setBrush(QColor(stripe))
    p.drawRoundedRect(QRectF(x, y, 7 * u, h), 3 * u, 3 * u)


def finish_lines(heat: dict) -> list[dict]:
    """Тройка по местам из кадра результатов: [{place, name, team, time, reaction}]."""
    out = []
    for l in heat.get("lines") or []:
        try:
            pl = int(str(l.get("place") or "").strip())
        except ValueError:
            continue
        if 1 <= pl <= 3 and (l.get("time") or "").strip():
            out.append({"place": pl, "name": l.get("name") or "", "team": l.get("team") or "",
                        "time": (l.get("time") or "").strip(), "reaction": (l.get("reaction") or "").strip()})
    return sorted(out, key=lambda r: r["place"])[:3]


def _draw_finish(p, W: int, H: int, info: dict) -> None:
    from PySide6.QtGui import QColor
    from PySide6.QtCore import QRectF, Qt
    bold, text = _families()
    u = W / 1920
    rows = info.get("rows") or []
    if rows:
        rh, head = 64 * u, 54 * u
        cw, ch = 640 * u, head + rh * len(rows) + 8 * u
        x, y = 24 * u, H - ch - 24 * u
        _card(p, x, y, cw, ch, u)
        p.setPen(QColor(TEXT))
        p.setFont(_font(text, 24 * u, True))
        p.drawText(QRectF(x + 26 * u, y, cw - 40 * u, head), Qt.AlignVCenter | Qt.AlignLeft,
                   _elide(p, info.get("title") or "", cw - 40 * u))
        for i, r in enumerate(rows):
            ry = y + head + i * rh
            p.setPen(QColor(LINE))
            p.drawLine(int(x + 18 * u), int(ry), int(x + cw - 12 * u), int(ry))
            d = 32 * u
            p.setPen(QColor(0, 0, 0, 0))
            p.setBrush(QColor(MEDALS.get(r["place"], MUTED)))
            p.drawEllipse(QRectF(x + 24 * u, ry + (rh - d) / 2, d, d))
            p.setPen(QColor(DARK))
            p.setFont(_font(text, 18 * u, True))
            p.drawText(QRectF(x + 24 * u, ry + (rh - d) / 2, d, d), Qt.AlignCenter, str(r["place"]))
            sur, first = person(r["name"])
            nx, tw = x + 72 * u, 150 * u
            nw = cw - (nx - x) - tw - 20 * u
            p.setPen(QColor(TEXT))
            p.setFont(_font(bold, 28 * u))
            s = _elide(p, sur, nw)
            p.drawText(QRectF(nx, ry + 4 * u, nw, 34 * u), Qt.AlignLeft | Qt.AlignVCenter, s)
            sw = p.fontMetrics().horizontalAdvance(s + " ")
            p.setFont(_font(text, 21 * u))
            p.drawText(QRectF(nx + sw, ry + 4 * u, max(0, nw - sw), 34 * u), Qt.AlignLeft | Qt.AlignVCenter,
                       _elide(p, first, max(0, nw - sw)))
            p.setPen(QColor(MUTED))
            p.setFont(_font(text, 16 * u))
            p.drawText(QRectF(nx, ry + 36 * u, nw, 22 * u), Qt.AlignLeft | Qt.AlignVCenter, _elide(p, r["team"], nw))
            p.setPen(QColor(TEXT))
            p.setFont(_font(bold, 36 * u))
            tx = x + cw - tw - 20 * u
            p.drawText(QRectF(tx, ry + 2 * u, tw, 40 * u), Qt.AlignRight | Qt.AlignVCenter, r["time"])
            if r.get("reaction"):
                p.setPen(QColor(MUTED))
                p.setFont(_font(text, 15 * u))
                p.drawText(QRectF(tx, ry + 40 * u, tw, 20 * u), Qt.AlignRight | Qt.AlignVCenter, r["reaction"])
    _logo(p, W, H, u)


def _draw_field(p, W: int, H: int, info: dict) -> None:
    from PySide6.QtGui import QColor
    from PySide6.QtCore import QRectF, Qt
    bold, text = _families()
    u = W / 1280
    foul = (info.get("mark") or "").strip().upper() == "X"
    # плашка вверху по центру: ЗАСТУП / результат попытки
    label = "ЗАСТУП" if foul else ("ПОПЫТКА" + (f" {info['attempt']}" if info.get("attempt") else ""))
    value = "" if foul else (info.get("mark") or "").strip()
    bw = 300 * u
    bh = (58 if not value else 120) * u
    bx, by = (W - bw) / 2, 24 * u
    p.setPen(QColor(0, 0, 0, 0))
    p.setBrush(QColor(RED if foul else GREEN))
    p.drawRoundedRect(QRectF(bx, by, bw, 50 * u), 10 * u, 10 * u)
    p.setPen(QColor("#FFFFFF"))
    p.setFont(_font(text, 26 * u, True))
    p.drawText(QRectF(bx, by, bw, 50 * u), Qt.AlignCenter, label)
    if value:
        c = QColor(DARK)
        c.setAlpha(235)
        p.setPen(QColor(0, 0, 0, 0))
        p.setBrush(c)
        p.drawRoundedRect(QRectF(bx, by + 44 * u, bw, bh - 44 * u), 10 * u, 10 * u)
        p.setPen(QColor(TEXT))
        p.setFont(_font(bold, 52 * u))
        p.drawText(QRectF(bx, by + 46 * u, bw, bh - 46 * u), Qt.AlignCenter, value)
    # карточка спортсмена внизу слева
    if info.get("name"):
        cw, ch = 600 * u, 108 * u
        x, y = 24 * u, H - ch - 24 * u
        _card(p, x, y, cw, ch, u, RED if foul else ACCENT)
        sur, first = person(info["name"])
        nx, nw = x + 28 * u, cw - 44 * u
        p.setPen(QColor(TEXT))
        p.setFont(_font(bold, 30 * u))
        s = _elide(p, sur, nw)
        p.drawText(QRectF(nx, y + 8 * u, nw, 38 * u), Qt.AlignLeft | Qt.AlignVCenter, s)
        sw = p.fontMetrics().horizontalAdvance(s + " ")
        p.setFont(_font(text, 22 * u))
        p.drawText(QRectF(nx + sw, y + 8 * u, max(0, nw - sw), 38 * u), Qt.AlignLeft | Qt.AlignVCenter,
                   _elide(p, first, max(0, nw - sw)))
        p.setPen(QColor(MUTED))
        p.setFont(_font(text, 17 * u))
        p.drawText(QRectF(nx, y + 44 * u, nw, 24 * u), Qt.AlignLeft | Qt.AlignVCenter, _elide(p, info.get("team") or "", nw))
        line = " · ".join(x for x in (f"№{info['bib']}" if info.get("bib") else "", info.get("event") or "",
                                       f"попытка {info['attempt']}" if info.get("attempt") else "") if x)
        p.setPen(QColor(TEXT))
        p.setFont(_font(text, 18 * u))
        p.drawText(QRectF(nx, y + 72 * u, nw, 26 * u), Qt.AlignLeft | Qt.AlignVCenter, _elide(p, line, nw))
    _logo(p, W, H, u)


def render(src: Path, dst: Path, kind: str, info: dict) -> Path | None:
    """Снимок src с подписью -> JPEG dst. None — рисовать нечем (нет Qt) или снимок не читается."""
    if not _qt_ready():
        return None
    try:
        from PySide6.QtGui import QImage, QPainter
        img = QImage(str(src))
        if img.isNull():
            return None
        img = img.convertToFormat(QImage.Format_RGB32)
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        try:
            (_draw_finish if kind == "finish" else _draw_field)(p, img.width(), img.height(), info)
        finally:
            p.end()
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_suffix(".tmp.jpg")
        if not img.save(str(tmp), "JPG", 92):
            return None
        tmp.replace(dst)
        return dst
    except Exception:
        log.exception("снимки: подпись не нарисована, %s уйдёт как есть", src.name)
        return None
