import QtQuick

// Таблица для большого экрана Full HD (общая таблица забегов, состав финала, итоги технических видов,
// стартовый и результаты забега). Страницы по 10 строк, смена каждые 8 с: строки уходят и приходят
// «лесенкой». Места 1–3 — круги цветов пьедестала, дальше лаймовые квадраты.
// Свои единицы: v = min(W/1920, H/1080) — макет 16:9 без полей.
Item {
    id: t
    property var view
    property var theme
    readonly property real v: Math.max(0.05, Math.min(width / 1920, height / 1080))
    readonly property var cols: view.columns || []
    readonly property real wsum: cols.reduce(function(a, c) { return a + (c.w || 0) }, 0) || 100
    readonly property var all: view.rows || []
    readonly property int per: view.per || 10        // стартовые на большом экране — по 8
    readonly property int pages: Math.max(1, Math.ceil(all.length / per))
    property int page: 0
    readonly property var podium: ({ "1": "#F2C230", "2": "#D3D8DF", "3": "#D98A45" })
    readonly property real cx: (1920 - 1800) / 2 * v + (width - 1920 * v) / 2       // левый край таблицы
    readonly property real cw: 1800 * v
    readonly property real rowH: 70 * v               // 10 строк + место под логотип внизу справа
    readonly property real top0: (height - 1080 * v) / 2 + 266 * v

    property var shown: all.slice(page * per, page * per + per)
    onAllChanged: { if (page >= pages) page = 0; shown = all.slice(page * per, page * per + per) }
    readonly property string key: (view.title || "") + "|" + (view.subtitle || "")
    onKeyChanged: { page = 0; shown = all.slice(0, per); enter.restart() }

    // ---------- шапка ----------
    Item {
        id: head
        x: t.cx; y: (t.height - 1080 * t.v) / 2 + 48 * t.v; width: t.cw; height: 170 * t.v
        Rectangle { x: 0; y: 10 * t.v; width: 12 * t.v; height: 92 * t.v; color: theme.accent }
        Text {
            id: ttl
            x: 36 * t.v; y: 0; width: parent.width - 36 * t.v - (clk.visible ? clk.width : pg.width) - 30 * t.v
            text: (view.title || "").toUpperCase()
            color: theme.text; font.family: theme.font; font.pixelSize: 86 * t.v
            fontSizeMode: Text.HorizontalFit; minimumPixelSize: 40 * t.v; elide: Text.ElideRight
        }
        Text {
            x: 38 * t.v; y: 108 * t.v; width: parent.width - 60 * t.v
            text: view.subtitle || ""
            color: theme.text2; font.family: theme.font; font.pixelSize: 40 * t.v; elide: Text.ElideRight
        }
        Text {                                       // бегущее время забега — крупно справа в шапке
            id: clk
            visible: !!view.clock
            anchors.right: parent.right; y: -6 * t.v
            text: view.clock || ""
            color: view.clockStopped ? theme.text : theme.accent
            font.family: theme.font; font.pixelSize: 110 * t.v
        }
        Text {
            id: pg
            visible: t.pages > 1 && !clk.visible
            anchors.right: parent.right; y: 18 * t.v
            text: (t.page + 1) + " / " + t.pages
            color: theme.text2; font.family: theme.font; font.pixelSize: 52 * t.v
        }
        Rectangle {                                   // ход страницы — тонкая линия под шапкой
            visible: t.pages > 1
            y: 176 * t.v; height: 4 * t.v; color: "#262626"; width: parent.width
            Rectangle { id: bar; height: parent.height; color: theme.accent; width: 0 }
        }
    }

    // подписи колонок (номера попыток, высоты, ЗАБ/ДОР)
    Row {
        x: t.cx; y: t.top0 - 46 * t.v
        Repeater {
            model: t.cols
            Text {
                width: t.cw * modelData.w / t.wsum
                horizontalAlignment: modelData.align === "right" ? Text.AlignRight
                                     : (modelData.align === "center" ? Text.AlignHCenter : Text.AlignLeft)
                text: modelData.label || ""
                color: theme.text2; font.family: theme.font; font.pixelSize: 32 * t.v
            }
        }
    }

    // ---------- строки ----------
    Column {
        id: rowsCol
        x: t.cx; y: t.top0
        Repeater {
            model: t.shown
            Item {
                id: rowItem
                width: t.cw; height: t.rowH
                property var r: modelData
                Rectangle { anchors.fill: parent; anchors.topMargin: 3 * t.v; anchors.bottomMargin: 3 * t.v
                            color: index % 2 ? "#0F0F0F" : "#161616"; opacity: 0.92 }
                Row {
                    anchors.fill: parent
                    Repeater {
                        model: t.cols
                        Item {
                            width: t.cw * modelData.w / t.wsum; height: t.rowH
                            readonly property var c: modelData
                            readonly property string val: String(rowItem.r[c.key === "name" ? "surname" : c.key] || "")
                            // место
                            Rectangle {
                                visible: c.kind === "place" && val !== ""
                                anchors.centerIn: parent
                                width: 62 * t.v; height: width
                                radius: t.podium[val] ? width / 2 : 0
                                color: t.podium[val] || theme.accent
                                Text { anchors.centerIn: parent; text: val; color: "#000000"; font.family: theme.font
                                       font.pixelSize: (val.length > 1 ? 36 : 44) * t.v }
                            }
                            // фамилия + инициал: высота букв одна у всех, длинное — сужаем интервал и ширину букв
                            FitText {
                                visible: c.kind === "name"
                                anchors.verticalCenter: parent.verticalCenter
                                x: 18 * t.v
                                maxWidth: parent.width - 24 * t.v
                                family: theme.font; size: 50 * t.v; color: theme.text
                                text: (rowItem.r.surname || "") + ((rowItem.r.first || rowItem.r.initial) ? " " + (rowItem.r.first || rowItem.r.initial) : "")
                                richPrefix: rowItem.r.surname || ""
                                tailColor: "#9A9A9A"
                            }
                            // команда / регион
                            Rectangle {
                                visible: c.kind === "team" && val !== ""
                                anchors.verticalCenter: parent.verticalCenter
                                x: 6 * t.v; width: parent.width - 18 * t.v; height: 50 * t.v
                                color: "#2A2A2A"
                                Text { anchors.centerIn: parent; width: parent.width - 12 * t.v
                                       horizontalAlignment: Text.AlignHCenter
                                       text: val; color: "#C8C8C8"; font.family: theme.font; font.pixelSize: 32 * t.v
                                       fontSizeMode: Text.HorizontalFit; minimumPixelSize: 18 * t.v }
                            }
                            // Q / q
                            Rectangle {
                                visible: c.kind === "mark" && val !== ""
                                anchors.centerIn: parent
                                width: 56 * t.v; height: 56 * t.v; color: "transparent"
                                border.width: 4 * t.v; border.color: theme.accent
                                Text { anchors.centerIn: parent; text: val; color: theme.accent
                                       font.family: theme.font; font.pixelSize: 40 * t.v }
                            }
                            // результат, попытки, дорожка/забег
                            Text {
                                visible: c.kind !== "place" && c.kind !== "name" && c.kind !== "team" && c.kind !== "mark"
                                anchors.verticalCenter: parent.verticalCenter
                                width: parent.width - (c.align === "right" ? 6 * t.v : 0)
                                horizontalAlignment: c.align === "right" ? Text.AlignRight
                                                     : (c.align === "center" ? Text.AlignHCenter : Text.AlignLeft)
                                text: val
                                font.family: theme.font
                                font.pixelSize: (c.kind === "result" ? 54 : (c.kind === "attempt" ? 36 : 42)) * t.v
                                fontSizeMode: Text.HorizontalFit; minimumPixelSize: 20 * t.v
                                color: {
                                    if (c.kind === "result") return rowItem.r.resultRed ? theme.red : theme.accent;
                                    if (c.kind === "attempt") {
                                        if (rowItem.r[c.key + "Best"]) return theme.accent;
                                        if (val.indexOf("X") >= 0 && val.indexOf("O") < 0) return theme.red;
                                        if (val === "-" || val === "") return theme.text2;
                                        return theme.text;
                                    }
                                    return theme.text;
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    // ---------- смена страниц ----------
    Timer {
        id: pager
        interval: 8000; repeat: true
        running: t.pages > 1 && t.visible
        onTriggered: leave.restart()
    }
    NumberAnimation { id: barAnim; target: bar; property: "width"; from: 0; to: head.width; duration: pager.interval
                      running: pager.running }
    SequentialAnimation {
        id: leave
        ParallelAnimation {
            NumberAnimation { target: rowsCol; property: "opacity"; to: 0; duration: 350; easing.type: Easing.InQuad }
            NumberAnimation { target: rowsCol; property: "x"; to: t.cx - 60 * t.v; duration: 350; easing.type: Easing.InQuad }
        }
        ScriptAction { script: { t.page = (t.page + 1) % t.pages; t.shown = t.all.slice(t.page * t.per, t.page * t.per + t.per);
                                 barAnim.restart(); enter.restart(); } }
    }
    ParallelAnimation {
        id: enter
        NumberAnimation { target: rowsCol; property: "opacity"; from: 0; to: 1; duration: 450; easing.type: Easing.OutQuad }
        NumberAnimation { target: rowsCol; property: "x"; from: t.cx + 60 * t.v; to: t.cx; duration: 500; easing.type: Easing.OutCubic }
    }
    Component.onCompleted: enter.restart()

    // логотип LIMIT — внизу справа
    Image {
        visible: typeof logoUrl !== "undefined" && logoUrl !== ""
        source: visible ? logoUrl : ""
        anchors.right: parent.right; anchors.rightMargin: t.cx
        y: (t.height - 1080 * t.v) / 2 + (1080 - 24 - 64) * t.v
        height: 64 * t.v; width: 200 * t.v
        fillMode: Image.PreserveAspectFit; horizontalAlignment: Image.AlignRight
        smooth: true; mipmap: true; sourceSize.height: 128 * t.v
    }
}
