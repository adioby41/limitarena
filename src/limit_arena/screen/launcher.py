"""Окно запуска Экрана (окончательный вид согласован с Димой 15.12.2026).

  1. Что показывать: Маленький (табло, LED) · Большой Full HD · Линейка — у каждого свой размер по умолчанию.
  2. Где: монитор (по умолчанию 2-й — табло), весь монитор или свой размер и сдвиг (X, Y от левого верхнего угла
     монитора); предпросмотр мониторов в пропорциях; «Показать пример на табло» — тестовая картинка ровно
     в выбранной области (сетка, зелёная рамка, уголки, координаты, размер и сдвиг, цветные полосы, образец строк).
  3. Дополнительно: мини-окно с живой копией табло на мониторе 1; «В следующий раз запускать так сразу» —
     окно ждёт 10 с и запускает само (если на этом компьютере ещё не открыт другой Экран).
Выбор хранится в screen_launch.json рядом с программой.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

log = logging.getLogger("screen")

FILE = "screen_launch.json"
AUTO_SEC = 10
TYPES = {
    "small": {"title": "Маленький", "sub": "табло, LED", "w": 336, "h": 168, "whole": False,
              "layout": "auto", "home": None},
    "big": {"title": "Большой", "sub": "Full HD, таблицы", "w": 1920, "h": 1080, "whole": True,
            "layout": "big", "home": "big"},
    "ruler": {"title": "Линейка", "sub": "табло вдоль ямы", "w": 1680, "h": 168, "whole": False,
              "layout": "ruler", "home": "ruler"},
}


def default_cfg(kind: str = "small", monitors: int = 1) -> dict:
    t = TYPES[kind]
    return {"type": kind, "monitor": 2 if monitors > 1 else 1, "whole": t["whole"], "w": t["w"], "h": t["h"],
            "x": 0, "y": 0, "mini": monitors > 1, "auto": False}


def load(home: Path) -> dict:
    try:
        d = json.loads((Path(home) / FILE).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save(home: Path, cfg: dict) -> None:
    d = load(home)
    d.setdefault("types", {})[cfg["type"]] = cfg
    d["last"] = cfg["type"]
    try:
        (Path(home) / FILE).write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError:
        log.warning("окно запуска: не сохранить %s", FILE)


def remembered(home: Path, kind: str | None = None, monitors: int = 1) -> dict:
    d = load(home)
    kind = kind if kind in TYPES else d.get("last") if d.get("last") in TYPES else "small"
    cfg = default_cfg(kind, monitors)
    cfg.update({k: v for k, v in (d.get("types", {}).get(kind) or {}).items() if k in cfg})
    cfg["type"] = kind
    cfg["monitor"] = max(1, min(int(cfg.get("monitor") or 1), max(monitors, 1)))
    return cfg


def to_args(cfg: dict, screens: list[tuple[int, int, int, int]]) -> dict:
    """Выбор окна запуска -> параметры ScreenApp. screens — геометрия мониторов (x, y, w, h) по порядку."""
    t = TYPES[cfg["type"]]
    i = max(1, min(int(cfg.get("monitor") or 1), len(screens))) if screens else 1
    out = {"layout": t["layout"], "home": t["home"], "preview": bool(cfg.get("mini")), "monitor": str(i)}
    if cfg.get("whole"):
        out.update(mode="full", geometry=None)
    else:
        mx, my = (screens[i - 1][0], screens[i - 1][1]) if screens else (0, 0)
        out.update(mode="led", geometry=(mx + int(cfg["x"]), my + int(cfg["y"]), int(cfg["w"]), int(cfg["h"])))
    return out


def area(cfg: dict, screen: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    """Выбранная область в координатах рабочего стола."""
    x, y, w, h = screen
    if cfg.get("whole"):
        return x, y, w, h
    return x + int(cfg["x"]), y + int(cfg["y"]), int(cfg["w"]), int(cfg["h"])


STYLE = """
QDialog{background:#1B1D1F;color:#EDEAE0;font-size:13px}
QLabel{color:#EDEAE0}
QLabel#muted{color:#8C9196;font-size:12px}
QLabel#sec{font-size:14px;font-weight:bold;margin-top:6px}
QPushButton{background:#2C3034;border:1px solid #3A4045;border-radius:14px;padding:7px 16px;color:#EDEAE0}
QPushButton:hover{border:1px solid #6A7178}
QPushButton#go{background:#C8F032;color:#111;border:none;font-weight:bold}
QPushButton#type{border-radius:12px;padding:10px;text-align:left}
QPushButton#type:checked{border:2px solid #C8F032;background:#24282C}
QComboBox,QSpinBox{background:#24282C;border:1px solid #33383D;border-radius:8px;padding:4px 8px;color:#EDEAE0;min-height:22px}
QComboBox QAbstractItemView{background:#24282C;color:#EDEAE0}
QCheckBox,QRadioButton{color:#EDEAE0;spacing:8px}
QFrame#box{background:#202326;border:1px solid #33383D;border-radius:14px}
"""


def _screens():
    from PySide6.QtGui import QGuiApplication
    out = []
    prim = QGuiApplication.primaryScreen()
    for i, s in enumerate(QGuiApplication.screens(), 1):
        g = s.geometry()
        name = (s.model() or s.name() or "").strip()
        out.append({"i": i, "geo": (g.x(), g.y(), g.width(), g.height()), "name": name, "primary": s is prim})
    return out


class TestPattern:
    """Пример на табло: окно без рамки ровно в выбранной области, поверх всех."""

    def __init__(self) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QWidget
        self.w = QWidget(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.w.paintEvent = self._paint
        self.rect = (0, 0, 336, 168)
        self.offset = (0, 0)

    def show(self, rect, offset) -> None:
        from PySide6.QtCore import QRect
        self.rect, self.offset = rect, offset
        self.w.setGeometry(QRect(*rect))
        self.w.show()
        self.w.raise_()
        self.w.update()

    def hide(self) -> None:
        self.w.hide()

    def visible(self) -> bool:
        return self.w.isVisible()

    def _paint(self, _ev) -> None:
        from PySide6.QtCore import QRect, Qt
        from PySide6.QtGui import QColor, QFont, QPainter, QPen
        p = QPainter(self.w)
        W, H = self.w.width(), self.w.height()
        p.fillRect(0, 0, W, H, QColor("#000000"))
        step = max(8, min(W, H) // 8)
        p.setPen(QPen(QColor("#2A2E33"), 1))
        for x in range(0, W, step):
            p.drawLine(x, 0, x, H)
        for y in range(0, H, step):
            p.drawLine(0, y, W, y)
        bars = ["#E5484D", "#3CCB5A", "#3B82F6", "#F2C230", "#FFFFFF", "#C8F032"]
        bh = max(4, H // 12)
        bw = W / len(bars)
        for i, c in enumerate(bars):
            p.fillRect(int(i * bw), H - bh - 3, int(bw) + 1, bh, QColor(c))
        green = QColor("#3CCB5A")
        p.setPen(QPen(green, 3))
        p.drawRect(1, 1, W - 3, H - 3)
        c = max(10, min(W, H) // 6)
        p.setPen(QPen(green, 6))
        for (x, y, dx, dy) in ((3, 3, 1, 1), (W - 4, 3, -1, 1), (3, H - 4, 1, -1), (W - 4, H - 4, -1, -1)):
            p.drawLine(x, y, x + dx * c, y)
            p.drawLine(x, y, x, y + dy * c)
        fs = max(7, min(H // 14, W // 30))
        f = QFont("Segoe UI")
        f.setPixelSize(fs)
        p.setFont(f)
        p.setPen(QColor("#C0DD97"))
        x0, y0, w0, h0 = self.rect
        m = c // 3 + 6
        p.drawText(QRect(m, m, W // 2, fs * 2), Qt.AlignLeft, f"{x0},{y0}")
        p.drawText(QRect(W // 2 - m, m, W // 2, fs * 2), Qt.AlignRight, f"{x0 + w0},{y0}")
        p.drawText(QRect(m, H - bh - fs * 2 - m, W // 2, fs * 2), Qt.AlignLeft | Qt.AlignBottom, f"{x0},{y0 + h0}")
        p.drawText(QRect(W // 2 - m, H - bh - fs * 2 - m, W // 2, fs * 2), Qt.AlignRight | Qt.AlignBottom,
                   f"{x0 + w0},{y0 + h0}")
        big = QFont("Segoe UI")
        big.setPixelSize(max(10, min(H // 5, W // 9)))
        big.setBold(True)
        p.setFont(big)
        p.setPen(QColor("#FFFFFF"))
        p.drawText(QRect(0, int(H * 0.18), W, int(H * 0.3)), Qt.AlignCenter, f"{w0} × {h0}")
        f2 = QFont("Segoe UI")
        f2.setPixelSize(max(8, min(H // 12, W // 22)))
        p.setFont(f2)
        p.setPen(QColor("#8C9196"))
        p.drawText(QRect(0, int(H * 0.46), W, int(H * 0.14)), Qt.AlignCenter,
                   f"сдвиг X {self.offset[0]}, Y {self.offset[1]}")
        p.setPen(QColor("#EDEAE0"))
        rows = ["1   4   ИВАНОВ Иван      10.21", "2   5   ПЕТРОВ Пётр      10.34"]
        rh = max(8, int(H * 0.1))
        f3 = QFont("Consolas")
        f3.setPixelSize(max(7, min(rh - 2, W // 28)))
        p.setFont(f3)
        for i, r in enumerate(rows):
            p.drawText(QRect(0, int(H * 0.62) + i * rh, W, rh), Qt.AlignCenter, r)
        p.end()


class MonitorsView:
    """Мониторы в пропорциях: выбранный — светлее, выбранная область — зелёным."""

    def __init__(self, get) -> None:
        from PySide6.QtWidgets import QWidget
        self.get = get
        self.w = QWidget()
        self.w.setMinimumHeight(150)
        self.w.paintEvent = self._paint

    def update(self) -> None:
        self.w.update()

    def _paint(self, _ev) -> None:
        from PySide6.QtCore import QRectF, Qt
        from PySide6.QtGui import QColor, QFont, QPainter, QPen
        screens, cfg = self.get()
        if not screens:
            return
        p = QPainter(self.w)
        p.setRenderHint(QPainter.Antialiasing)
        xs = [s["geo"][0] for s in screens] + [s["geo"][0] + s["geo"][2] for s in screens]
        ys = [s["geo"][1] for s in screens] + [s["geo"][1] + s["geo"][3] for s in screens]
        bx, by, bw, bh = min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)
        pad = 10
        k = min((self.w.width() - 2 * pad) / max(bw, 1), (self.w.height() - 2 * pad) / max(bh, 1))
        ox = (self.w.width() - bw * k) / 2
        oy = (self.w.height() - bh * k) / 2

        def r(x, y, w, h):
            return QRectF(ox + (x - bx) * k, oy + (y - by) * k, w * k, h * k)
        f = QFont()
        f.setPixelSize(13)
        f.setBold(True)
        p.setFont(f)
        for s in screens:
            sel = s["i"] == cfg["monitor"]
            p.setPen(QPen(QColor("#6A7178" if sel else "#3A4045"), 1.5))
            p.setBrush(QColor("#2C3034" if sel else "#202326"))
            rr = r(*s["geo"]).adjusted(3, 3, -3, -3)
            p.drawRoundedRect(rr, 6, 6)
            p.setPen(QColor("#EDEAE0" if sel else "#8C9196"))
            p.drawText(rr.adjusted(6, 4, -6, -4), Qt.AlignLeft | Qt.AlignTop,
                       f"{s['i']}" + (" · основной" if s["primary"] else ""))
        cur = next((s for s in screens if s["i"] == cfg["monitor"]), screens[0])
        ax, ay, aw, ah = area(cfg, cur["geo"])
        p.setPen(QPen(QColor("#3CCB5A"), 2))
        p.setBrush(QColor(60, 203, 90, 70))
        p.drawRect(r(ax, ay, aw, ah))
        p.end()


class Launcher:
    """Диалог. run() -> выбор (dict) или None (закрыли)."""

    def __init__(self, home: Path, kind: str | None = None, cfg: dict | None = None, allow_auto: bool = True,
                 restart: bool = False) -> None:
        from PySide6.QtCore import Qt, QTimer
        from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QDialog, QFrame, QGridLayout, QHBoxLayout,
                                       QLabel, QPushButton, QRadioButton, QSpinBox, QVBoxLayout)
        self.home = Path(home)
        self.screens = _screens()
        n = len(self.screens)
        self.cfg = dict(cfg) if cfg else remembered(self.home, kind, n)
        self.pattern = TestPattern()
        self._busy = False
        d = self.dlg = QDialog()
        d.setWindowTitle("LIMIT Экран — запуск")
        d.setStyleSheet(STYLE)
        d.setMinimumWidth(640)
        lay = QVBoxLayout(d)
        lay.setSpacing(8)

        # 1. что показывать
        lay.addWidget(self._sec("1. Что показывать"))
        row = QHBoxLayout()
        self.types = QButtonGroup(d)
        self.type_btn = {}
        for t, info in TYPES.items():
            b = QPushButton(f"{info['title']}\n{info['sub']} · {info['w']}×{info['h']}")
            b.setObjectName("type")
            b.setCheckable(True)
            b.setMinimumHeight(56)
            self.types.addButton(b)
            self.type_btn[t] = b
            b.clicked.connect(lambda _=False, t=t: self.set_type(t))
            row.addWidget(b)
        lay.addLayout(row)

        # 2. где
        lay.addWidget(self._sec("2. Где"))
        box = QFrame()
        box.setObjectName("box")
        g = QGridLayout(box)
        g.setHorizontalSpacing(12)
        g.setVerticalSpacing(8)
        g.addWidget(QLabel("Монитор"), 0, 0)
        self.mon = QComboBox()
        for s in self.screens:
            x, y, w, h = s["geo"]
            self.mon.addItem(f"{s['i']} · {s['name'] or 'монитор'} · {w}×{h}"
                             + (" · основной" if s["primary"] else " · табло"), s["i"])
        self.mon.currentIndexChanged.connect(self._changed)
        g.addWidget(self.mon, 0, 1, 1, 3)
        self.whole = QRadioButton("На весь монитор")
        self.part = QRadioButton("Свой размер и сдвиг")
        self.whole.toggled.connect(self._changed)
        g.addWidget(self.whole, 1, 0, 1, 2)
        g.addWidget(self.part, 1, 2, 1, 2)
        self.spins = {}
        for i, (key, label) in enumerate((("w", "Ширина"), ("h", "Высота"), ("x", "Сдвиг X"), ("y", "Сдвиг Y"))):
            sp = QSpinBox()
            sp.setRange(0 if key in "xy" else 16, 16384)
            sp.setSuffix(" px")
            sp.setMinimumWidth(110)
            sp.valueChanged.connect(self._changed)
            self.spins[key] = sp
            lab = QLabel(label)
            lab.setObjectName("muted")
            g.addWidget(lab, 2 + i // 2, (i % 2) * 2)
            g.addWidget(sp, 2 + i // 2, (i % 2) * 2 + 1)
        g.setColumnStretch(1, 1)
        g.setColumnStretch(3, 1)
        self.view = MonitorsView(lambda: (self.screens, self.cfg))
        g.addWidget(self.view.w, 4, 0, 1, 4)
        prow = QHBoxLayout()
        self.show_pat = QPushButton("Показать пример на табло")
        self.show_pat.clicked.connect(self.toggle_pattern)
        prow.addWidget(self.show_pat)
        self.hint = QLabel("")
        self.hint.setObjectName("muted")
        prow.addWidget(self.hint, 1)
        g.addLayout(prow, 5, 0, 1, 4)
        lay.addWidget(box)

        # 3. дополнительно
        lay.addWidget(self._sec("3. Дополнительно"))
        self.mini = QCheckBox("Мини-окно с живой копией табло на мониторе 1 (закрыли — табло работает, вернуть из трея)")
        self.auto = QCheckBox(f"В следующий раз запускать так сразу (окно ждёт {AUTO_SEC} с)")
        lay.addWidget(self.mini)
        lay.addWidget(self.auto)

        foot = QHBoxLayout()
        self.count = QLabel("")
        self.count.setObjectName("muted")
        foot.addWidget(self.count, 1)
        self.stop = QPushButton("Не запускать сам")
        self.stop.clicked.connect(self.cancel_auto)
        self.stop.setVisible(False)
        foot.addWidget(self.stop)
        go = QPushButton("Перезапустить Экран" if restart else "Запустить")
        go.setObjectName("go")
        go.clicked.connect(self.accept)
        foot.addWidget(go)
        lay.addLayout(foot)

        self._load_cfg()
        self.left = 0
        self.tick = QTimer(d)
        self.tick.timeout.connect(self._tick)
        if allow_auto and self.cfg.get("auto"):
            self.left = AUTO_SEC
            self.stop.setVisible(True)
            self._tick_text()
            self.tick.start(1000)
        d.finished.connect(lambda *_: self.pattern.hide())

    @staticmethod
    def _sec(text):
        from PySide6.QtWidgets import QLabel
        lab = QLabel(text)
        lab.setObjectName("sec")
        return lab

    # ---------- состояние ----------
    def _load_cfg(self) -> None:
        self._busy = True
        c = self.cfg
        self.type_btn[c["type"]].setChecked(True)
        idx = self.mon.findData(c["monitor"])
        self.mon.setCurrentIndex(max(idx, 0))
        (self.whole if c["whole"] else self.part).setChecked(True)
        for k, sp in self.spins.items():
            sp.setValue(int(c[k]))
            sp.setEnabled(not c["whole"])
        self.mini.setChecked(bool(c["mini"]))
        self.auto.setChecked(bool(c["auto"]))
        self._busy = False
        self._changed()

    def set_type(self, kind: str) -> None:
        keep = {k: self.cfg[k] for k in ("monitor", "mini", "auto")}
        saved = remembered(self.home, kind, len(self.screens))
        self.cfg = {**saved, **keep, "type": kind}
        self.cancel_auto()
        self._load_cfg()

    def _changed(self, *_) -> None:
        if self._busy:
            return
        c = self.cfg
        c["monitor"] = self.mon.currentData() or 1
        c["whole"] = self.whole.isChecked()
        for k, sp in self.spins.items():
            sp.setEnabled(not c["whole"])
            c[k] = sp.value()
        cur = self._screen()
        if c["whole"]:
            self.hint.setText(f"Весь монитор {cur['geo'][2]}×{cur['geo'][3]}")
        else:
            out = c["x"] + c["w"] > cur["geo"][2] or c["y"] + c["h"] > cur["geo"][3]
            self.hint.setText("Область выходит за край монитора" if out else
                              f"{c['w']}×{c['h']}, сдвиг {c['x']}, {c['y']}")
        self.view.update()
        if self.pattern.visible():
            self._show_pattern()
        if getattr(self, "tick", None) is not None and self.tick.isActive():
            self.cancel_auto()

    def _screen(self) -> dict:
        return next((s for s in self.screens if s["i"] == self.cfg["monitor"]), self.screens[0])

    # ---------- пример ----------
    def _show_pattern(self) -> None:
        geo = area(self.cfg, self._screen()["geo"])
        off = (0, 0) if self.cfg["whole"] else (self.cfg["x"], self.cfg["y"])
        self.pattern.show(geo, off)
        self.show_pat.setText("Убрать пример")

    def toggle_pattern(self) -> None:
        self.cancel_auto()
        if self.pattern.visible():
            self.pattern.hide()
            self.show_pat.setText("Показать пример на табло")
        else:
            self._show_pattern()

    # ---------- автозапуск ----------
    def _tick_text(self) -> None:
        self.count.setText(f"Запуск как в прошлый раз через {self.left} с…")

    def _tick(self) -> None:
        self.left -= 1
        if self.left <= 0:
            self.tick.stop()
            self.accept()
            return
        self._tick_text()

    def cancel_auto(self) -> None:
        if hasattr(self, "tick") and self.tick.isActive():
            self.tick.stop()
        if hasattr(self, "count"):
            self.count.setText("")
            self.stop.setVisible(False)

    def accept(self) -> None:
        self.cfg["mini"] = self.mini.isChecked()
        self.cfg["auto"] = self.auto.isChecked()
        save(self.home, self.cfg)
        self.pattern.hide()
        self.dlg.accept()

    def run(self) -> dict | None:
        from PySide6.QtWidgets import QDialog
        ok = self.dlg.exec() == QDialog.Accepted
        self.pattern.hide()
        return dict(self.cfg) if ok else None

    def screen_geos(self) -> list[tuple[int, int, int, int]]:
        return [s["geo"] for s in self.screens]
