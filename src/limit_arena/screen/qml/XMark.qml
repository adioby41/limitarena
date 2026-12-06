import QtQuick

// Неудача / заступ — красный крест.
Item {
    id: xm
    property real size: 18
    property color color: "#FF6A55"
    property real stroke: Math.max(2, size / 6)
    width: size; height: size
    Repeater {
        model: [45, -45]
        Rectangle {
            width: xm.size * 1.22; height: xm.stroke; radius: xm.stroke / 2
            anchors.centerIn: parent
            rotation: modelData
            color: xm.color
            antialiasing: true
        }
    }
}
