import QtQuick

// Текст, который всегда влезает: сначала уменьшаем кегль (до 75%),
// потом сжимаем буквы по ширине. Никогда не обрезаем.
Item {
    id: ft
    property string text
    property real size: 24
    property real maxWidth: 100
    property color color: "#FFFFFF"
    property string family: ""
    property bool center: false
    property bool fitWidth: false
    property string richPrefix: ""          // начало строки другим цветом (StyledText), длина та же          // ширина = ширина текста (для центрирования рядом с флагом)
    width: fitWidth ? Math.min(maxWidth, natural * fs / Math.max(1, size) * kx) : maxWidth
    height: size * 1.25

    TextMetrics { id: tm; font.family: ft.family; font.pixelSize: ft.size; text: ft.text }
    readonly property real natural: tm.advanceWidth
    readonly property real fs: (natural > maxWidth && natural > 0) ? Math.max(size * 0.75, size * maxWidth / natural) : size
    readonly property real kx: natural > 0 ? Math.min(1, maxWidth / (natural * fs / size)) : 1

    Text {
        id: t
        text: ft.richPrefix ? ft.richPrefix + ft.text.substring(ft.richPrefix.replace(/<[^>]*>/g, "").length) : ft.text
        textFormat: ft.richPrefix ? Text.StyledText : Text.PlainText
        color: ft.color
        font.family: ft.family
        font.pixelSize: ft.fs
        anchors.verticalCenter: parent.verticalCenter
        x: ft.center ? (ft.width - width * ft.kx) / 2 : 0
        transform: Scale { xScale: ft.kx }
    }
}
