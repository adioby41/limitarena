import QtQuick

// Топ-3 — пьедестал (макет Т14): 2 слева, 1 в центре, 3 справа; без флагов.
// Тумбы вырастают 3 → 2 → 1, затем фамилии и результаты.
Item {
    id: w
    property var view
    property var theme
    readonly property real u: theme.u
    readonly property var rows: view.rows || []
    readonly property var colors: ({ "1": "#F2C230", "2": "#D3D8DF", "3": "#D98A45" })
    readonly property var heights: ({ "1": 52, "2": 38, "3": 26 })
    // по порядку в списке (а не по номеру места): при дележе мест две «1» не встают в одну колонку
    readonly property var slotX: [1, 0, 2]          // 1-й в центре, 2-й слева, 3-й справа
    readonly property var delays: [700, 350, 0]

    FitText {
        x: 10 * u; y: 2 * u
        text: (view.eventName || "").toUpperCase(); family: theme.font; size: 24 * u; maxWidth: 316 * u
    }
    Repeater {
        model: w.rows
        Item {
            id: col
            readonly property string pl: String(modelData.place)
            readonly property real hh: [52, 38, 26][Math.min(index, 2)] * u
            x: (10 + w.slotX[Math.min(index, 2)] * 108) * u
            width: 100 * u; height: 168 * u
            FitText {
                id: nm
                anchors.horizontalCenter: parent.horizontalCenter
                anchors.bottom: rs.top; anchors.bottomMargin: -2 * u
                text: modelData.surname || ""; family: w.theme.font; size: 24 * u
                maxWidth: 100 * u; fitWidth: true; opacity: 0
            }
            Text {
                id: rs
                anchors.horizontalCenter: parent.horizontalCenter
                anchors.bottom: block.top; anchors.bottomMargin: -4 * u
                text: modelData.result || ""; color: w.theme.accent
                font.family: w.theme.font; font.pixelSize: 28 * u; opacity: 0
            }
            Rectangle {
                id: block
                y: 168 * u - col.hh; width: parent.width; height: col.hh
                color: w.colors[col.pl] || w.theme.grey
                transform: Scale { id: grow; origin.y: block.height; yScale: 0 }
                Text { anchors.centerIn: parent; text: col.pl; color: "#000000"
                       font.family: w.theme.font; font.pixelSize: block.height * 0.8 }
            }
            SequentialAnimation {
                running: true
                PauseAnimation { duration: w.delays[Math.min(index, 2)] }
                NumberAnimation { target: grow; property: "yScale"; from: 0; to: 1.06; duration: 380; easing.type: Easing.OutCubic }
                NumberAnimation { target: grow; property: "yScale"; to: 1; duration: 120 }
                ParallelAnimation {
                    NumberAnimation { target: nm; property: "opacity"; to: 1; duration: 300 }
                    NumberAnimation { target: rs; property: "opacity"; to: 1; duration: 300 }
                }
            }
        }
    }
}
