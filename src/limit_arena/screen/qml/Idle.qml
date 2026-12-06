import QtQuick

// Между событиями: знак LIMIT. и время суток (если FinishLynx его шлёт).
Item {
    property var view
    property var theme
    property bool compact: false
    Column {
        anchors.centerIn: parent
        spacing: compact ? 4 : 24
        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            textFormat: Text.StyledText
            text: "LIMIT<font color='" + theme.accent + "'>.</font>"
            color: theme.text; font.family: theme.display; font.weight: Font.Bold
            font.pixelSize: compact ? 54 : 220
        }
        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            visible: !!view.timeOfDay
            text: view.timeOfDay || ""
            color: theme.text2; font.family: theme.mono; font.pixelSize: compact ? 24 : 72
        }
        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            visible: view.connected === false
            text: "нет связи со Сборщиком"
            color: theme.text2; font.family: theme.body; font.pixelSize: compact ? 14 : 36
        }
    }
}
