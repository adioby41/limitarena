"""Окно Контроллера: экраны в сети, живой предпросмотр каждого и кнопки команд."""
from __future__ import annotations

import logging
import os
from pathlib import Path

from PySide6.QtCore import Property, QObject, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QColor
from PySide6.QtQuick import QQuickView

from .core import ControlCore

log = logging.getLogger("control")
HERE = Path(__file__).resolve().parent
SCREEN_ASSETS = HERE.parent / "screen" / "assets"


class ControlBridge(QObject):
    changed = Signal()

    def __init__(self, core: ControlCore) -> None:
        super().__init__()
        self.core = core
        self._screens: list = []
        self._collectors: list = []
        self._seen = (-1, None)
        self.timer = QTimer(interval=250, timeout=self._poll)
        self.timer.start()

    def _poll(self) -> None:
        cols = self.core.collectors()
        key = (self.core.version, [c["url"] for c in cols], len(self.core.screens))
        if key == self._seen:
            return
        self._seen = key
        self._screens = [self._export(s) for s in self.core.snapshot()]
        self._collectors = cols
        self.changed.emit()

    @staticmethod
    def _export(s: dict) -> dict:
        return {"addr": s.get("addr", ""), "name": s.get("name") or s.get("addr", ""),
                "online": bool(s.get("online")), "collector": s.get("collector", ""),
                "connected": bool(s.get("connected")), "node": s.get("node", ""),
                "kind": s.get("kind", ""), "mode": s.get("mode", ""),
                "override": s.get("override", ""), "view": s.get("view") or {"mode": "idle"}}

    def get_screens(self):
        return self._screens

    def get_collectors(self):
        return self._collectors

    screens = Property("QVariant", get_screens, notify=changed)
    collectors = Property("QVariant", get_collectors, notify=changed)

    @Slot(str, str, str)
    def show(self, addr: str, widget: str, text: str) -> None:
        self.core.show(addr, widget, text)

    @Slot(str, str)
    def showAll(self, widget: str, text: str) -> None:
        self.core.show_all(widget, text)

    @Slot(str, str)
    def setCollector(self, addr: str, url: str) -> None:
        self.core.set_collector(addr, url)

    @Slot(str, str)
    def rename(self, addr: str, name: str) -> None:
        self.core.rename(addr, name)

    @Slot(str, result=bool)
    def addScreen(self, text: str) -> bool:
        return self.core.add_manual(text) is not None


def make_window(bridge: ControlBridge) -> QQuickView:
    v = QQuickView()
    v.setResizeMode(QQuickView.SizeRootObjectToView)
    ctx = v.rootContext()
    ctx.setContextProperty("control", bridge)
    # предпросмотр рисуется тем же QML, что и сам экран
    ctx.setContextProperty("assetsUrl", QUrl.fromLocalFile(str(SCREEN_ASSETS)).toString())
    flags_dir = SCREEN_ASSETS / "flags"
    ctx.setContextProperty("availableFlags", sorted(p.stem for p in flags_dir.glob("*.png")) if flags_dir.exists() else [])
    logo = SCREEN_ASSETS / "logo.png"
    ctx.setContextProperty("logoUrl", QUrl.fromLocalFile(str(logo)).toString() if logo.exists() else "")
    v.setColor(QColor("#0E0F10"))
    v.setTitle("LIMIT Арена — Контроллер")
    v.setSource(QUrl.fromLocalFile(str(HERE / "qml" / "Control.qml")))
    for e in v.errors():
        raise RuntimeError(f"QML: {e.toString()}")
    v.resize(1440, 900)
    return v
