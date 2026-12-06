import QtQuick

// Победитель (макет Т13): «ПОБЕДИТЕЛЬ» золотом · вид, флаг + «ФАМИЛИЯ И.», результат золотом крупно.
Item {
    id: w
    property var view
    property var theme
    readonly property real u: theme.u
    readonly property string who: ((view.surname || "") + (view.initial ? " " + view.initial : ""))

    FitText {
        id: head
        x: 10 * u; y: 4 * u
        maxWidth: 316 * u; size: 24 * u; center: true
        family: theme.font
        text: "ПОБЕДИТЕЛЬ · " + (view.eventName || "").toUpperCase()
        richPrefix: "<font color='" + theme.gold + "'>ПОБЕДИТЕЛЬ</font>"
        color: theme.text
    }
    Row {
        id: whoRow
        anchors.horizontalCenter: parent.horizontalCenter
        y: 38 * u
        height: 46 * u
        spacing: 10 * u
        FlagBox { theme: w.theme; key: view.flag || ""; label: view.flagLabel || ""; h: 32 * u
                  anchors.verticalCenter: parent.verticalCenter }
        FitText {
            anchors.verticalCenter: parent.verticalCenter
            text: w.who; family: theme.font; size: 42 * u
            maxWidth: 316 * u - 58 * u; fitWidth: true
        }
    }
    Text {
        id: res
        anchors.horizontalCenter: parent.horizontalCenter
        y: 82 * u + (84 * u - height) / 2
        text: view.result || ""
        color: theme.gold
        font.family: theme.font
        font.pixelSize: 88 * u
    }

    Component.onCompleted: anim.restart()
    SequentialAnimation {
        id: anim
        ParallelAnimation {
            NumberAnimation { target: head; property: "opacity"; from: 0; to: 1; duration: 400 }
            NumberAnimation { target: whoRow; property: "opacity"; from: 0; to: 1; duration: 500 }
        }
        ParallelAnimation {
            NumberAnimation { target: res; property: "opacity"; from: 0; to: 1; duration: 200 }
            NumberAnimation { target: res; property: "scale"; from: 0.6; to: 1.1; duration: 300; easing.type: Easing.OutCubic }
        }
        NumberAnimation { target: res; property: "scale"; to: 1.0; duration: 200 }
    }
}
