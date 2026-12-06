"""Связка модели экрана с QML: одно окно = один QQuickView с Main.qml."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Property, QObject, QUrl, Signal
from PySide6.QtGui import QColor
from PySide6.QtQuick import QQuickView

HERE = Path(__file__).resolve().parent
QML_MAIN = HERE / "qml" / "Main.qml"
ASSETS = HERE / "assets"


class ScreenView(QObject):
    """То, что рисует экран прямо сейчас (результат ScreenModel.view())."""
    changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._data: dict = {"mode": "idle"}

    def get_data(self) -> dict:
        return self._data

    def set_data(self, value: dict) -> None:
        if value != self._data:
            self._data = value
            self.changed.emit()

    data = Property("QVariant", get_data, set_data, notify=changed)


def make_view(screen_view: ScreenView, layout: str = "standard",
              background: str = "#000000", transparent: bool = False, media_dir=None) -> QQuickView:
    v = QQuickView()
    v.setResizeMode(QQuickView.SizeRootObjectToView)
    ctx = v.rootContext()
    ctx.setContextProperty("screenView", screen_view)
    ctx.setContextProperty("screenLayout", layout)
    ctx.setContextProperty("screenBackground", "transparent" if transparent else background)
    ctx.setContextProperty("assetsUrl", QUrl.fromLocalFile(str(ASSETS)).toString())
    # картинки и видео с Контроллера (cache/ рядом с программой)
    ctx.setContextProperty("mediaUrl", QUrl.fromLocalFile(str(media_dir or ASSETS)).toString() + "/")
    # какие флаги есть картинками (остальные — плашка с подписью, без предупреждений QML)
    flags_dir = ASSETS / "flags"
    logo = next((p for p in (ASSETS / "logo.png", ASSETS / "logo.svg") if p.exists()), None)
    ctx.setContextProperty("logoUrl", QUrl.fromLocalFile(str(logo)).toString() if logo else "")
    ctx.setContextProperty("availableFlags", sorted(p.stem for p in flags_dir.glob("*.png")) if flags_dir.exists() else [])
    if transparent:
        v.setColor(QColor(0, 0, 0, 0))
    else:
        v.setColor(QColor(background))
    v.setSource(QUrl.fromLocalFile(str(QML_MAIN)))
    for e in v.errors():
        raise RuntimeError(f"QML: {e.toString()}")
    return v
