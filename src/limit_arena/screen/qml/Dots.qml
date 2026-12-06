import QtQuick

// Попытки на текущей высоте: ✕ — красный крест, O — зелёный круг (высота взята, дальше пусто),
// лаймовый контур — текущая попытка, серый контур — оставшиеся.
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
            if (m === "O") { out.push("O"); break; }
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
                visible: modelData !== "X"
                color: modelData === "O" ? d.theme.accent : (modelData === "-" ? d.theme.text : "transparent")
                border.width: (modelData === "cur" || modelData === "rest") ? d.s / 6 : 0
                border.color: modelData === "cur" ? d.theme.accent : d.theme.grey
            }
            XMark { visible: modelData === "X"; anchors.centerIn: parent; size: d.s * 0.85; color: d.theme.red }
        }
    }
}
