import QtQuick

// Бег, LED 336×168: часы или таблица по 3 строки (ТЗ п. 7.5, тайминги).
Item {
    id: w
    property var view
    property var theme
    readonly property int perPage: 3
    property int page: 0
    readonly property var rows: view.rows || []
    readonly property int pages: Math.max(1, Math.ceil(rows.length / perPage))
    onRowsChanged: if (page >= pages) page = 0
    // новый забег или другой вид таблицы — листать с первой страницы
    readonly property string heatKey: (view.eventName || "") + "|" + (view.heatLabel || "") + "|" + (view.mode || "")
    onHeatKeyChanged: { page = 0; pager.restart() }
    Timer { id: pager; interval: 4000; repeat: true; running: w.pages > 1 && view.mode !== "clock"
            onTriggered: w.page = (w.page + 1) % w.pages }

    Text {
        x: 8; y: 6; width: 250; elide: Text.ElideRight
        text: view.eventName || ""
        color: theme.text2; font.family: theme.body; font.pixelSize: 16; font.weight: Font.DemiBold
    }
    Text {
        anchors.right: parent.right; anchors.rightMargin: 8; y: 6
        text: view.mode === "results" ? (view.official ? "ОФИЦ." : "ПРЕДВ.") : (view.heatLabel || "")
        color: view.official ? theme.accent : theme.gold; font.family: theme.body; font.pixelSize: 15
    }

    Text {
        visible: view.mode === "clock"
        anchors.horizontalCenter: parent.horizontalCenter; y: 34
        text: view.clockText || ""
        color: theme.text; font.family: theme.mono; font.pixelSize: 96; font.weight: Font.DemiBold
    }

    Column {
        visible: view.mode !== "clock"
        x: 8; y: 34; width: parent.width - 16; spacing: 4
        Repeater {
            model: w.rows.slice(w.page * w.perPage, (w.page + 1) * w.perPage)
            delegate: Item {
                width: parent.width; height: 40
                Text { width: 34; anchors.verticalCenter: parent.verticalCenter
                       text: view.mode === "results" ? (modelData.status || modelData.place || "") : (modelData.lane || "")
                       color: modelData.status ? theme.live : (modelData.place === "1" ? theme.accent : theme.text2)
                       font.family: theme.mono; font.pixelSize: modelData.status ? 16 : 24; font.weight: Font.DemiBold }
                Text { x: 38; width: view.mode === "results" ? 190 : 280; anchors.verticalCenter: parent.verticalCenter
                       elide: Text.ElideRight; text: modelData.name || ""
                       color: theme.text; font.family: theme.body; font.pixelSize: 22 }
                Text { anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                       visible: view.mode === "results"; text: modelData.time || ""
                       color: modelData.place === "1" ? theme.accent : theme.text
                       font.family: theme.mono; font.pixelSize: 26; font.weight: Font.DemiBold }
            }
        }
    }
}
