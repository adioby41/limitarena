import QtQuick

// Попытки на текущей высоте — всегда три места: ✕ — красный крест, O — лаймовое кольцо,
// «-» (перенос) — черта, серый контур — текущая и оставшиеся (видно, с какой попытки взята).
Row {
    id: d
    property var theme
    property string marks: ""
    property int current: -1
    property real s: 18
    spacing: s * 7 / 18          // s уже в пикселях экрана (×u) — второй раз на u не умножать
    readonly property var items: {
        var out = [];
        for (var i = 0; i < 3; i++) {
            var m = i < marks.length ? marks[i] : "";
            if (m === "O") { out.push("O"); for (var j = i + 1; j < 3; j++) out.push("rest"); break; }
            out.push(m === "X" ? "X" : (m === "-" ? "-" : (i === current ? "cur" : "rest")));
        }
        return out;
    }
    Repeater {
        model: d.items
        Item {
            width: d.s; height: d.s
            Rectangle {
                anchors.fill: parent; radius: width / 2
                visible: modelData !== "X" && modelData !== "-"
                color: "transparent"
                border.width: d.s / 6
                border.color: modelData === "O" ? d.theme.accent : d.theme.grey
            }
            Rectangle {                           // перенос — черта
                visible: modelData === "-"
                anchors.centerIn: parent
                width: d.s; height: d.s / 6; radius: height / 2
                color: d.theme.text2
            }
            XMark { visible: modelData === "X"; anchors.centerIn: parent; size: d.s * 0.85; color: d.theme.red }
        }
    }
}
