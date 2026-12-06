import QtQuick

// Текст, который всегда влезает. Высота букв всегда одна и та же: сначала сужаем
// интервал между буквами, потом сжимаем сами буквы по ширине. Никогда не обрезаем.
Item {
    id: ft
    property string text
    property real size: 24
    property real maxWidth: 100
    property color color: "#FFFFFF"
    property string family: ""
    property bool center: false
    property bool fitWidth: false
    property string tailColor: ""           // остаток после richPrefix другим цветом (инициал серым)
    property string richPrefix: ""          // начало строки другим цветом (StyledText), длина та же          // ширина = ширина текста (для центрирования рядом с флагом)
    width: fitWidth ? Math.min(maxWidth, (natural - squeeze) * kx) : maxWidth
    height: size * 1.25

    TextMetrics { id: tm; font.family: ft.family; font.pixelSize: ft.size; text: ft.text }
    readonly property real natural: tm.advanceWidth
    readonly property real fs: size
    // не влезает — интервал между буквами меньше (до −4 % кегля), остальное — сжатие по ширине
    readonly property real ls: natural > maxWidth ? -Math.min(size * 0.04, (natural - maxWidth) / Math.max(1, text.length)) : 0
    readonly property real squeeze: -ls * text.length
    readonly property real kx: natural > 0 ? Math.min(1, maxWidth / Math.max(1, natural - squeeze)) : 1

    Text {
        id: t
        readonly property string rest: ft.text.substring(ft.richPrefix.replace(/<[^>]*>/g, "").length)
        text: ft.richPrefix ? ft.richPrefix + (ft.tailColor && rest ? "<font color='" + ft.tailColor + "'>" + rest + "</font>" : rest) : ft.text
        textFormat: ft.richPrefix ? Text.StyledText : Text.PlainText
        color: ft.color
        font.family: ft.family
        font.pixelSize: ft.fs
        font.letterSpacing: ft.ls
        anchors.verticalCenter: parent.verticalCenter
        x: ft.center ? (ft.width - width * ft.kx) / 2 : 0
        transform: Scale { xScale: ft.kx }
    }
}
