import QtQuick

// Список, который плавно прокручивается по одной строке (стартовый, результаты).
// Дошёл до последней строки — стоит, затем мягко гаснет и начинается с начала
// (без «4, 2, 3» — конец и начало списка рядом не показываются).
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
    property string resetKey: ""            // другой забег / вид — с начала; новая строка в том же — продолжить
    onResetKeyChanged: { pos = 0; col.y = 0; col.opacity = 1; ticker.restart() }
    onRowsChanged: {
        var maxPos = Math.max(0, rows.length - visibleRows);
        if (pos > maxPos) { pos = maxPos; col.y = -pos * step; }   // список стал короче — не уезжать в пустоту
        col.opacity = 1;
        if (!ticker.running && scrolling) ticker.restart();
    }

    Column {
        id: col
        Repeater {
            model: sl.rows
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
            if (sl.pos >= sl.rows.length - sl.visibleRows) { restart.restart(); return; }
            sl.pos += 1;
            move.from = col.y; move.to = -sl.pos * sl.step; move.restart();
        }
    }
    NumberAnimation { id: move; target: col; property: "y"; duration: 1400; easing.type: Easing.InOutCubic }
    SequentialAnimation {           // конец списка: погасить, вернуться к началу, показать
        id: restart
        NumberAnimation { target: col; property: "opacity"; to: 0; duration: 500; easing.type: Easing.InQuad }
        ScriptAction { script: { sl.pos = 0; col.y = 0; } }
        NumberAnimation { target: col; property: "opacity"; to: 1; duration: 500; easing.type: Easing.OutQuad }
    }
}
