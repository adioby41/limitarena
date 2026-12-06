import QtQuick

// Список, который плавно прокручивается по одной строке и по кругу (стартовый, результаты).
// Строк меньше или столько же, сколько видно, — стоит на месте.
Item {
    id: sl
    property var theme
    property var rows: []
    property int visibleRows: 3
    property bool lane: false
    readonly property real u: theme.u
    readonly property real step: 44 * u
    readonly property bool scrolling: rows.length > visibleRows
    clip: true
    height: visibleRows * step
    property int pos: 0
    onRowsChanged: { pos = 0; col.y = 0; ticker.restart() }

    Column {
        id: col
        Repeater {
            model: sl.scrolling ? sl.rows.concat(sl.rows.slice(0, sl.visibleRows)) : sl.rows
            Item {
                width: sl.width; height: sl.step
                AthleteRow {
                    anchors.verticalCenter: parent.verticalCenter
                    width: parent.width
                    theme: sl.theme
                    lane: sl.lane
                    keepBadge: true
                    place: sl.lane ? String(modelData.lane || "") : (modelData.statusEn ? "" : String(modelData.place || ""))
                    surname: modelData.surname || (modelData.name || "").toUpperCase()
                    flag: modelData.flag || ""
                    flagLabel: modelData.flagLabel || ""
                    fs: 30; box: 34
                    rightText: sl.lane ? "" : (modelData.statusEn || modelData.time || "")
                    rightColor: modelData.statusEn ? sl.theme.red : sl.theme.accent
                }
            }
        }
    }
    Timer {
        id: ticker
        interval: 2600 + 1400
        repeat: true
        running: sl.scrolling
        onTriggered: {
            sl.pos += 1;
            move.from = col.y; move.to = -sl.pos * sl.step; move.restart();
        }
    }
    NumberAnimation {
        id: move; target: col; property: "y"; duration: 1400; easing.type: Easing.InOutCubic
        onFinished: if (sl.pos >= sl.rows.length) { sl.pos = 0; col.y = 0 }
    }
}
