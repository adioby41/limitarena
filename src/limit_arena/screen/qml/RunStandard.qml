import QtQuick

// Бег, 16:9 (1920×1080): часы / стартовый протокол / результаты (ТЗ п. 6.1).
// Статусы ФС, ДК, НС, НФ — в конце таблицы. Таблица листается по 8 строк.
Item {
    id: w
    property var view
    property var theme
    readonly property int perPage: 8
    property int page: 0
    readonly property var rows: view.rows || []
    readonly property int pages: Math.max(1, Math.ceil(rows.length / perPage))
    onRowsChanged: if (page >= pages) page = 0
    // новый забег или другой вид таблицы — листать с первой страницы
    readonly property string heatKey: (view.eventName || "") + "|" + (view.heatLabel || "") + "|" + (view.mode || "")
    onHeatKeyChanged: { page = 0; pager.restart() }

    Timer { id: pager; interval: 6000; repeat: true; running: w.pages > 1 && view.mode !== "clock"
            onTriggered: w.page = (w.page + 1) % w.pages }

    // Шапка
    Text {
        x: 96; y: 64
        text: (view.eventName || "").toUpperCase()
        color: theme.text; font.family: theme.display; font.pixelSize: 54; font.weight: Font.DemiBold
    }
    Row {
        x: 96; y: 140; spacing: 32
        Text { text: view.heatLabel || ""; color: theme.text2; font.family: theme.body; font.pixelSize: 36 }
        Text { visible: !!view.wind; text: "ветер " + (view.wind || "")
               color: view.windOver ? theme.warn : theme.text2; font.family: theme.mono; font.pixelSize: 36 }
    }
    Rectangle {
        visible: view.mode === "results"
        anchors.right: parent.right; anchors.rightMargin: 96; y: 72
        width: badge.width + 40; height: 60; radius: 12
        color: view.official ? theme.accent : theme.card
        Text { id: badge; anchors.centerIn: parent
               text: view.official ? "ОФИЦИАЛЬНО" : "ПРЕДВАРИТЕЛЬНО"
               color: view.official ? "#0C0D0E" : theme.gold; font.family: theme.display; font.pixelSize: 28 }
    }

    // Часы
    Text {
        visible: view.mode === "clock"
        anchors.centerIn: parent
        text: view.clockText || ""
        color: theme.text; font.family: theme.mono; font.pixelSize: 360; font.weight: Font.DemiBold
    }

    // Таблица
    Column {
        visible: view.mode !== "clock"
        x: 96; y: 230; width: parent.width - 192; spacing: 12
        Repeater {
            model: w.rows.slice(w.page * w.perPage, (w.page + 1) * w.perPage)
            delegate: Rectangle {
                width: parent.width; height: 90; radius: 14
                color: (view.mode === "results" && modelData.place === "1") ? Qt.rgba(0.776, 0.957, 0.196, 0.16) : theme.card
                Text { x: 28; anchors.verticalCenter: parent.verticalCenter; width: 110
                       text: view.mode === "results" ? (modelData.status || modelData.place || "") : (modelData.lane || "")
                       color: modelData.status ? theme.live : (modelData.place === "1" ? theme.accent : theme.text2)
                       font.family: modelData.status ? theme.display : theme.mono; font.pixelSize: 44; font.weight: Font.DemiBold }
                Text { x: 150; anchors.verticalCenter: parent.verticalCenter; width: 120
                       text: view.mode === "results" ? (modelData.lane || "") : (modelData.bib || "")
                       color: theme.text2; font.family: theme.mono; font.pixelSize: 36 }
                Text { x: 290; anchors.verticalCenter: parent.verticalCenter; width: 760; elide: Text.ElideRight
                       text: modelData.name || ""; color: theme.text; font.family: theme.body; font.pixelSize: 48 }
                Text { x: 1070; anchors.verticalCenter: parent.verticalCenter; width: 380; elide: Text.ElideRight
                       text: modelData.team || ""; color: theme.text2; font.family: theme.body; font.pixelSize: 36 }
                Text { anchors.right: parent.right; anchors.rightMargin: 28; anchors.verticalCenter: parent.verticalCenter
                       text: view.mode === "results" ? (modelData.time || "") : (modelData.reaction ? "" : "")
                       color: theme.text; font.family: theme.mono; font.pixelSize: 52; font.weight: Font.DemiBold }
            }
        }
    }
    Text {
        visible: w.pages > 1 && view.mode !== "clock"
        anchors.right: parent.right; anchors.rightMargin: 96; anchors.bottom: parent.bottom; anchors.bottomMargin: 40
        text: (w.page + 1) + " / " + w.pages; color: theme.text2; font.family: theme.mono; font.pixelSize: 30
    }

    // Сообщение судьи поверх
    Rectangle {
        visible: !!view.message
        anchors.horizontalCenter: parent.horizontalCenter; anchors.bottom: parent.bottom; anchors.bottomMargin: 60
        width: msg.width + 80; height: 110; radius: 18; color: theme.live
        Text { id: msg; anchors.centerIn: parent; text: view.message || ""; color: "#FFFFFF"
               font.family: theme.display; font.pixelSize: 44 }
    }
}
