import QtQuick

// Текст с Контроллера: крупно по центру, переносится по словам и подгоняется под табло.
Item {
    property var view
    property var theme
    readonly property real u: theme.u
    Text {
        anchors.fill: parent
        anchors.margins: 10 * u
        text: (view.text || "").toUpperCase()
        color: theme.text
        font.family: theme.font
        font.pixelSize: 64 * u
        minimumPixelSize: 14 * u
        fontSizeMode: Text.Fit
        wrapMode: Text.WordWrap
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
    }
}
