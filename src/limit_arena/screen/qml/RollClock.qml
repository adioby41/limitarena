import QtQuick

// Бегущее время «барабаном»: «52.3», «1:05.4». Последняя цифра (десятые) — лаймовая.
// stopped: время встало — всё число вспыхивает и становится лаймовым.
Item {
    id: c
    property var theme
    property string text: ""
    property bool stopped: false
    property real fontPx: 118
    property real maxWidth: 0                // >0 — длинное время («1:14:38.8») уменьшается, чтобы влезть
    // ширина как у Row: каждая цифра в ячейке ширины «0» (+2), разделители своей ширины
    TextMetrics { id: whole; font.family: c.theme.font; font.pixelSize: c.fontPx; text: (c.text || "").replace(/[0-9]/g, "0") }
    readonly property real natural: (whole.advanceWidth + (c.text || "").replace(/[^0-9]/g, "").length * 2) * 1.04
    readonly property real fs: (maxWidth > 0 && natural > maxWidth) ? fontPx * maxWidth / natural : fontPx
    readonly property real cellH: fs * 1.05
    implicitWidth: row.width; implicitHeight: cellH
    TextMetrics { id: zero; font.family: c.theme.font; font.pixelSize: c.fs; text: "0" }
    readonly property var chars: (c.text || "").split("")
    // Колонки считаются с правого края: десятые, точка, секунды, десятки, «:», минуты…
    // Так при «9.9» → «10.0» существующие цифры остаются в своих колонках (и крутятся),
    // а новая колонка просто добавляется слева.
    Row {
        id: row
        anchors.centerIn: parent
        layoutDirection: Qt.RightToLeft
        Repeater {
            model: c.chars.length
            Item {
                readonly property string ch: c.chars[c.chars.length - 1 - index] || ""
                readonly property bool isDigit: ch >= "0" && ch <= "9"
                readonly property bool last: index === 0
                width: isDigit ? zero.advanceWidth + 2 : sep.implicitWidth
                height: c.cellH
                RollDigit {
                    visible: parent.isDigit
                    digit: parent.isDigit ? parseInt(parent.ch) : 0
                    cellW: parent.width; cellH: c.cellH; fontPx: c.fs; family: c.theme.font
                    color: (parent.last || c.stopped) ? c.theme.accent : c.theme.text
                    continuous: parent.last && !c.stopped
                    duration: parent.last ? 95 : 450
                }
                Text { id: sep; visible: !parent.isDigit; anchors.verticalCenter: parent.verticalCenter
                       text: parent.ch; color: c.stopped ? c.theme.accent : c.theme.text
                       font.family: c.theme.font; font.pixelSize: c.fs }
            }
        }
    }
    onStoppedChanged: if (stopped) flash.restart()
    SequentialAnimation {
        id: flash
        NumberAnimation { target: c; property: "scale"; to: 1.08; duration: 160; easing.type: Easing.OutCubic }
        NumberAnimation { target: c; property: "scale"; to: 1.0; duration: 260; easing.type: Easing.InOutQuad }
    }
}
