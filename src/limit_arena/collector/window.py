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
_portal: list = []                                 # PortalLink текущего Сборщика (отправка на портал БФЛА)


_images: list = []                                 # ImageSender — снимки Lynx на портал
_hub: list = []                                    # Hub — все программы этого компьютера (мастер настройки)


def set_hub(hub) -> None:
    _hub.clear()
    if hub is not None:
        _hub.append(hub)


def set_images(sender) -> None:
    _images.clear()
    if sender is not None:
        _images.append(sender)


def set_portal(link) -> None:
    _portal.clear()
    if link is not None:
        _portal.append(link)


def set_status(text: str, locked: bool | None = None) -> None:
    STATUS["text"] = text
    if locked is not None:
        STATUS["locked"] = locked


def set_key_sink(fn: Callable[[str], str] | None) -> None:
    _key_sink.clear()
    if fn:
        _key_sink.append(fn)


def run_in_window(work: Callable[[], None], version: str, title: str = "LIMIT Сборщик", key: str = "") -> None:
    """key — один экземпляр на ключ: повторный запуск с тем же ключом показывает окно уже запущенного
    и выходит (иначе второй процесс работал бы в фоне без окна)."""
    from PySide6.QtCore import QFileInfo, QObject, Qt, QTimer, Signal
    from PySide6.QtGui import QFont
    from PySide6.QtWidgets import (QApplication, QFileIconProvider, QHBoxLayout, QLabel, QLineEdit,
                                   QMessageBox, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget)

    from ..winapp import set_app_id
    set_app_id("Portal" if "Портал" in title else "Collector")
    app = QApplication.instance() or QApplication(sys.argv[:1])
    from PySide6.QtNetwork import QLocalServer, QLocalSocket
    import hashlib
    import getpass
    sock_name = "limit-" + hashlib.sha1(f"{title}|{key}|{getpass.getuser()}".encode()).hexdigest()[:16]
    if key:
        probe = QLocalSocket()
        probe.connectToServer(sock_name)
        if probe.waitForConnected(500):              # уже запущен — показать его окно и выйти
            probe.write(b"show\n")
            probe.flush()
            probe.waitForBytesWritten(500)
            probe.disconnectFromServer()
            return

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
    w.setWindowTitle(f"{title} · v{version}")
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
    hint = QLabel("Окно можно свернуть. Пока программа открыта, данные идут дальше.")
    hint.setStyleSheet("color:#8C9196")
    lay.addWidget(hint)
    log = QPlainTextEdit()
    log.setReadOnly(True)
    log.setMaximumBlockCount(500)
    lay.addWidget(log, 1)
    pipe.line.connect(log.appendPlainText, Qt.QueuedConnection)

    # ---- портал БФЛА ----
    pbox = QWidget()
    pl = QVBoxLayout(pbox)
    pl.setContentsMargins(0, 4, 0, 4)
    pstat = QLabel()
    pstat.setWordWrap(True)
    pl.addWidget(pstat)
    pch = QLabel()
    pch.setStyleSheet("color:#8C9196")
    pch.setWordWrap(True)
    pl.addWidget(pch)
    pimg = QLabel()
    pimg.setWordWrap(True)
    irow = QHBoxLayout()
    irow.addWidget(pimg, 1)
    ipick = QPushButton("Папка снимков…")
    iopen = QPushButton("Открыть")
    irow.addWidget(ipick)
    irow.addWidget(iopen)
    pl.addLayout(irow)

    def pick_images():
        if not _images:
            return
        from PySide6.QtWidgets import QFileDialog
        d = QFileDialog.getExistingDirectory(w, "Куда Lynx сохраняет снимки (его «Выходной каталог»)",
                                             str(_images[0].folder))
        if d:
            _images[0].set_folder(d.replace("/", "\\") if sys.platform == "win32" else d)
    ipick.clicked.connect(pick_images)

    def open_images():
        if _images:
            from PySide6.QtGui import QDesktopServices
            from PySide6.QtCore import QUrl
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(_images[0].folder)))
    iopen.clicked.connect(open_images)
    prow = QHBoxLayout()
    pkey = QLineEdit()
    pkey.setPlaceholderText("Ключ портала BFLA-… (из настроек соревнования на портале)")
    pkey.setEchoMode(QLineEdit.Password)
    psave = QPushButton("Сохранить ключ")
    pcheck = QPushButton("Проверить связь")
    prow.addWidget(pkey, 1)
    prow.addWidget(psave)
    prow.addWidget(pcheck)
    pconf = QPushButton("Подтвердить ключ")
    pconf.setObjectName("key")
    prow.addWidget(pconf)

    def confirm_portal():
        if _portal:
            link = _portal[0]
            link.loop.call_soon_threadsafe(link.confirm) if getattr(link, "loop", None) else link.confirm()
    pconf.clicked.connect(confirm_portal)
    pl.addLayout(prow)
    lay.addWidget(pbox)
    answer = {"text": ""}

    def save_portal_key():
        if _portal and pkey.text().strip():
            link = _portal[0]
            k = pkey.text().strip()
            fn = lambda: link.set_key(k, confirmed=True)        # ключ ввели руками — он и подтверждён
            link.loop.call_soon_threadsafe(fn) if getattr(link, "loop", None) else fn()
            pkey.clear()
    psave.clicked.connect(save_portal_key)
    pkey.returnPressed.connect(save_portal_key)

    def check_portal():
        if not _portal:
            return
        answer["text"] = "проверяю…"
        _portal[0].call(_portal[0].check, lambda r: answer.__setitem__("text", r))
    pcheck.clicked.connect(check_portal)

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
    setup_btn = QPushButton("Что настроить…")
    setup_btn.setObjectName("key")
    holder: dict = {}

    def open_setup():
        from .setup_window import SetupDialog
        from ..winapp import exe_home
        if "dlg" not in holder:
            holder["dlg"] = SetupDialog(w, exe_home(), lambda: _hub[0] if _hub else None,
                                        lambda: _portal[0] if _portal else None, version)
        holder["dlg"].show()
    setup_btn.clicked.connect(open_setup)
    row.addWidget(setup_btn)
    row.addStretch(1)
    mini = QPushButton("Свернуть")
    mini.clicked.connect(w.showMinimized)
    quit_ = QPushButton("Закрыть")
    row.addWidget(mini)
    row.addWidget(quit_)
    lay.addLayout(row)

    def ask_close() -> bool:
        return QMessageBox.question(w, title, f"Закрыть {title}?\nДанные перестанут уходить дальше.",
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

    from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
    from PySide6.QtWidgets import QMenu, QSystemTrayIcon
    tray = None
    icons = {}

    def dot(color: str) -> QIcon:
        if color not in icons:
            pm = QPixmap(64, 64)
            pm.fill(Qt.transparent)
            p = QPainter(pm)
            p.setRenderHint(QPainter.Antialiasing)
            p.setBrush(QColor(color))
            p.setPen(Qt.NoPen)
            p.drawEllipse(6, 6, 52, 52)
            p.end()
            icons[color] = QIcon(pm)
        return icons[color]
    if QSystemTrayIcon.isSystemTrayAvailable():
        tray = QSystemTrayIcon(w.windowIcon() if not w.windowIcon().isNull() else dot("#8C9196"), w)
        tm = QMenu()
        tm.addAction("Показать окно", lambda: (w.showNormal(), w.raise_(), w.activateWindow()))
        tm.addAction("Закрыть", lambda: ask_close() and really_quit())
        tray.setContextMenu(tm)
        tray.activated.connect(lambda r: (w.showNormal(), w.raise_(), w.activateWindow())
                               if r in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick) else None)
        tray.show()
        w._tray_menu = tm
    COLORS = {"green": "#3CCB5A", "yellow": "#F2C230", "red": "#E5484D", "grey": "#8C9196"}

    def tick():
        status.setText(STATUS["text"])
        keyrow.setVisible(bool(STATUS["locked"]))
        pbox.setVisible(bool(_portal))
        if _portal:
            st = _portal[0].status()
            col = COLORS.get(st["level"], "#8C9196")
            pstat.setText(f"<b>Портал:</b> <span style='color:{col}'>{st['text']}</span>"
                          + (f" · {st['competition']}" if st["competition"] else "")
                          + (f" · ключ {st['key']}" if st["key"] else "")
                          + (" · <span style='color:#E5484D'>очередь больше 200 МБ, старое табло выброшено</span>" if st["overflow"] else "")
                          + (f"<br>{answer['text']}" if answer["text"] else ""))
            import datetime as _dt
            parts = []
            for k, v in st["channels"].items():
                t = _dt.datetime.fromtimestamp(v["last_ack"]).strftime("%H:%M:%S") if v["last_ack"] else "—"
                parts.append(f"{k}: отправлено {v['sent']}, принято {v['acked']} ({t})")
            pch.setText("   ".join(parts) or "Каналов для портала нет (для FieldLynx нужен номер сектора)")
            pconf.setVisible(st["state"] == "wait")
            pimg.setVisible(bool(_images))
            ipick.setVisible(bool(_images))
            iopen.setVisible(bool(_images))
            if _images:
                s = _images[0].cached
                ic = COLORS.get(s["level"], "#8C9196")
                pimg.setText(f"<b>Снимки:</b> <span style='color:{ic}'>отправлено {s['sent']}"
                             + (f", не нужно {s['skipped']}" if s["skipped"] else "")
                             + (f", ждёт {s['waiting']}" if s["waiting"] else "")
                             + (f", не принято {s['rejected']}" if s["rejected"] else "")
                             + (", портал не принял ключ — нужен новый" if s.get("bad_key") else "") + "</span>"
                             + f" · папка {_images[0].folder}" + (f" · последний {s['last']}" if s["last"] else ""))
            if tray is not None:
                tray.setIcon(dot(col))
                tray.setToolTip(f"{title} · портал: {st['text']}")
    t = QTimer(w)
    t.timeout.connect(tick)
    t.start(500)
    tick()

    def runner():
        # на соревнованиях Сборщик не должен останавливаться: после сбоя — сам запускается заново
        import time as _t
        while True:
            try:
                work()
                set_status("Сборщик остановлен.")
                return
            except SystemExit as e:
                set_status(f"Сборщик остановлен (код {e.code}). Подробности — в журнале выше.")
                return
            except Exception:
                logging.getLogger("collector").exception("Сборщик упал — запускаю заново через 3 с")
                set_status("Был сбой — Сборщик перезапущен сам. Подробности — в журнале выше.")
                _t.sleep(3)

    def bring_up():
        """Окно — на видимый экран (монитор отключили / окно ушло за край) и наверх."""
        from PySide6.QtGui import QGuiApplication
        geo = w.frameGeometry()
        if not any(sc.availableGeometry().intersects(geo) for sc in QGuiApplication.screens()):
            ag = QGuiApplication.primaryScreen().availableGeometry()
            w.move(ag.x() + (ag.width() - w.width()) // 2, ag.y() + (ag.height() - w.height()) // 2)
        w.showNormal()
        w.raise_()
        w.activateWindow()

    server = None
    if key:
        QLocalServer.removeServer(sock_name)             # хвост от упавшего процесса
        server = QLocalServer(w)
        if server.listen(sock_name):
            def on_conn():
                c = server.nextPendingConnection()
                if c is not None:
                    c.disconnected.connect(c.deleteLater)
                    bring_up()
            server.newConnection.connect(on_conn)

    threading.Thread(target=runner, daemon=True).start()
    w.show()
    bring_up()
    from ..winapp import exe_icon
    exe_icon(w.windowHandle())
    app.exec()
