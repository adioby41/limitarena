import QtQuick

// Между событиями: логотип LIMIT крупно (файл из брендбука assets/logo.png или logo.svg;
// если файла нет — крупная надпись) и время суток, если FinishLynx его шлёт.
Item {
    id: idle
    property var view
    property var theme
    property bool compact: true
    readonly property real u: theme.u
    readonly property bool hasLogo: typeof logoUrl !== "undefined" && logoUrl !== ""
    readonly property bool showTime: !!(view && view.timeOfDay) || !!(view && view.controlled === false && view.ip)

    Image {
        visible: idle.hasLogo
        source: idle.hasLogo ? logoUrl : ""
        anchors.horizontalCenter: parent.horizontalCenter
        y: (idle.showTime ? 10 : 18) * u
        width: 290 * u; height: (idle.showTime ? 112 : 132) * u
        fillMode: Image.PreserveAspectFit
        smooth: true; mipmap: true
        sourceSize.width: 290 * u * 2
    }
    Text {
        visible: !idle.hasLogo
        anchors.horizontalCenter: parent.horizontalCenter
        y: (idle.showTime ? 4 : 14) * u
        textFormat: Text.StyledText
        text: "LIMIT<font color='" + theme.accent + "'>.</font>"
        color: theme.text; font.family: theme.font
        font.pixelSize: (idle.showTime ? 96 : 128) * u
    }
    Text {
        visible: !!(view && view.timeOfDay) && !(view.controlled === false && view.ip)
        anchors.horizontalCenter: parent.horizontalCenter
        y: 128 * u
        text: view.timeOfDay || ""
        color: theme.text2; font.family: theme.font; font.pixelSize: 30 * u
    }
    Text {                         // экран ещё не в Контроллере — его адрес, чтобы добавить вручную
        visible: !!(view && view.controlled === false && view.ip)
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: parent.bottom; anchors.bottomMargin: 2 * u
        text: view.ip || ""
        color: theme.accent; font.family: theme.font; font.pixelSize: 28 * u
    }
}
