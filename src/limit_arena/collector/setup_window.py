"""Окно «Что настроить?»: плитки программ → пошаговая настройка (данные — setup_guide.py)."""
from __future__ import annotations

import logging
import shutil
import sys
from pathlib import Path

from . import setup_guide as G

log = logging.getLogger("collector")

ICONS = {"flag": "⚑", "ruler": "↔", "video": "▶", "run": "⏱", "world": "◎"}
COL = {G.OK: ("#173404", "#C0DD97", "#3CCB5A"), G.WAIT: ("#2C3034", "#8C9196", "#8C9196"),
       G.WARN: ("#412402", "#FAC775", "#F2C230")}
STYLE = """
QDialog{background:#1B1D1F;color:#EDEAE0;font-size:13px}
QLabel{color:#EDEAE0}
QLabel#muted{color:#8C9196;font-size:12px}
QLabel#title{font-size:16px;font-weight:bold}
QFrame#tile{background:#24282C;border:1px solid #33383D;border-radius:14px}
QFrame#tile:hover{border:1px solid #6A7178}
QFrame#card{background:#24282C;border:1px solid #33383D;border-radius:14px}
QFrame#step{border-top:1px solid #33383D}
QLabel#num{background:#2C3034;border-radius:12px;min-width:24px;max-width:24px;min-height:24px;max-height:24px;font-weight:bold}
QLabel#val{background:#2C3034;border-radius:6px;padding:2px 8px;font-family:Consolas,monospace}
QPushButton{background:#2C3034;border:1px solid #3A4045;border-radius:14px;padding:6px 14px;color:#EDEAE0}
QPushButton:hover{border:1px solid #6A7178}
QPushButton#flat{background:transparent;border:none;padding:2px 6px;color:#8C9196}
QPushButton#flat:hover{color:#EDEAE0}
QScrollArea{border:none;background:#1B1D1F}
QScrollArea > QWidget > QWidget{background:#1B1D1F}
QSpinBox{background:#24282C;border:1px solid #33383D;border-radius:8px;padding:3px 6px;color:#EDEAE0}
QLineEdit{background:#24282C;border:1px solid #33383D;border-radius:8px;padding:6px;color:#EDEAE0}
"""


def chip(state: tuple[str, str]):
    from PySide6.QtWidgets import QLabel
    bg, fg, _ = COL.get(state[0], COL[G.WAIT])
    lab = QLabel(("✓ " if state[0] == G.OK else "") + state[1])
    lab.setStyleSheet(f"background:{bg};color:{fg};border-radius:8px;padding:2px 9px;font-size:12px")
    return lab


def copy_text(value: str) -> str:
    """«127.0.0.1 : 2000» — в Lynx IP и порт в разных полях: копируется порт."""
    return value.split(":")[-1].strip() if " : " in value else value


class SetupDialog:
    def __init__(self, parent, home: Path, get_hub, get_portal, version: str = "") -> None:
        from PySide6.QtCore import Qt, QTimer
        from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSpinBox,
                                       QStackedWidget, QVBoxLayout, QWidget)
        self.home, self.get_hub, self.get_portal, self.version = Path(home), get_hub, get_portal, version
        self.cur: str | None = None
        d = self.dlg = QDialog(parent)
        d.setWindowTitle("LIMIT Сборщик — что настроить")
        d.setStyleSheet(STYLE)
        d.resize(720, 620)
        lay = QVBoxLayout(d)
        head = QHBoxLayout()
        self.title = QLabel("Что настроить?")
        self.title.setObjectName("title")
        self.back = QPushButton("← Назад")
        self.back.clicked.connect(self.show_pick)
        head.addWidget(self.title)
        head.addStretch(1)
        head.addWidget(QLabel("Сектор"))
        self.sector = QSpinBox()
        self.sector.setRange(1, 15)
        self.sector.setMinimumWidth(64)
        self.sector.setValue(self._guess_sector())
        self.sector.valueChanged.connect(lambda _: self.refresh(force=True))
        head.addWidget(self.sector)
        head.addWidget(self.back)
        lay.addLayout(head)
        self.found = QLabel()
        self.found.setObjectName("muted")
        lay.addWidget(self.found)
        self.stack = QStackedWidget()
        self.pick = QWidget()
        self.stack.addWidget(self.pick)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.stack.addWidget(self.scroll)
        lay.addWidget(self.stack, 1)
        foot = QHBoxLayout()
        foot.addStretch(1)
        memo = QPushButton("Памятка для печати")
        memo.clicked.connect(self.memo)
        close = QPushButton("Закрыть")
        close.clicked.connect(d.close)
        foot.addWidget(memo)
        foot.addWidget(close)
        lay.addLayout(foot)
        self._sig = ""
        self.timer = QTimer(d)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(1500)
        self.show_pick()

    # ---------- данные ----------
    def _guess_sector(self) -> int:
        hub = self.get_hub()
        for r in sorted(getattr(hub, "roles", {}) or {}):
            if r.startswith("field:"):
                return int(r.split(":")[1])
        return 1

    def programs(self):
        p = self.get_portal()
        return G.build(self.get_hub(), self.sector.value(), p.status() if p is not None else None)

    def _signature(self, progs) -> str:
        return repr([(p.pid, p.title, p.state, [(s.state, [(i.value) for i in s.items]) for s in p.steps]) for p in progs])

    def refresh(self, force: bool = False) -> None:
        hub = self.get_hub()
        self.found.setText(hub.found_text() if hub is not None else "")
        progs = self.programs()
        sig = self._signature(progs) + (self.cur or "")
        if sig == self._sig and not force:
            return
        self._sig = sig
        if self.cur is None:
            self._build_pick(progs)
        else:
            self._build_steps(next(p for p in progs if p.pid == self.cur))

    # ---------- страницы ----------
    def show_pick(self) -> None:
        self.cur = None
        self.title.setText("Что настроить?")
        self.back.setVisible(False)
        self.stack.setCurrentIndex(0)
        self.refresh(force=True)

    def open_program(self, pid: str) -> None:
        self.cur = pid
        self.back.setVisible(True)
        self.stack.setCurrentIndex(1)
        self.refresh(force=True)

    def _build_pick(self, progs) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QFrame, QGridLayout, QLabel, QVBoxLayout, QWidget
        old = self.pick.layout()
        if old is not None:
            QWidget().setLayout(old)                 # убрать старую сетку
        grid = QGridLayout(self.pick)
        grid.setSpacing(12)
        for i, p in enumerate(progs):
            t = QFrame()
            t.setObjectName("tile")
            t.setCursor(Qt.PointingHandCursor)
            v = QVBoxLayout(t)
            ic = QLabel(ICONS.get(p.icon, "•"))
            ic.setStyleSheet("font-size:22px")
            name = QLabel(p.title)
            name.setStyleSheet("font-weight:bold;font-size:14px")
            about = QLabel(p.about)
            about.setObjectName("muted")
            about.setWordWrap(True)
            v.addWidget(ic)
            v.addWidget(name)
            v.addWidget(about)
            v.addWidget(chip(p.state), 0, Qt.AlignLeft)
            t.mousePressEvent = (lambda ev, pid=p.pid: self.open_program(pid))
            grid.addWidget(t, i // 3, i % 3)
        grid.setRowStretch(grid.rowCount(), 1)

    def _build_steps(self, prog) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget
        self.title.setText(prog.title)
        bar = self.scroll.verticalScrollBar()
        pos = bar.value()
        page = QWidget()
        outer = QVBoxLayout(page)
        card = QFrame()
        card.setObjectName("card")
        cl = QVBoxLayout(card)
        for n, s in enumerate(prog.steps, 1):
            fr = QFrame()
            if n > 1:
                fr.setObjectName("step")
            row = QHBoxLayout(fr)
            num = QLabel(str(n))
            num.setObjectName("num")
            num.setAlignment(Qt.AlignCenter)
            row.addWidget(num, 0, Qt.AlignTop)
            body = QVBoxLayout()
            top = QHBoxLayout()
            tl = QLabel(s.title)
            tl.setStyleSheet("font-weight:bold;font-size:14px")
            top.addWidget(tl)
            top.addStretch(1)
            if s.state:
                top.addWidget(chip(s.state))
            body.addLayout(top)
            wl = QLabel(s.where)
            wl.setObjectName("muted")
            wl.setWordWrap(True)
            body.addWidget(wl)
            if s.items:
                g = QGridLayout()
                g.setColumnStretch(1, 1)
                for r, it in enumerate(s.items):
                    k = QLabel(it.label)
                    k.setObjectName("muted")
                    val = QLabel(it.value)
                    val.setObjectName("val")
                    val.setTextInteractionFlags(Qt.TextSelectableByMouse)
                    g.addWidget(k, r, 0)
                    g.addWidget(val, r, 1, Qt.AlignLeft)
                    if it.folder:
                        b1 = QPushButton("Выбрать…")
                        b1.clicked.connect(lambda _=False, kind=it.folder: self.pick_folder(kind))
                        b2 = QPushButton("Открыть")
                        b2.clicked.connect(lambda _=False, v=it.value: self.open_folder(v))
                        box = QHBoxLayout()
                        box.addWidget(b1)
                        box.addWidget(b2)
                        g.addLayout(box, r, 2)
                    elif it.copy:
                        b = QPushButton("Копировать")
                        b.setObjectName("flat")
                        b.clicked.connect(lambda _=False, v=it.value, btn=b: self.copy(v, btn))
                        g.addWidget(b, r, 2)
                body.addLayout(g)
            if s.action == "scripts":
                b = QPushButton("Положить скрипты в папку программы…")
                b.clicked.connect(self.put_scripts)
                body.addWidget(b, 0, Qt.AlignLeft)
            elif s.action == "portal":
                body.addWidget(self._portal_box())
            row.addLayout(body, 1)
            cl.addWidget(fr)
        outer.addWidget(card)
        outer.addStretch(1)
        self.scroll.setWidget(page)
        bar.setValue(pos)

    def _portal_box(self):
        from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QPushButton, QWidget
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 4, 0, 0)
        e = QLineEdit()
        e.setPlaceholderText("Вставьте ключ BFLA-…")
        e.setEchoMode(QLineEdit.Password)
        b = QPushButton("Сохранить ключ")

        def save():
            link = self.get_portal()
            k = e.text().strip()
            if link is None or not k:
                return
            loop = getattr(link, "loop", None)
            loop.call_soon_threadsafe(link.set_key, k) if loop else link.set_key(k)
            e.clear()
        b.clicked.connect(save)
        e.returnPressed.connect(save)
        h.addWidget(e, 1)
        h.addWidget(b)
        return w

    # ---------- действия ----------
    def copy(self, value: str, btn) -> None:
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QApplication
        QApplication.clipboard().setText(copy_text(value))
        btn.setText("Скопировано")
        QTimer.singleShot(1200, lambda: btn.setText("Копировать"))

    def open_folder(self, path: str) -> None:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        p = path.split(",")[0].strip()
        if p and Path(p).exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(p))

    def pick_folder(self, kind: str) -> None:
        from PySide6.QtWidgets import QFileDialog
        from .hub import lynx_folder, save_folder
        old = lynx_folder(self.home, kind)
        what = "FinishLynx и ReacTime" if kind == "track" else "VeriLynx"
        d = QFileDialog.getExistingDirectory(self.dlg, f"Входной каталог {what} (куда класть lynx.evt)",
                                             str(old or "C:\\"))
        if not d:
            return
        d = d.replace("/", "\\") if sys.platform == "win32" else d
        save_folder(self.home, kind, d)
        hub = self.get_hub()
        if hub is not None:
            loop = getattr(hub, "loop", None)
            fn = lambda: hub.startlists.set_folder(kind, old, d)
            loop.call_soon_threadsafe(fn) if loop else fn()
        log.info("стартовые: входной каталог %s — %s", what, d)
        self.refresh(force=True)

    def put_scripts(self) -> None:
        from PySide6.QtWidgets import QFileDialog, QMessageBox
        from ..winapp import exe_home
        src = exe_home()
        files = sorted(src.glob("limit_arena_*.lss"))
        if not files:
            QMessageBox.warning(self.dlg, "Скрипты", f"В папке Сборщика нет скриптов .lss ({src}).")
            return
        start = "C:\\Program Files (x86)\\Lynx" if Path("C:/Program Files (x86)/Lynx").is_dir() else "C:\\"
        d = QFileDialog.getExistingDirectory(self.dlg, "Папка программы Lynx (где FinishLynx.exe или FieldLynx.exe)", start)
        if not d:
            return
        done, err = [], []
        for f in files:
            try:
                shutil.copyfile(f, Path(d) / f.name)
                done.append(f.name)
            except OSError as e:
                err.append(f"{f.name}: {e}")
        if err:
            QMessageBox.warning(self.dlg, "Скрипты", "Не записались (нужны права администратора?):\n" + "\n".join(err))
        else:
            QMessageBox.information(self.dlg, "Скрипты", "Положил в " + d + ":\n" + "\n".join(done)
                                    + "\n\nПерезапустите программу Lynx, чтобы она увидела скрипты.")
        log.info("скрипты табло: %s -> %s", ", ".join(done), d)

    def memo(self) -> None:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        f = self.home / "logs" / "setup_memo.html"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(G.memo_html(self.programs(), self.version), encoding="utf-8")
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(f)))

    def show(self) -> None:
        self.dlg.show()
        self.dlg.raise_()
        self.dlg.activateWindow()
