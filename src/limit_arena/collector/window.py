"""Окно Сборщика: что происходит, журнал, ввод ключа, закрытие.
Сама работа Сборщика (asyncio) идёт в отдельном потоке, окно — в главном."""
from __future__ import annotations

import logging
import os
import sys
import threading
from typing import Callable

STATUS = {"text": "Запуск…", "locked": False}
_key_sink: list[Callable[[str], str]] = []        # функция «применить ключ» -> "" или текст ошибки


def set_status(text: str, locked: bool | None = None) -> None:
    STATUS["text"] = text
    if locked is not None:
        STATUS["locked"] = locked


def set_key_sink(fn: Callable[[str], str] | None) -> None:
    _key_sink.clear()
    if fn:
        _key_sink.append(fn)


def run_in_window(work: Callable[[], None], version: str) -> None:
    from PySide6.QtCore import QFileInfo, QObject, Qt, QTimer, Signal
    from PySide6.QtGui import QFont
    from PySide6.QtWidgets import (QApplication, QFileIconProvider, QHBoxLayout, QLabel, QLineEdit,
                                   QMessageBox, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget)

    from ..winapp import set_app_id
    set_app_id("Collector")
    app = QApplication.instance() or QApplication(sys.argv[:1])

    class Pipe(QObject):
        line = Signal(str)

    pipe = Pipe()

    class ToWindow(logging.Handler):
        def emit(self, record):
            try:
                pipe.line.emit(self.format(record))
            except Exception:
                pass

    h = ToWindow()
    h.setFormatter(logging.Formatter("%(asctime)s  %(message)s", "%H:%M:%S"))
    logging.getLogger().addHandler(h)

    w = QWidget()
    w.setWindowTitle(f"LIMIT Сборщик · v{version}")
    if getattr(sys, "frozen", False):
        w.setWindowIcon(QFileIconProvider().icon(QFileInfo(sys.executable)))
    w.resize(620, 400)
    w.setStyleSheet("QWidget{background:#1B1D1F;color:#EDEAE0;font-size:13px}"
                    "QPlainTextEdit,QLineEdit{background:#24282C;border:1px solid #33383D;border-radius:8px;padding:6px}"
                    "QPushButton{background:#2C3034;border:1px solid #3A4045;border-radius:16px;padding:7px 16px}"
                    "QPushButton#key{background:#C8F032;color:#111;border:none}")
    lay = QVBoxLayout(w)
    status = QLabel()
    f = QFont()
    f.setPointSize(13)
    f.setBold(True)
    status.setFont(f)
    status.setWordWrap(True)
    lay.addWidget(status)
    hint = QLabel("Окно можно свернуть. Пока оно открыто, Сборщик работает.")
    hint.setStyleSheet("color:#8C9196")
    lay.addWidget(hint)
    log = QPlainTextEdit()
    log.setReadOnly(True)
    log.setMaximumBlockCount(500)
    lay.addWidget(log, 1)
    pipe.line.connect(log.appendPlainText, Qt.QueuedConnection)

    keyrow = QWidget()
    kl = QHBoxLayout(keyrow)
    kl.setContentsMargins(0, 0, 0, 0)
    key = QLineEdit()
    key.setPlaceholderText("Ключ (или включите Контроллер с ключом — он передаст сам)")
    kb = QPushButton("Применить ключ")
    kb.setObjectName("key")
    kl.addWidget(key, 1)
    kl.addWidget(kb)
    lay.addWidget(keyrow)

    def apply_key():
        if not _key_sink:
            return
        err = _key_sink[0](key.text().strip())
        if err:
            QMessageBox.warning(w, "Ключ", f"Не подошёл: {err}")
        else:
            key.clear()
    kb.clicked.connect(apply_key)
    key.returnPressed.connect(apply_key)

    row = QHBoxLayout()
    row.addStretch(1)
    mini = QPushButton("Свернуть")
    mini.clicked.connect(w.showMinimized)
    quit_ = QPushButton("Закрыть Сборщик")
    row.addWidget(mini)
    row.addWidget(quit_)
    lay.addLayout(row)

    def ask_close() -> bool:
        return QMessageBox.question(w, "LIMIT Сборщик", "Закрыть Сборщик?\nЭкраны перестанут получать результаты.",
                                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes

    def really_quit():
        logging.getLogger("collector").info("Сборщик закрыт из окна")
        logging.shutdown()
        os._exit(0)

    quit_.clicked.connect(lambda: ask_close() and really_quit())

    def close_event(ev):
        if ask_close():
            really_quit()
        ev.ignore()
    w.closeEvent = close_event

    def tick():
        status.setText(STATUS["text"])
        keyrow.setVisible(bool(STATUS["locked"]))
    t = QTimer(w)
    t.timeout.connect(tick)
    t.start(500)
    tick()

    def runner():
        try:
            work()
            set_status("Сборщик остановлен.")
        except SystemExit as e:
            set_status(f"Сборщик остановлен (код {e.code}). Подробности — в журнале выше.")
        except Exception:
            logging.getLogger("collector").exception("Сборщик упал")
            set_status("Ошибка — см. журнал выше. Закройте окно и запустите снова.")

    threading.Thread(target=runner, daemon=True).start()
    w.show()
    app.exec()
