import QtQuick

// Флаг страны / области: картинка assets/flags/<ключ>.png; нет картинки — серая плашка с подписью.
Item {
    id: fb
    property var theme
    property string key: ""
    property string label: ""
    property real h: 30
    visible: key !== "" || label !== ""
    width: visible ? h * 1.5 : 0
    height: h
    Image {
        id: img
        anchors.fill: parent
        source: (fb.key && typeof availableFlags !== "undefined" && availableFlags.indexOf(fb.key) >= 0)
                ? fb.theme.flags + fb.key + ".png" : ""
        fillMode: Image.PreserveAspectCrop
        smooth: true
        visible: status === Image.Ready
    }
    Rectangle {
        anchors.fill: parent
        visible: img.status !== Image.Ready
        color: "#2A2A2A"
        Text {
            anchors.centerIn: parent
            text: fb.label || fb.key
            color: "#CFCFCF"
            font.family: fb.theme.font
            font.pixelSize: fb.h * 0.42
        }
    }
}
